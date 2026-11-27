"""Run or independently replay the offline Experiment 001 evidence."""

import argparse
from collections import Counter
from dataclasses import asdict
import json
import math
from pathlib import Path
import platform
import random
from statistics import mean, median

from substrate.evaluator import discovery_cost, fresh_metrics, make_tasks, reproduce_verification, run_session
from substrate.machine import Machine, canonical_json, digest, equivalent
from substrate.organization import HANDOFF_POLICIES, POLICIES, organize
from substrate.registry import Registry
from substrate.simulator import DEFAULT_NODES, STRATEGIES, make_workloads, simulate


SEEDS = (11, 29, 47, 71, 101)
PROFILES = ("varied", "repeat-heavy")
FOLLOWUP_SEEDS = (13, 31, 53, 73, 103)


def write_json(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as handle:
        handle.write(canonical_json(record) + b"\n")


def load_json(path):
    return json.loads(path.read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def admission_cost(evidence):
    return round(0.02 * evidence["formal"]["transitions_checked"] + 0.002 * (3 * sum(range(1, 33))), 6)


def discover(task, trial, arm, mode, seed, library=()):
    registry = Registry(trial / "registry" / arm)
    directory = trial / "candidates" / arm / task.name
    candidate, recipe, attempt, metrics = run_session(task, mode, directory, library)
    provenance = {"seed": seed, "task": task.name, "family": task.family, "arm": arm, "mode": mode,
                  "proposal": attempt, "oracle_journal_sha256": digest((directory / "oracle.jsonl").read_bytes())}
    key = registry.admit(task, candidate, recipe, provenance, trial / "verification" / arm / task.name)
    return discovery_row(task, registry.get(key), metrics, arm, mode)


def discovery_row(task, package, metrics, arm, mode):
    record = json.loads(package.blob)
    return {
        "task": task.name, "family": task.family, "arm": arm, "mode": mode,
        "sha256": package.key, "states": len(package.machine.rows), "package_bytes": len(package.blob),
        "dependency_count": len(package.dependencies),
        "discovery_cost": discovery_cost(metrics), "admission_cost": admission_cost(record["evidence"]),
        **metrics,
    }


def replay_oracle(task, directory, package, seed, arm, mode, library):
    data = (directory / "oracle.jsonl").read_bytes()
    events = [json.loads(line) for line in data.splitlines()]
    public = events[0]["public"]
    require(events[0]["event"] == "start" and public == {
        "protocol": 1, "mode": mode, "contract": task.reference.contract,
        "library": list(library), "operators": ["cascade", "xor"],
    }, "Unexpected public learner inputs")
    require(events[-1]["event"] == "done", "Incomplete candidate session")
    metrics = fresh_metrics()
    accepted = None
    final_request = events[-2]
    require(final_request["event"] == "request" and final_request["request"]["op"] == "done",
            "Missing completion request")
    require(len(events[1:-2]) % 2 == 0, "Unmatched oracle event")
    for sent, received in zip(events[1:-2:2], events[2:-2:2]):
        require(sent["event"] == "request" and received["event"] == "reply" and accepted is None,
                "Invalid oracle conversation order")
        request = sent["request"]
        response = received["reply"]
        metrics["candidate_work"] += request.get("candidate_work", 0)
        if "model_usage" in request:
            metrics["llm_calls"] += 1
            metrics["llm_input_tokens"] += request["model_usage"]["input_tokens"]
            metrics["llm_output_tokens"] += request["model_usage"]["output_tokens"]
        if request["op"] == "membership":
            trace = request["trace"]
            metrics["membership_queries"] += 1
            metrics["membership_symbols"] += len(trace)
            require(response == {"outputs": list(task.reference.run(trace))}, "Membership replay mismatch")
            continue
        require(request["op"] == "propose", "Unknown logged operation")
        metrics["equivalence_queries"] += 1
        try:
            candidate = Machine.from_record(request["machine"], max_states=1024)
            check = equivalent(task.reference, candidate)
        except (ValueError, TypeError, KeyError) as error:
            metrics["rejected_proposals"] += 1
            require(response == {"equivalent": False, "error": str(error)}, "Invalid proposal receipt")
        else:
            metrics["equivalence_transitions"] += check.transitions
            expected = {"equivalent": check.equivalent}
            if check.equivalent:
                accepted = candidate.minimize().serialize()
            else:
                metrics["counterexamples"] += 1
                expected.update(trace=list(check.counterexample),
                                expected=list(task.reference.run(check.counterexample)),
                                actual=list(candidate.run(check.counterexample)))
            require(response == expected, "Equivalence or counterexample replay mismatch")
    metrics["candidate_work"] += final_request["request"].get("candidate_work", 0)
    require(accepted == package.machine.serialize(), "Accepted candidate does not match the executable")
    record = json.loads(package.blob)
    attempt = metrics["equivalence_queries"]
    recipe = final_request["request"].get("recipe")
    expected_recipe = ({"operator": record["operator"], "dependencies": record["dependencies"]}
                       if record["dependencies"] else None)
    require(recipe == expected_recipe, "Accepted recipe does not match capability metadata")
    require(record["provenance"] == {
        "seed": seed, "task": task.name, "family": task.family, "arm": arm, "mode": mode,
        "proposal": attempt, "oracle_journal_sha256": digest(data),
    }, "Invalid proposal provenance")
    require(events[-1] == {"event": "done", "attempt": attempt, "metrics": metrics, "recipe": recipe,
                           "discovery_cost": discovery_cost(metrics)}, "Oracle metrics replay mismatch")
    return metrics


def library_records(registry, rows):
    return [{"hash": row["sha256"], "machine": json.loads(registry.get(row["sha256"]).machine.serialize())}
            for row in rows]


def trial_discovery(seed, trial, verify=False):
    components, held_out = make_tasks(seed)
    rows = []
    registry = Registry(trial / "registry" / "library")
    scratch = Registry(trial / "registry" / "scratch")
    packages = {}
    if verify:
        for arm, reg, tasks in (("library", registry, components + held_out), ("scratch", scratch, held_out)):
            packages[arm] = reg.audit({task.name: task for task in tasks})
    plan = [(task, "library", "classical") for task in components]
    for task in held_out:
        plan.extend(((task, "scratch", "classical"), (task, "library", "reuse")))
    for task, arm, mode in plan:
        library = library_records(registry, rows[:len(components)]) if mode == "reuse" else []
        if not verify:
            rows.append(discover(task, trial, arm, mode, seed, library))
            continue
        package = packages[arm][digest(task.reference.serialize())]
        directory = trial / "candidates" / arm / task.name
        metrics = replay_oracle(task, directory, package, seed, arm, mode, library)
        evidence, observations = reproduce_verification(task, package.machine)
        require(json.loads(package.blob)["evidence"] == evidence, "Admission evidence differs")
        path = trial / "verification" / arm / task.name / "hidden_traces.json"
        require(path.read_bytes() == canonical_json(observations) + b"\n", "Hidden traces differ")
        rows.append(discovery_row(task, package, metrics, arm, mode))
    if verify:
        require(load_json(trial / "discovery.json") == rows, "Discovery rollup differs")
    else:
        write_json(trial / "discovery.json", rows)
        packages["library"] = registry.audit({task.name: task for task in components + held_out})
        scratch.audit({task.name: task for task in held_out})
    return rows, registry, packages["library"], {digest(t.reference.serialize()): t for t in components + held_out}


def check_responses(simulation, windows, references):
    responses = simulation["responses"]
    jobs = [(window, *job) for window, group in enumerate(windows) for job in group]
    require(len(responses) == len(jobs), "A simulation response is missing")
    counts = Counter()
    local_latency = []
    modeled_latency = []
    for response, (window, name, key, trace) in zip(responses, jobs):
        require((response["window"], response["node"], response["capability"]) == (window, name, key),
                "Simulation response does not match workload")
        counts["jobs"] += 1
        counts["disconnected_jobs"] += response["disconnected"]
        counts["recovery_jobs"] += response["recovering"]
        if response["output"] is None:
            continue
        require(tuple(response["output"]) == references[key].reference.run(trace), "Incorrect node output")
        counts["correct"] += 1
        counts["correct_while_disconnected"] += response["disconnected"]
        counts["correct_after_reconnection"] += response["recovering"]
        modeled_latency.append(response["modeled_ms"])
        if response["route"] == "local-table":
            local_latency.append(response["elapsed_ns"])
    return {**dict(counts), "local_table_median_ns": median(local_latency),
            "served_modeled_p95_ms": sorted(modeled_latency)[math.ceil(0.95 * len(modeled_latency)) - 1]}


def without_clock(simulation):
    return {**simulation, "responses": [
        {key: val for key, val in response.items() if key != "elapsed_ns"}
        for response in simulation["responses"]
    ]}


def trial_simulations(seed, trial, rows, registry, packages, references, verify=False):
    keys = {row["task"]: row["sha256"] for row in rows if row["arm"] == "library"}
    static = {"edge-a": [keys["cascade-0"]], "edge-b": [keys["xor-0"]]}
    authority = registry.catalog()
    common = round(sum(row["discovery_cost"] + row["admission_cost"]
                       for row in rows if row["arm"] == "library"), 6)
    results = []
    for profile in PROFILES:
        windows = make_workloads(seed, keys, profile)
        for strategy, startup in ([(item, "cold") for item in STRATEGIES]
                                  + [("reactive", "warm"), ("predictive", "warm"), ("joint", "warm")]):
            actual = simulate(strategy, packages, authority, windows, static, startup)
            path = trial / "placement" / f"{profile}-{strategy}-{startup}.json"
            if verify:
                saved = load_json(path)
                require(canonical_json(without_clock(saved)) == canonical_json(without_clock(actual)),
                        f"Simulation replay differs for {path.name}")
            else:
                write_json(path, actual)
                saved = actual
            results.append({"profile": profile, "strategy": strategy, "startup": startup,
                            **saved["totals"], **check_responses(saved, windows, references),
                            "common_discovery_and_admission_cost": common})
    return results


def trial_organization(seed, trial, rows, registry, packages, references, verify=False, policies=POLICIES):
    keys = {row["task"]: row["sha256"] for row in rows if row["arm"] == "library"}
    results = []
    for profile in PROFILES:
        windows = make_workloads(seed, keys, profile)
        for policy in policies:
            actual = organize(policy, packages, registry.catalog(), windows)
            path = trial / "organization" / f"{profile}-{policy}.json"
            if verify:
                require(canonical_json(load_json(path)) == canonical_json(actual), "Peer experiment replay differs")
            else:
                write_json(path, actual)
            jobs = [(window, *job) for window, group in enumerate(windows) for job in group]
            require(len(actual["responses"]) == len(jobs), "Peer experiment has missing responses")
            for response, (window, name, key, trace) in zip(actual["responses"], jobs):
                require((response["window"], response["node"], response["task"]) == (window, name, key),
                        "Peer response does not match the workload")
                if response["output"] is not None:
                    require(tuple(response["output"]) == references[key].reference.run(trace),
                            "Peer composition returned incorrect output")
            results.append({"profile": profile, "policy": policy, **actual["totals"]})
    return results


def intervals(values):
    rng = random.Random(84101)
    samples = sorted(mean(rng.choices(values, k=len(values))) for _ in range(4000))
    return {"mean": mean(values), "bootstrap_95": [samples[100], samples[3899]], "n_seeds": len(values)}


def summarize(trials):
    composition = {}
    for family in ("cascade", "xor", "all"):
        paired_cost = []
        paired_queries = []
        for trial in trials:
            totals = {}
            for arm in ("scratch", "library"):
                subset = [row for row in trial["discovery"] if row["arm"] == arm and row["family"] != "component"
                          and (family == "all" or row["family"] == family)]
                totals[arm] = (sum(row["discovery_cost"] + row["admission_cost"] for row in subset),
                               sum(row["membership_queries"] + row["equivalence_queries"] for row in subset))
            paired_cost.append(totals["scratch"][0] - totals["library"][0])
            paired_queries.append(totals["scratch"][1] - totals["library"][1])
        composition[family] = {"cost_saved": intervals(paired_cost), "oracle_queries_saved": intervals(paired_queries)}
    placement = {}
    for profile in PROFILES:
        for strategy, startup in ([(item, "cold") for item in STRATEGIES]
                                  + [("reactive", "warm"), ("predictive", "warm"), ("joint", "warm")]):
            differences = []
            for trial in trials:
                by_key = {(row["profile"], row["strategy"], row["startup"]): row for row in trial["placement"]}
                chosen = by_key[(profile, strategy, startup)]
                central = by_key[(profile, "central", "cold")]
                differences.append(central["service_adjusted_cost"] - chosen["service_adjusted_cost"])
            placement[f"{profile}/{strategy}/{startup}"] = intervals(differences)
    organization = {}
    for profile in PROFILES:
        by_trial = [
            {row["policy"]: row for row in trial["organization"] if row["profile"] == profile}
            for trial in trials
        ]
        organization[profile] = {
            f"feedback_minus_{control}": {
                metric: intervals([rows["peer-feedback"].get(metric, 0) - rows[control].get(metric, 0)
                                   for rows in by_trial])
                for metric in ("outage_served", "edge_split_jobs", "edge_role_mutual_information_bits",
                               "service_adjusted_cost")
            } for control in ("local-demand", "no-peering")
        }
    return {"trials": trials, "paired_composition_savings_per_seed": composition,
            "paired_placement_savings_vs_central_per_seed": placement,
            "paired_peer_feedback_effects_per_seed": organization}


def experiment(root, verify=False, seeds=SEEDS):
    if verify:
        manifest = load_json(root / "manifest.json")
        require(manifest["experiment"] == "SOIS-001" and manifest["status"] == "complete",
                "Run is not complete")
        seeds = manifest["seeds"]
    else:
        root.mkdir(parents=True, exist_ok=False)
        manifest = {"experiment": "SOIS-001", "status": "running", "seeds": list(seeds),
                    "python": platform.python_version(), "platform": platform.system(),
                    "nodes": [asdict(config) for config in DEFAULT_NODES]}
        write_json(root / "manifest.json", manifest)
    trials = []
    try:
        for seed in seeds:
            trial = root / f"seed-{seed}"
            rows, registry, packages, references = trial_discovery(seed, trial, verify)
            placements = trial_simulations(seed, trial, rows, registry, packages, references, verify)
            organizations = trial_organization(seed, trial, rows, registry, packages, references, verify)
            trials.append({"seed": seed, "discovery": rows, "placement": placements,
                           "organization": organizations})
            print(f"{'Audited' if verify else 'Completed'} seed {seed}", flush=True)
        summary = summarize(trials)
        if verify:
            require(load_json(root / "summary.json") == summary, "Aggregate evidence differs")
        else:
            write_json(root / "summary.json", summary)
            manifest["status"] = "complete"
            pending = root / "manifest.pending"
            write_json(pending, manifest)
            pending.replace(root / "manifest.json")
    except Exception as error:
        if not verify:
            write_json(root / "failure.json", {"error": str(error), "completed_seeds": [t["seed"] for t in trials]})
        raise
    return summary


def organization_followup(root, verify=False):
    policies = POLICIES + HANDOFF_POLICIES
    if not verify:
        root.mkdir(parents=True, exist_ok=False)
        write_json(root / "settings.json", {"seeds": list(FOLLOWUP_SEEDS), "policies": list(policies)})
    else:
        require(load_json(root / "settings.json") == {"seeds": list(FOLLOWUP_SEEDS), "policies": list(policies)},
                "Follow-up settings do not match")
    trials = []
    for seed in FOLLOWUP_SEEDS:
        trial = root / f"seed-{seed}"
        rows, registry, packages, references = trial_discovery(seed, trial, verify)
        results = trial_organization(seed, trial, rows, registry, packages, references, verify, policies)
        trials.append({"seed": seed, "results": results})
        print(f"{'Audited' if verify else 'Completed'} follow-up seed {seed}", flush=True)

    effects = {}
    for profile in PROFILES:
        by_seed = [{row["policy"]: row for row in trial["results"] if row["profile"] == profile} for trial in trials]
        for base, handoff in zip(("local-demand", "peer-feedback"), HANDOFF_POLICIES):
            effects[f"{profile}/{handoff}"] = {
                metric: intervals([rows[handoff].get(metric, 0) - rows[base].get(metric, 0) for rows in by_seed])
                for metric in ("outage_served", "outage_edge_split", "role_changes", "service_adjusted_cost")
            }
    summary = {"trials": trials, "handoff_minus_paired_base": effects}
    if verify:
        require(load_json(root / "summary.json") == summary, "Follow-up summary differs")
    else:
        write_json(root / "summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    run = sub.add_parser("run")
    run.add_argument("output", type=Path)
    run.add_argument("--seeds", type=int, nargs="+", default=SEEDS)
    audit = sub.add_parser("verify")
    audit.add_argument("output", type=Path)
    followup = sub.add_parser("organization-followup")
    followup.add_argument("output", type=Path)
    followup.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.action == "run":
        if len(set(args.seeds)) != len(args.seeds):
            parser.error("Seeds must be distinct")
        experiment(args.output, seeds=args.seeds)
    elif args.action == "verify":
        experiment(args.output, verify=True)
        print("Admissions, oracle conversations, hidden traces, node outputs, and modeled costs replayed.")
    else:
        organization_followup(args.output, verify=args.verify)


if __name__ == "__main__":
    main()
