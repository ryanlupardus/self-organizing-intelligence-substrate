"""Optional three-arm discovery trial on the same reference and query ceiling."""

import argparse
import json
from pathlib import Path
import sys

from benchmark import admission_cost, write_json
from substrate.evaluator import discovery_cost, make_tasks, run_session
from substrate.machine import digest
from substrate.registry import Registry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--model", required=True)
    parser.add_argument("--port", type=int, default=1234)
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--task", default="cascade-0")
    parser.add_argument("--query-limit", type=int, default=600)
    parser.add_argument("--model-calls", type=int, default=12)
    parser.add_argument("--output-tokens", type=int, default=1500)
    args = parser.parse_args()
    components, held_out = make_tasks(args.seed)
    tasks = {task.name: task for task in components + held_out}
    if args.task not in tasks or min(args.port, args.query_limit, args.model_calls, args.output_tokens) < 1:
        parser.error("Use a known task and positive budgets and port")
    task = tasks[args.task]
    args.output.mkdir(parents=True, exist_ok=False)
    write_json(args.output / "settings.json", {key: value for key, value in vars(args).items() if key != "output"})
    results = {}
    for arm in ("classical", "model", "hybrid"):
        directory = args.output / "candidates" / arm
        command = None if arm == "classical" else [
            sys.executable, "-I", "-B", str(Path(__file__).with_name("model_worker.py").resolve()),
            str(args.port), args.model, str(args.model_calls), str(args.output_tokens),
        ]
        try:
            candidate, recipe, attempt, metrics = run_session(
                task, arm, directory, command=command, timeout=180, max_queries=args.query_limit)
            registry = Registry(args.output / "registry" / arm)
            key = registry.admit(task, candidate, recipe, {
                "seed": args.seed, "task": task.name, "family": task.family, "arm": arm, "mode": arm,
                "proposal": attempt, "oracle_journal_sha256": digest((directory / "oracle.jsonl").read_bytes()),
            }, args.output / "verification" / arm)
            package = registry.audit({task.name: task})[key]
            results[arm] = {"status": "verified", "sha256": key, **metrics,
                            "discovery_cost": discovery_cost(metrics),
                            "admission_cost": admission_cost(json.loads(package.blob)["evidence"])}
        except (ValueError, RuntimeError) as error:
            log = [json.loads(line) for line in (directory / "oracle.jsonl").read_bytes().splitlines()]
            results[arm] = {"status": "failed", "error": str(error), **log[-1].get("metrics", {})}
        print(arm, results[arm]["status"], flush=True)
    write_json(args.output / "summary.json", results)


if __name__ == "__main__":
    main()
