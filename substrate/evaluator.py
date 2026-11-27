"""Evaluator-owned task creation and a bounded JSON-lines oracle."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
from queue import Empty, Queue
import random
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic

from .machine import Machine, canonical_json, compose, digest, equivalent


BITS = ("0", "1")
OPERATORS = ("cascade", "xor")
MAX_LINE = 1_000_000


@dataclass(frozen=True)
class Task:
    name: str
    family: str
    reference: Machine
    trace_seed: int
    recipe: tuple | None = None

    def hidden_traces(self):
        rng = random.Random(self.trace_seed)
        alphabet = self.reference.inputs
        return [()] + [
            tuple(rng.choice(alphabet) for _ in range(length))
            for length in range(1, 33) for _ in range(3)
        ]


def make_tasks(seed):
    component_rng = random.Random(f"components-v1:{seed}")
    components = []
    seen = set()
    for index, states in enumerate((3, 4, 4, 5)):
        while True:
            rows = tuple(
                (
                    ((state + 1) % states, component_rng.choice(BITS)),
                    (component_rng.randrange(states), component_rng.choice(BITS)),
                ) for state in range(states)
            )
            machine = Machine(BITS, BITS, rows).minimize()
            if len(machine.rows) == states and machine.serialize() not in seen:
                seen.add(machine.serialize())
                break
        components.append(Task(f"component-{index}", "component", machine, component_rng.getrandbits(64)))

    held_out = []
    for operator in OPERATORS:
        rng = random.Random(f"holdout-v1:{operator}:{seed}")
        pairs = [(i, j) for i in range(len(components)) for j in range(len(components))
                 if i != j and (operator != "xor" or i < j)]
        rng.shuffle(pairs)
        for i, j in pairs:
            machine = compose(operator, components[i].reference, components[j].reference).minimize()
            if len(machine.rows) <= max(len(components[i].reference.rows), len(components[j].reference.rows)):
                continue
            if machine.serialize() in seen:
                continue
            seen.add(machine.serialize())
            held_out.append(Task(f"{operator}-{sum(t.family == operator for t in held_out)}",
                                 operator, machine, rng.getrandbits(64), (operator, i, j)))
            if sum(task.family == operator for task in held_out) == 2:
                break
        else:
            raise ValueError(f"Seed {seed} could not generate two distinct {operator} tasks")
    return components, held_out


def fresh_metrics():
    return dict.fromkeys((
        "membership_queries", "membership_symbols", "equivalence_queries", "equivalence_transitions",
        "rejected_proposals", "counterexamples", "candidate_work", "llm_calls", "llm_input_tokens",
        "llm_output_tokens",
    ), 0)


def discovery_cost(metrics):
    return round(
        1.0 * metrics["membership_queries"] + 0.05 * metrics["membership_symbols"]
        + 5.0 * metrics["equivalence_queries"] + 0.02 * metrics["equivalence_transitions"]
        + 0.002 * metrics["candidate_work"] + 25.0 * metrics["llm_calls"]
        + 0.002 * (metrics["llm_input_tokens"] + metrics["llm_output_tokens"]), 6
    )


def _read_lines(stream, queue):
    try:
        while line := stream.readline(MAX_LINE + 1):
            queue.put(line)
            if len(line) > MAX_LINE:
                break
    finally:
        queue.put(None)


def run_session(task, mode, directory, library=(), command=None, timeout=30, max_queries=20_000):
    """Keep the reference in this process and the worker in an empty working directory.

    Custom commands are trusted operator-supplied adapters. Model output is data.
    """
    directory.mkdir(parents=True, exist_ok=False)
    public = {"protocol": 1, "mode": mode, "contract": task.reference.contract,
              "library": list(library), "operators": list(OPERATORS)}
    command = command or [sys.executable, "-I", "-B",
                          str(Path(__file__).resolve().parent.parent / "candidate_worker.py")]
    env = {key: os.environ[key] for key in ("SystemRoot", "WINDIR", "PATH", "TEMP", "TMP")
           if key in os.environ}
    metrics = fresh_metrics()
    accepted = None
    proposal_number = None
    deadline = monotonic() + timeout
    with ((directory / "oracle.jsonl").open("xb") as journal,
          (directory / "stderr.txt").open("xb") as stderr,
          TemporaryDirectory() as isolated):
        def log(event):
            journal.write(canonical_json(event) + b"\n")
            journal.flush()

        log({"event": "start", "public": public})
        try:
            with subprocess.Popen(command, cwd=isolated, env=env, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=stderr) as process:
                messages = Queue()
                reader = Thread(target=_read_lines, args=(process.stdout, messages), daemon=True)
                reader.start()

                def reply(message):
                    process.stdin.write(canonical_json(message) + b"\n")
                    process.stdin.flush()

                reply(public)
                try:
                    for index in range(max_queries + 1):
                        line = messages.get(timeout=max(0, deadline - monotonic()))
                        if line is None:
                            raise RuntimeError("Candidate exited before completing the session")
                        if len(line) > MAX_LINE:
                            raise ValueError("Candidate message exceeded line limit")
                        request = json.loads(line)
                        if type(request) is not dict:
                            raise ValueError("Candidate request must be an object")
                        log({"event": "request", "request": request})
                        operation = request["op"]
                        work = request.get("candidate_work", 0)
                        if type(work) is not int or work < 0:
                            raise ValueError("Invalid work count")
                        metrics["candidate_work"] += work
                        if accepted is not None and operation != "done":
                            raise ValueError("Expected completion after equivalence")
                        if operation == "done":
                            if accepted is None:
                                raise ValueError("No equivalent candidate was submitted")
                            reply({"recorded": True})
                            process.stdin.close()
                            if process.wait(timeout=max(0.01, deadline - monotonic())) != 0:
                                raise RuntimeError("Candidate did not exit cleanly")
                            recipe = request.get("recipe")
                            log({"event": "done", "attempt": proposal_number, "metrics": metrics,
                                 "recipe": recipe, "discovery_cost": discovery_cost(metrics)})
                            return accepted, recipe, proposal_number, metrics
                        if index == max_queries:
                            raise RuntimeError("Candidate query budget exhausted")
                        usage = request.get("model_usage")
                        if usage is not None:
                            if (type(usage) is not dict or set(usage) != {"input_tokens", "output_tokens"}
                                    or any(type(value) is not int or value < 0 for value in usage.values())):
                                raise ValueError("Invalid token totals")
                            metrics["llm_calls"] += 1
                            metrics["llm_input_tokens"] += usage["input_tokens"]
                            metrics["llm_output_tokens"] += usage["output_tokens"]
                        if operation == "membership":
                            trace = request["trace"]
                            if type(trace) is not list or len(trace) > 4096:
                                raise ValueError("Invalid membership trace")
                            result = {"outputs": task.reference.run(trace)}
                            metrics["membership_queries"] += 1
                            metrics["membership_symbols"] += len(trace)
                        elif operation == "propose":
                            metrics["equivalence_queries"] += 1
                            try:
                                candidate = Machine.from_record(request["machine"], max_states=1024)
                                proof = equivalent(task.reference, candidate)
                            except (ValueError, TypeError, KeyError) as error:
                                metrics["rejected_proposals"] += 1
                                result = {"equivalent": False, "error": str(error)}
                            else:
                                metrics["equivalence_transitions"] += proof.transitions
                                result = {"equivalent": proof.equivalent}
                                if proof.equivalent:
                                    accepted = candidate
                                    proposal_number = metrics["equivalence_queries"]
                                else:
                                    metrics["counterexamples"] += 1
                                    result.update(trace=proof.counterexample,
                                                  expected=task.reference.run(proof.counterexample),
                                                  actual=candidate.run(proof.counterexample))
                        else:
                            raise ValueError(f"Unknown candidate operation: {operation!r}")
                        log({"event": "reply", "reply": result})
                        reply(result)
                    raise RuntimeError("Candidate query budget exhausted")
                finally:
                    if process.poll() is None:
                        process.kill()
                    process.wait()
                    reader.join(timeout=1)
        except Exception as error:
            reason = "Candidate session timed out" if isinstance(error, Empty) else str(error)
            log({"event": "failed", "reason": reason, "metrics": metrics})
            raise RuntimeError(f"{task.name} {mode}: {reason}; evidence at {directory}") from error


def reproduce_verification(task, candidate):
    proof = equivalent(candidate, task.reference)
    if not proof.equivalent:
        raise ValueError(f"Admission counterexample: {proof.counterexample!r}")
    traces = task.hidden_traces()
    observations = []
    correct = 0
    for trace in traces:
        expected = task.reference.run(trace)
        actual = candidate.run(trace)
        correct += actual == expected
        observations.append({"trace": trace, "expected": expected, "actual": actual})
    return {
        "formal": {
            "method": "reachable-product-bfs", "equivalent": True,
            "reference_sha256": digest(task.reference.serialize()),
            "reachable_pairs": proof.pairs, "transitions_checked": proof.transitions,
        },
        "empirical": {
            "method": "seeded-hidden-traces-v1", "correct": correct, "total": len(traces),
            "observations_sha256": digest(canonical_json(observations)),
        },
    }, observations
