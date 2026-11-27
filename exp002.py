"""Generate and replay resilient collective memory experiments offline."""

import argparse
import gzip
import json
from dataclasses import asdict, replace
from pathlib import Path
import random
from statistics import mean

from benchmark import intervals, load_json, require, trial_discovery, write_json
from substrate.collective import Experiment, Fault, FOUNDER, Job, PacketRule, POLICIES, config
from substrate.custody_audit import audit_journal
from substrate.machine import canonical_json, digest
from substrate.registry import Registry


ROOT = Path(__file__).resolve().parent
HISTORY_DIGEST = "c1afe7165520b2ac516a126d5e6a91515455f61e22945b9ed4842a8a19653d9e"
HISTORICAL_SETS = ("experiment-001", "model-readiness-001", "organization-002", "smoke-001")
SEEDS = (127, 131, 137, 139, 149, 151, 157, 163, 167, 173, 179, 181, 191, 193, 197, 199)
PROFILES = ("drift", "correlated")
NAMES = (FOUNDER, "east", "west", "north", "south")
TICKS = 119


def validate_history():
    files = {path.relative_to(ROOT).as_posix(): digest(path.read_bytes())
             for label in HISTORICAL_SETS for path in sorted((ROOT / "evidence" / label).rglob("*"))
             if path.is_file()}
    manifest = {"count": len(files), "sha256": digest(canonical_json(files))}
    require(manifest == {"count": 774, "sha256": HISTORY_DIGEST}, "Historical Experiment 001 evidence changed")
    return manifest


def record(path, obj, verify):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = canonical_json(obj) + b"\n"
    if path.suffix == ".gz":
        if verify:
            require(gzip.decompress(path.read_bytes()) == data, f"Replay differs for {path}")
        else:
            with path.open("xb") as handle:
                handle.write(gzip.compress(data, compresslevel=3, mtime=0))
    elif verify:
        require(path.read_bytes() == data, f"Replay differs for {path}")
    else:
        write_json(path, obj)


def fixture(root, seed, verify):
    rows, registry, packages, references = trial_discovery(seed, root, verify)
    labeled = {row["task"]: row["sha256"] for row in rows if row["arm"] == "library"}
    primitives = tuple(labeled[f"component-{i}"] for i in range(4))
    recipes = {key: (json.loads(package.blob)["operator"], package.dependencies)
               if package.dependencies else ("single", (key,)) for key, package in packages.items()}
    return registry.catalog(), packages, references, primitives, recipes


def scenario(seed, profile, packages, primitives, recipes):
    rng = random.Random(f"exp002-workload-v1:{profile}:{seed}")
    cold_rng = random.Random(f"exp002-placement-v1:{seed}")
    hot = list(primitives[:3])
    cold_rng.shuffle(hot)
    rare = primitives[-1]
    a, b, c = hot
    profiles = [((a, c), (c,)), ((b,), ()), ((c,), ()), ((rare,), (rare,))]
    cold_rng.shuffle(profiles)
    initial = {FOUNDER: ({key: packages[key] for key in (a, b)}, (a, b))}
    for name, (keys, owners) in zip(NAMES[1:], profiles):
        initial[name] = ({key: packages[key] for key in keys}, owners)
    rare_holder = next(name for name, (_, keys) in initial.items() if rare in keys)
    alternatives = [name for name in NAMES[1:] if name != rare_holder]
    edge_groups = ((rare_holder, alternatives[0]), (FOUNDER, *alternatives[1:]))
    if profile == "drift":
        faults = (
            Fault(43, "crash", (FOUNDER,)), Fault(68, "recover", (FOUNDER,)),
            Fault(56, "crash", (alternatives[1],)), Fault(62, "recover", (alternatives[1],)),
            Fault(74, "partition", edge_groups), Fault(84, "heal", edge_groups),
        )
        breaks = (32, 61, 79)
        transport = {"loss_percent": 4, "max_delay": 2}
    else:
        faults = (
            Fault(40, "crash", (FOUNDER,)), Fault(82, "recover", (FOUNDER,)),
            Fault(55, "crash", (rare_holder,)), Fault(72, "recover", (rare_holder,)),
            Fault(46, "partition", edge_groups), Fault(74, "heal", edge_groups),
            Fault(66, "crash", (alternatives[1],)), Fault(71, "recover", (alternatives[1],)),
        )
        breaks = (26, 46, 70)
        transport = {"loss_percent": 8, "max_delay": 3}
    composite = sorted(task for task, (_, keys) in recipes.items() if len(keys) == 2 and rare not in keys)
    if not composite:
        composite = sorted(task for task, (_, keys) in recipes.items() if len(keys) == 2)
    buckets = {key: [task for task in composite if key in recipes[task][1]] for key in hot}
    jobs = []
    for tick in range(8, 104, 5):
        phase = sum(tick >= point for point in breaks)
        for index, name in enumerate(NAMES):
            favorite = hot[(index + phase) % len(hot)]
            for _ in range(1 if index == 0 else 3):
                chance = rng.random()
                if chance < 0.055:
                    task = rare
                elif chance < 0.64 and buckets[favorite]:
                    task = rng.choice(buckets[favorite])
                elif chance < 0.82:
                    task = favorite
                else:
                    task = rng.choice(composite)
                trace = tuple(rng.choice("01") for _ in range(rng.randint(7, 21)))
                jobs.append(Job(len(jobs), tick, name, task, trace))
    return initial, tuple(jobs), faults, transport


def baseline_invariants(exp, jobs, references):
    require(len(exp.responses) == len(jobs), "Missing or duplicate job resolution")
    for job in jobs:
        result = exp.responses[job.id]
        if result["ok"]:
            reference = references[job.task].reference
            if tuple(result["output"]) != reference.run(job.trace):
                exp.violation(("node-behavior-mismatch", job.id, job.task))
                raise ValueError(f"Wrong output for job {job.id}")


def fault_fixtures():
    registry = Registry(ROOT / "evidence" / "experiment-001" / "seed-11" / "registry" / "library")
    by_name = {json.loads(registry.get(key).blob)["provenance"]["task"]: registry.get(key)
               for key in registry.catalog()}
    return registry.catalog(), by_name["component-0"], by_name["component-1"]


def fault_cases():
    catalog, first, second = fault_fixtures()
    key, other = first.key, second.key
    source, destination, rival = FOUNDER, "east", "west"
    link = ((source,), (destination,))
    cases = {
        "normal": ((), (), True, "commit"),
        "source-before-data": ((Fault(2, "crash", (source,)), Fault(10, "recover", (source,))), (), True, "commit"),
        "source-after-sending": ((Fault(3, "crash", (source,)), Fault(11, "recover", (source,))), (), True, "commit"),
        "destination-before-admission": ((Fault(4, "crash", (destination,)),
                                          Fault(10, "recover", (destination,))), (), True, "commit"),
        "destination-after-admission": ((Fault(5, "crash", (destination,)),
                                         Fault(10, "recover", (destination,))), (), True, "commit"),
        "both-crash": ((Fault(5, "crash", (source, destination)),
                        Fault(10, "recover", (source, destination))), (), True, "commit"),
        "lost-receipt-and-commit-ack": ((), (PacketRule("receipt", 1, "drop"), PacketRule("settled", 1, "drop")),
                                        True, "commit"),
        "reorder-and-duplicate": ((), (PacketRule("offer", 1, "delay", 12), PacketRule("data", 1, "duplicate")),
                                   True, "commit"),
        "partition-through-timeout": ((Fault(5, "partition", link), Fault(29, "heal", link)),
                                       (), True, "abort"),
        "corrupted-data": ((), (PacketRule("data", 1, "corrupt"),), True, "commit"),
        "storage-exhaustion": ((), (), True, "abort"),
        "competing-transfers": ((), (), True, "commit"),
        "stale-advertisement": ((Fault(2, "evict-cache", (destination, key)),), (), True, "stale"),
        "both-disks-destroyed": ((Fault(9, "destroy", (source, destination)),), (), False, "destroyed"),
    }
    for label, (faults, rules, enforce, expectation) in cases.items():
        initial = {source: ({key: first}, (key,)), destination: ({}, ()), rival: ({}, ())}
        configs = {name: config(name) for name in initial}
        actions = {0: [(source, destination, key, 0)]}
        if label == "storage-exhaustion":
            initial[destination] = ({other: second}, (other,))
        if label == "competing-transfers":
            initial[rival] = ({other: second}, (other,))
            actions[0].append((rival, destination, other, 0))
        if expectation == "stale":
            initial[destination] = ({key: first}, ())
            actions = {}
        if label in ("storage-exhaustion", "competing-transfers"):
            configs[destination] = replace(configs[destination], memory_states=4)
        essential = sorted(set().union(*(p for p, _ in initial.values())))
        exp = Experiment(17, "resilient", catalog, initial, {key: ("single", (key,))}, essential, key, faults, rules,
                         configurations=configs, enforce=enforce)
        jobs = ()
        if expectation == "stale":
            exp.advertise(destination)
            jobs = (Job(0, 3, rival, key, ("0", "1")),)
        output = exp.run(jobs, 43, adaptive=False, actions=actions)
        output["audit"] = audit_journal(output["events"], catalog, allow_destroy=not enforce)
        metrics = output["metrics"]
        if expectation == "commit":
            require((key, 0) in exp.nodes[destination].disk.slots and metrics.get("handoff_settled") ==
                    (2 if label == "competing-transfers" else 1), f"Failed to settle {label}")
        elif expectation == "abort":
            require((key, 0) in exp.nodes[source].disk.slots and not metrics.get("source_released_slot"),
                    f"Unsafe abort for {label}")
        elif expectation == "stale":
            require(metrics.get("rpc_miss", 0) > 0 and metrics.get("served", 0) == 0
                    and (key, 0) in exp.nodes[source].disk.slots, "Stale claim was treated as possession")
        else:
            require(metrics.get("ending_durable_loss") == 1 and output["counterexamples"],
                    "Destruction must expose the stated safety boundary")
        output["script"] = {"faults": [asdict(item) for item in faults], "rules": [asdict(item) for item in rules],
                            "initial": {name: list(values[0]) for name, values in initial.items()},
                            "expected": expectation}
        yield label, output


def aggregate(rows):
    result = {}
    metrics = ("served", "outage_served", "rare_outage_served", "ending_durable_loss", "wire_bytes",
               "storage_byte_ticks", "service_adjusted_cost", "reachable_capability_ticks")
    for profile in PROFILES:
        section = result[profile] = {}
        by_seed = {}
        for row in rows:
            if row["profile"] == profile:
                by_seed.setdefault(row["seed"], {})[row["policy"]] = row
        for left, right in (("resilient", "peer-feedback"), ("resilient", "pinned-local"),
                            ("redundant", "resilient"), ("resilient", "static"), ("local-demand", "no-peering")):
            section[f"{left}-minus-{right}"] = {
                metric: intervals([arms[left].get(metric, 0) - arms[right].get(metric, 0)
                                   for arms in by_seed.values()])
                for metric in metrics
            }
    return result


def benchmark(root, seeds=SEEDS, verify=False):
    history = validate_history()
    if verify:
        seeds = tuple(load_json(root / "settings.json")["seeds"])
    else:
        root.mkdir(parents=True, exist_ok=False)
    record(root / "settings.json", {"experiment": "SOIS-002", "historical": history,
                                   "seeds": list(seeds), "profiles": list(PROFILES), "ticks": TICKS}, verify)
    faults = {}
    for label, output in fault_cases():
        record(root / "faults" / f"{label}.json.gz", output, verify)
        faults[label] = {"counterexamples": output["counterexamples"], **output["metrics"]}
    rows = []
    for seed in seeds:
        directory = root / f"seed-{seed}"
        catalog, packages, references, primitives, recipes = fixture(directory / "learning", seed, verify)
        for profile in PROFILES:
            initial, jobs, schedule, transport = scenario(seed, profile, packages, primitives, recipes)
            for policy in POLICIES:
                exp = Experiment(seed, policy, catalog, initial, recipes, primitives, primitives[-1],
                                 schedule, **transport)
                path = directory / f"{profile}-{policy}.json.gz"
                try:
                    output = exp.run(jobs, TICKS)
                    baseline_invariants(exp, jobs, references)
                    output["audit"] = audit_journal(output["events"], catalog)
                except (ValueError, RuntimeError) as error:
                    exp.violation(("run-validation-failure", str(error)))
                    if not verify:
                        record(path, {"events": exp.events, "counterexamples": exp.counterexamples}, False)
                    raise
                record(path, output, verify)
                rows.append({"seed": seed, "profile": profile, "policy": policy, **output["metrics"]})
        print(f"{'Audited' if verify else 'Completed'} seed {seed}", flush=True)
    result = {"runs": rows, "paired_seed_effects": aggregate(rows), "fault_cases": faults}
    record(root / "summary.json", result, verify)
    require(validate_history() == history, "Historical evidence changed while running Experiment 002")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "verify", "faults"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--seeds", type=int, nargs="+", default=SEEDS)
    args = parser.parse_args()
    if not args.seeds or len(set(args.seeds)) != len(args.seeds):
        parser.error("Seeds must be distinct")
    if args.action == "faults":
        args.output.mkdir(parents=True, exist_ok=False)
        for label, output in fault_cases():
            record(args.output / f"{label}.json.gz", output, False)
            print(label, flush=True)
    else:
        benchmark(args.output, tuple(args.seeds), args.action == "verify")


if __name__ == "__main__":
    main()
