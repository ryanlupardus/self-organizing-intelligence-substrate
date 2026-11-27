"""Run or replay SOIS Experiment 003, with paired layer ablations."""

import argparse
from collections import Counter
from dataclasses import asdict, replace
from itertools import combinations
from pathlib import Path
import random

from benchmark import intervals, load_json, require
from exp002 import ROOT, baseline_invariants, fault_fixtures, fixture, record, validate_history
from substrate.collective import Fault, FOUNDER, Job, PacketRule, config
from substrate.custody_audit import audit_journal
from substrate.evaluator import make_tasks, Task
from substrate.layers import LayeredExperiment, POLICY
from substrate.machine import canonical_json, compose, digest


SEEDS = (211, 223, 227, 229, 233, 239, 241, 251, 257, 263, 269, 271)
WORKLOADS = ("mixed", "repeat")
FAULTS = ("independent", "correlated")
DOMAINS = {FOUNDER: "uplink", "east": "site-a", "west": "site-a", "north": "site-b",
           "south": "site-b", "coast": "site-c"}
TICKS = 128
PHASES = ("before", "during", "after")
EXP002_DIGEST = "576bada6d23b64420f51b469eb742fb453afcf3f72d72d113ed1fd29f4b96fba"


def historical():
    original = validate_history()
    files = {entry.relative_to(ROOT).as_posix(): digest(entry.read_bytes())
             for label in ("development-001", "held-out-001")
             for entry in (ROOT / "exp002-evidence" / label).rglob("*") if entry.is_file()}
    exp002 = {"count": len(files), "sha256": digest(canonical_json(files))}
    require(exp002 == {"count": 1136, "sha256": EXP002_DIGEST}, "Experiment 002 historical bytes differ")
    return {"exp001": original, "exp002": exp002}


def phase(tick):
    return "before" if tick < 41 else "during" if tick < 79 else "after"


def initial_layout(seed, packages, primitives):
    rng = random.Random(f"exp003-initial-v1:{seed}")
    hot = list(primitives[:3])
    rng.shuffle(hot)
    a, b, c = hot
    rare = primitives[-1]
    initial = {FOUNDER: ((a, b), (a, b))}
    rest = [((a, c), (c,)), ((b,), ()), ((c,), ()), ((rare,), (rare,))]
    rng.shuffle(rest)
    initial.update(zip(("east", "west", "north", "south"), rest))
    initial["coast"] = ((rng.choice(hot),), ())
    return {name: ({key: packages[key] for key in keys}, owners) for name, (keys, owners) in initial.items()}


def configurations(seed):
    rng = random.Random(f"exp003-hardware-v1:{seed}")
    return {name: replace(config(name), cpu_symbols_per_window=rng.choice((145, 185, 240)),
                          symbol_cost=rng.choice((0.029, 0.039, 0.051, 0.065))) for name in DOMAINS}


def make_jobs(seed, mix, primitives, recipes, calibration=False):
    rng = random.Random(f"exp003-requests-v1:{'calibration' if calibration else 'evaluation'}:{seed}:{mix}")
    hot = primitives[:3]
    rare = primitives[-1]
    composites = sorted(key for key, (_, deps) in recipes.items() if len(deps) == 2 and rare not in deps)
    if not composites:
        composites = sorted(key for key, (_, deps) in recipes.items() if len(deps) == 2)
    preferred = {key: [task for task in composites if key in recipes[task][1]] or list(composites) for key in hot}
    motifs = {name: tuple(rng.choice("01") for _ in range(18 + index % 3)) for index, name in enumerate(DOMAINS)}
    out = []
    for tick in range(8, 113, 5):
        rotation = sum(tick >= cutoff for cutoff in (32, 52, 78))
        for index, name in enumerate(DOMAINS):
            key = hot[(index + rotation) % 3]
            for n in range(1 if name == FOUNDER else 3):
                chance = rng.random()
                if chance < 0.06:
                    task = rare
                elif mix == "repeat" and chance < 0.77:
                    task = preferred[key][0] if n == 0 else key
                elif chance < 0.77:
                    task = rng.choice(preferred[key])
                else:
                    task = rng.choice(hot)
                trace = (motifs[name] if mix == "repeat" and rng.random() < 0.90 else
                         tuple(rng.choice("01") for _ in range(rng.randint(8, 27))))
                out.append(Job(len(out), tick, name, task, trace))
    return tuple(out)


def schedule(seed, kind, initial, rare):
    rng = random.Random(f"exp003-faults-v1:{kind}:{seed}")
    primary = next(name for name, (_, keys) in initial.items() if rare in keys)
    site = tuple(name for name, domain in DOMAINS.items() if domain == DOMAINS[primary])
    alternate = tuple(name for name in DOMAINS if name not in (FOUNDER, *site))
    divide = (site, tuple(name for name in DOMAINS if name not in site))
    if kind == "independent":
        a, b, c = rng.randint(43, 48), rng.randint(50, 58), rng.randint(60, 67)
        faults = [
            Fault(a, "crash", (FOUNDER,)), Fault(a + 14, "recover", (FOUNDER,)),
            Fault(b, "crash", (primary,)), Fault(b + 17, "recover", (primary,)),
            Fault(c, "crash", (alternate[rng.randrange(len(alternate))],)),
            Fault(68, "partition", divide), Fault(78, "heal", divide),
        ]
        faults.append(Fault(c + 7, "recover", faults[4].nodes))
        return tuple(faults), {"loss_percent": 4, "max_delay": 2}
    faults = [
        Fault(41, "crash", (FOUNDER,)), Fault(78, "recover", (FOUNDER,)),
        Fault(45, "partition", divide), Fault(76, "heal", divide),
        Fault(49, "crash", site), Fault(69, "recover", site),
        Fault(60, "crash", ("coast",)), Fault(66, "recover", ("coast",)),
    ]
    return tuple(faults), {"loss_percent": 8, "max_delay": 3}


def optimize_fixed(calibration, initial, configs, packages, primitives, recipes):
    # Coordinate ascent over each node's complete feasible target sets.
    visits = Counter((job.client, stage) for job in calibration for stage in recipes[job.task][1])
    choices = {}
    for name, (_, pinned) in initial.items():
        options = []
        limits = configs[name]
        for count in range(1, len(primitives) + 1):
            for keys in combinations(sorted(primitives), count):
                if (set(pinned).issubset(keys) and sum(len(packages[key].blob) for key in keys) <= limits.storage_bytes
                        and sum(len(packages[key].machine.rows) for key in keys) <= limits.memory_states):
                    options.append(keys)
        choices[name] = options
    layout = {name: tuple(sorted(keys)) for name, (keys, _) in initial.items()}

    def score():
        value = 0
        for key in primitives:
            hosts = [name for name, keys in layout.items() if key in keys]
            domains = len({DOMAINS[name] for name in hosts})
            for name in initial:
                if name in hosts:
                    gain = 4.0 - 13 * configs[name].symbol_cost
                elif hosts:
                    gain = 2.0 - 13 * min(configs[peer].symbol_cost for peer in hosts) + 0.26 * domains
                else:
                    gain = 0
                value += visits[name, key] * gain * (2 if key == primitives[-1] else 1)
        return value - 0.5 * sum(map(len, layout.values()))

    for _ in range(4):
        for name, options in choices.items():
            old = layout[name]
            best = (score(), old)
            for keys in options:
                layout[name] = keys
                candidate = (score(), keys)
                if candidate[0] > best[0] + 1e-9:
                    best = candidate
            layout[name] = best[1]
    return layout


def phase_results(jobs, responses, rare):
    sections = {name: Counter() for name in PHASES}
    for job in jobs:
        ok = responses[job.id]["ok"]
        row = sections[phase(job.tick)]
        row["jobs"] += 1
        row["served"] += ok
        row["rare_jobs"] += job.task == rare
        row["rare_served"] += ok and job.task == rare
    return {name: dict(row) for name, row in sections.items()}


def verified_run(exp, jobs, references, ticks=TICKS, action=None):
    output = exp.run(jobs, ticks, actions=action)
    baseline_invariants(exp, jobs, references)
    output["audit"] = audit_journal(output["events"], exp.catalog,
                                    allow_destroy=bool(output["physical_loss_boundaries"]))
    if exp.primary_pinned:
        domains = {}
        for event in output["events"]:
            if event["event"] == "source_released_slot":
                tx = event["tx"]
                dest = exp.custody.domains[tx["destination"]]
                grant = (tx["key"], dest)
                require(tx["slot"] > 0 and tx["key"] == exp.rare
                        and dest != exp.custody.domains[tx["source"]] and grant not in domains,
                        "Pinned run committed a primary move or duplicate reserve domain")
                domains[grant] = tx["slot"]
    output["phases"] = phase_results(jobs, exp.responses, exp.rare)
    return output


def fault_cases():
    catalog, rare_package, common_package = fault_fixtures()
    rare, common = rare_package.key, common_package.key
    references = {digest(task.reference.serialize()): task for task in make_tasks(11)[0]}
    recipe = "fault-cascade"
    references[recipe] = Task(recipe, "fault", compose(
        "cascade", references[rare].reference, references[common].reference), 770)
    recipes = {rare: ("single", (rare,)), common: ("single", (common,)), recipe: ("cascade", (rare, common))}
    make_fault = Fault
    cases = {
        "interrupted-before-reserve-admission": ((make_fault(9, "crash", ("north",)),
                                                 make_fault(15, "recover", ("north",))), (), "pinned-reserve"),
        "crash-after-reserve-admission": ((make_fault(10, "crash", ("north",)),
                                          make_fault(15, "recover", ("north",))), (), "pinned-reserve"),
        "lost-receipt": ((), (PacketRule("receipt", 1, "drop"),), "pinned-reserve"),
        "concurrent-role-change": ((), (), "pinned-reserve"),
        "reserve-process-failure": ((make_fault(25, "crash", ("north",)),
                                     make_fault(32, "recover", ("north",))), (), "pinned-reserve"),
        "partition-recovery": ((make_fault(25, "partition", (("east",), ("north", "west"))),
                                make_fault(32, "heal", (("east",), ("north", "west")))), (), "pinned-reserve"),
        "simultaneous-process-failure": ((make_fault(25, "crash", ("east", "north")),
                                          make_fault(32, "recover", ("east", "north"))), (), "pinned-reserve"),
        "dual-disk-destruction": ((make_fault(25, "destroy", ("east", "north")),), (), "pinned-reserve"),
        "two-reserve-one-survivor": ((make_fault(33, "destroy", ("east", "north")),), (), "pinned-two-reserves"),
        "inflight-cache-eviction-stale-ad": ((make_fault(3, "evict-cache", ("west", common)),),
                                             (PacketRule("rpc", 1, "delay", 2),), "pinned-passive"),
    }
    for label, (faults, rules, arm) in cases.items():
        initial = {FOUNDER: ({common: common_package}, (common,)), "east": ({rare: rare_package}, (rare,)),
                   "west": ({}, ()), "north": ({}, ())}
        jobs = ()
        if label == "concurrent-role-change":
            jobs = tuple(Job(i, 4, FOUNDER, common, ("0", "1")) for i in range(8))
        if label in ("reserve-process-failure", "simultaneous-process-failure", "partition-recovery"):
            jobs = (Job(0, 26, "west", rare, ("0", "1")), Job(1, 37, "west", rare, ("1", "1")))
        if label == "two-reserve-one-survivor":
            initial["coast"] = ({}, ())
            jobs = (Job(0, 37, "coast", rare, ("0", "1")),)
        if label == "inflight-cache-eviction-stale-ad":
            initial = {FOUNDER: ({rare: rare_package}, (rare,)), "north": ({common: common_package}, (common,)),
                       "west": ({common: common_package}, ())}
            jobs = (Job(0, 2, FOUNDER, recipe, ("0", "1", "1")),)
        exp = LayeredExperiment(11, arm, catalog, initial, recipes, (rare, common), rare,
                                DOMAINS, faults=faults, rules=rules)
        if label == "inflight-cache-eviction-stale-ad":
            exp.advertise("west")
            exp.advertise("north")
        output = verified_run(exp, jobs, references, ticks=54)
        metrics = output["metrics"]
        if arm != "pinned-passive":
            require(metrics.get("destination_committed", 0) == (2 if arm == "pinned-two-reserves" else 1),
                    f"Failed reserve provisioning in {label}")
        if label == "concurrent-role-change":
            times = {}
            for event in output["events"]:
                times.setdefault(event["event"], event["tick"])
            require(times["handoff_started"] <= times["execution_role_change"] < times["destination_committed"],
                    "Role change needs to occur during provisioning")
        elif label == "dual-disk-destruction":
            require(metrics["ending_durable_loss"] == 1 and not output["counterexamples"]
                    and output["physical_loss_boundaries"], "Dual disk failure was misclassified")
        elif label == "inflight-cache-eviction-stale-ad":
            require(metrics["rpc_miss"] > 0 and metrics["served"] == 1,
                    "In-flight route failed to recover from cache eviction")
        elif label in ("partition-recovery", "simultaneous-process-failure", "reserve-process-failure",
                       "two-reserve-one-survivor"):
            require(exp.responses[jobs[-1].id]["ok"], f"Observed recovery failed in {label}")
        output["fault_script"] = {"arm": arm, "faults": [asdict(fault) for fault in faults],
                                  "rules": [asdict(rule) for rule in rules]}
        yield label, output


def summarize(rows, tests, seeds):
    differences = {}
    comparisons = (
        ("pinned-adaptive", "pinned-passive"),
        ("pinned-cache", "pinned-adaptive"),
        ("pinned-cache", "mobile-adaptive"),
        ("pinned-cache", "mobile-resilient"),
        ("pinned-cache", "pinned-primary"),
        ("pinned-cache", "optimized-fixed"),
        ("pinned-reserve", "pinned-cache"),
        ("pinned-two-reserves", "pinned-reserve"),
    )
    for mix in WORKLOADS:
        for kind in FAULTS:
            table = {(row["seed"], row["arm"]): row for row in rows if (row["mix"], row["faults"]) == (mix, kind)}
            section = differences[f"{mix}/{kind}"] = {}
            for left, right in comparisons:
                metrics = {}
                for metric in ("served", "during_served", "rare_served", "during_rare_served",
                               "modeled_cost", "wire_bytes", "ending_durable_loss", "online_capability_ticks"):
                    metrics[metric] = intervals([table[seed, left].get(metric, 0) - table[seed, right].get(metric, 0)
                                                 for seed in seeds])
                section[f"{left}-minus-{right}"] = metrics
    return {"runs": rows, "paired_seed_effects": differences, "fault_cases": tests}


def benchmark(root, seeds=SEEDS, verify=False):
    history = historical()
    if verify:
        seeds = tuple(load_json(root / "settings.json")["seeds"])
    else:
        root.mkdir(parents=True, exist_ok=False)
    record(root / "settings.json", {"experiment": "SOIS-003", "historical": history, "seeds": list(seeds),
                                   "mixes": list(WORKLOADS), "faults": list(FAULTS), "arms": list(POLICY),
                                   "ticks": TICKS, "domains": DOMAINS}, verify)
    tests = {}
    for label, output in fault_cases():
        record(root / "faults" / f"{label}.json.gz", output, verify)
        tests[label] = {"metrics": output["metrics"], "bounds": output["physical_loss_boundaries"],
                        "counterexamples": output["counterexamples"]}
    rows = []
    for seed in seeds:
        directory = root / f"seed-{seed}"
        try:
            catalog, packages, references, primitives, recipes = fixture(directory / "learning", seed, verify)
        except (OSError, ValueError, RuntimeError) as error:
            if not verify:
                record(root / "failure.json", {"seed": seed, "phase": "learning-and-admission",
                                               "type": type(error).__name__, "error": str(error)}, False)
            raise
        initial = initial_layout(seed, packages, primitives)
        configs = configurations(seed)
        rare = primitives[-1]
        for mix in WORKLOADS:
            jobs = make_jobs(seed, mix, primitives, recipes)
            calibration = make_jobs(seed, mix, primitives, recipes, calibration=True)
            fixed = optimize_fixed(calibration, initial, configs, packages, primitives, recipes)
            record(directory / f"{mix}-fixed-calibration.json", {
                "target": fixed, "job_sha256": digest(canonical_json([asdict(job) for job in calibration])),
            }, verify)
            for kind in FAULTS:
                faults, transport = schedule(seed, kind, initial, rare)
                for arm in POLICY:
                    exp = LayeredExperiment(seed, arm, catalog, initial, recipes, primitives, rare, DOMAINS,
                                            fixed=fixed, faults=faults, configurations=configs, **transport)
                    path = directory / f"{mix}-{kind}-{arm}.json.gz"
                    try:
                        output = verified_run(exp, jobs, references)
                    except (ValueError, RuntimeError) as error:
                        exp.violation(("run-validation-failure", str(error)))
                        if not verify:
                            record(path, {"events": exp.events, "counterexamples": exp.counterexamples}, False)
                        raise
                    record(path, output, verify)
                    counts = {f"{period}_{key}": value for period, counts in output["phases"].items()
                              for key, value in counts.items()}
                    rows.append({"seed": seed, "mix": mix, "faults": kind, "arm": arm,
                                 **output["metrics"], **counts})
        print(f"{'Audited' if verify else 'Completed'} seed {seed}", flush=True)
    result = summarize(rows, tests, seeds)
    record(root / "summary.json", result, verify)
    require(historical() == history, "Historical evidence changed during Experiment 003")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "verify", "faults"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--seeds", type=int, nargs="+", default=SEEDS)
    args = parser.parse_args()
    if len(set(args.seeds)) != len(args.seeds):
        parser.error("Seeds must be distinct")
    if args.action == "faults":
        args.output.mkdir(parents=True, exist_ok=False)
        for label, output in fault_cases():
            record(args.output / f"{label}.json.gz", output, False)
            print(label, flush=True)
    else:
        benchmark(args.output, tuple(args.seeds), verify=args.action == "verify")


if __name__ == "__main__":
    main()
