"""Paired factorial experiment for execution-role adaptation."""

import argparse
from collections import Counter
from dataclasses import asdict, dataclass, replace
from pathlib import Path
import random
from statistics import mean

from benchmark import intervals, load_json, require
from exp002 import ROOT, fault_fixtures, fixture, record
from exp003 import DOMAINS, configurations, historical as older_history, verified_run
from substrate.collective import Fault, FOUNDER, Job, PacketRule
from substrate.evaluator import Task, make_tasks
from substrate.machine import canonical_json, compose, digest
from substrate.role_shift import RoleExperiment


SEEDS = (277, 281, 283, 293, 307, 311, 313, 317, 331, 337)
ARMS = (("fixed", 0), ("fixed", 1), ("adaptive", 0), ("adaptive", 1))
NAMES = tuple(DOMAINS)
TICKS = 124
START = 48
HISTORY_003 = "f5aa25cc29c67bab64f5b2f696cd5edfa2f53f7618f974a6a8c0116cb69409ab"


@dataclass(frozen=True)
class Condition:
    shift: str
    delay: int = 2
    transfer: float = 0.0
    cpu: float = 1.0
    states: int = 9
    fault: str = "ordinary"


CASES = {
    "stable": Condition("stable"),
    "gradual": Condition("gradual"),
    "reversal": Condition("reversal"),
    "alternating": Condition("alternating"),
    "promotion": Condition("promotion"),
    "novel": Condition("novel"),
    "reversal-high-latency": Condition("reversal", delay=4),
    "reversal-expensive-transfer": Condition("reversal", transfer=0.0048),
    "reversal-tight-cpu": Condition("reversal", cpu=0.58),
    "reversal-tight-storage": Condition("reversal", states=7),
    "reversal-isolation": Condition("reversal", fault="isolation"),
    "reversal-correlated": Condition("reversal", fault="correlated"),
}


def historical():
    history = older_history()
    files = {p.relative_to(ROOT).as_posix(): digest(p.read_bytes())
             for label in ("development-001", "held-out-001", "held-out-002")
             for p in (ROOT / "exp003-evidence" / label).rglob("*") if p.is_file()}
    manifest = {"count": len(files), "sha256": digest(canonical_json(files))}
    require(manifest == {"count": 2124, "sha256": HISTORY_003}, "Historical Experiment 003 evidence changed")
    return {**history, "exp003": manifest}


def initial_state(seed, condition, packages, primitives):
    rng = random.Random(f"e4-bootstrap:{seed}")
    rare_home = rng.choice(("east", "west", "north", "south"))
    nodes = [name for name in NAMES[1:] if name != rare_home]
    rng.shuffle(nodes)
    pins = {name: (primitive,) for name, primitive in zip([FOUNDER, *nodes[:2], rare_home], primitives)}
    configs = {name: replace(cfg, memory_states=condition.states,
                             cpu_symbols_per_window=round(cfg.cpu_symbols_per_window * condition.cpu))
               for name, cfg in configurations(seed).items()}
    initial = {}
    for index, name in enumerate(NAMES):
        primary = pins.get(name, ())
        positions = [(index + i) % 3 for i in range(3)]
        keys = list(primary)
        for i in positions:
            key = primitives[i]
            if len(keys) == 2:
                break
            if key not in keys and sum(len(packages[x].machine.rows) for x in [*keys, key]) <= condition.states:
                keys.append(key)
        initial[name] = ({key: packages[key] for key in keys}, primary)
    return initial, configs


def faults_for(seed, condition, initial, rare):
    rng = random.Random(f"e4-faults:{seed}")
    owner = next(name for name, (_, pins) in initial.items() if rare in pins)
    site = tuple(name for name in NAMES if DOMAINS[name] == DOMAINS[owner])
    other = tuple(name for name in NAMES if name not in site)
    if condition.fault == "correlated":
        return (Fault(48, "crash", site), Fault(50, "crash", (FOUNDER,)),
                Fault(48, "partition", (site, other)), Fault(67, "recover", site),
                Fault(74, "heal", (site, other)), Fault(72, "recover", (FOUNDER,)))
    ordinary = (Fault(61, "crash", (owner,)), Fault(76, "recover", (owner,)),
                Fault(49, "crash", (FOUNDER,)), Fault(57 + rng.randrange(3), "recover", (FOUNDER,)))
    if condition.fault == "isolation":
        return ordinary + (Fault(48, "partition", (site, other)), Fault(74, "heal", (site, other)))
    return ordinary


def weights(index, primitives, old, novel, treatment):
    local = primitives[index % 3]
    reversed_key = primitives[(index + 1) % 3]
    rare = primitives[-1]
    first = Counter({local: 0.73, reversed_key: 0.04, old[index % 2]: 0.20, rare: 0.03})
    if treatment == "promotion":
        return first, Counter({rare: 0.73, reversed_key: 0.04, old[(index + 1) % 2]: 0.20, local: 0.03})
    if treatment == "novel":
        return first, Counter({novel[index % 2]: 0.77, reversed_key: 0.20, rare: 0.03})
    return first, Counter({reversed_key: 0.73, local: 0.04, old[(index + 1) % 2]: 0.20, rare: 0.03})


def tv(left, right):
    return 0.5 * sum(abs(left.get(key, 0) - right.get(key, 0)) for key in sorted(set(left) | set(right)))


def workload(seed, shift, primitives, recipes, references, calibration=False):
    tags = {obj.name: key for key, obj in references.items()}
    old = (tags["cascade-0"], tags["xor-0"])
    novel = (tags["cascade-1"], tags["xor-1"])
    rng = random.Random(f"e4-{'calibration' if calibration else 'evaluation'}:{seed}")
    policy_shift = "stable" if calibration else shift
    events = {"stable": (), "alternating": (48, 63, 78, 93, 108)}.get(policy_shift, (48,))
    jobs, magnitudes = [], []
    base = {name: weights(i, primitives, old, novel, policy_shift)[0] for i, name in enumerate(NAMES)}
    observed = {name: Counter() for name in NAMES}
    for tick in range(8, 109, 5):
        if tick < START or policy_shift == "stable":
            blend = 0.0
        elif policy_shift == "alternating":
            blend = float(((tick - START) // 15) % 2 == 0)
        elif policy_shift == "gradual":
            blend = min(1.0, (tick - START + 1) / 40)
        else:
            blend = 1.0
        variation = []
        for i, name in enumerate(NAMES):
            first, changed = weights(i, primitives, old, novel, policy_shift)
            population = sorted(first.keys() | changed.keys())
            demand = {key: (1 - blend) * first[key] + blend * changed[key] for key in population}
            variation.append(tv(first, demand))
            for _ in range(2 if name == FOUNDER else 4):
                # Use a fixed number of random draws even when the distribution changes.
                task = rng.choices(population, weights=demand.values())[0]
                length = rng.randrange(14, 31)
                trace = tuple(rng.choice("01") for _ in range(length))
                jobs.append(Job(len(jobs), tick, name, task, trace))
                if tick >= START:
                    observed[name][task] += 1
        if tick >= START:
            magnitudes.append(mean(variation))
    empirical = mean(tv(base[name], {key: count / sum(counts.values()) for key, count in counts.items()})
                     for name, counts in observed.items())
    description = {"mean_tv": mean(magnitudes), "peak_tv": max(magnitudes), "empirical_tv": empirical,
                   "shift_ticks": events, "calibration_tasks": sorted(set(old) | set(primitives)),
                   "unseen_requests": sum(job.task in novel for job in jobs)}
    require(all(job.task in recipes for job in jobs), "Workload used an unknown task")
    return tuple(jobs), description


def calibrate(jobs, initial, configs, recipes):
    expected = {name: Counter() for name in initial}
    for job in jobs:
        for stage in recipes[job.task][1]:
            if stage in initial[job.client][0]:
                expected[job.client][stage] += len(job.trace)
            else:
                providers = [name for name, (packages, _) in initial.items() if stage in packages]
                scores = {name: configs[name].cpu_symbols_per_window / configs[name].symbol_cost for name in providers}
                for name in providers:
                    expected[name][stage] += len(job.trace) * scores[name] / sum(scores.values())
    fixed = {name: max(packages, key=lambda key: (expected[name][key] * configs[name].symbol_cost, key))
             for name, (packages, _) in initial.items()}
    return fixed, {name: dict(values) for name, values in expected.items()}


def recovery(jobs, responses, shifts):
    batches = {}
    for job in jobs:
        batches.setdefault(job.tick, [0, 0])
        counts = batches[job.tick]
        counts[0] += bool(responses[job.id]["ok"])
        counts[1] += 1
    result = []
    for index, tick in enumerate(shifts):
        before = [a / b for t, (a, b) in sorted(batches.items()) if t < tick][-4:]
        stop = shifts[index + 1] if index + 1 < len(shifts) else TICKS
        threshold = max(0, mean(before) - 0.05)
        qualifying = [t for t, (a, b) in sorted(batches.items()) if tick <= t < stop and a / b >= threshold]
        elapsed = next((t + 5 - tick for t in qualifying if t + 5 in qualifying), None)
        result.append({"shift_tick": tick, "threshold": threshold, "delay": elapsed,
                       "followup_ticks": stop - tick, "censored": elapsed is None})
    return result


def matched_storage(events):
    chosen = {"initial", "installation", "eviction", "custody_layout", "destination_prepared",
              "source_released_slot", "destination_committed", "cache_admitted", "cache_rejected"}
    return digest(canonical_json([event for event in events if event["event"] in chosen]))


def metrics_for(output, exp, jobs, metadata):
    out = dict(output["metrics"])
    out["storage_history"] = matched_storage(output["events"])
    out["recovery"] = recovery(jobs, exp.responses, metadata["shift_ticks"])
    out["artifact_sends"] = sum(event["event"] == "send" and event["kind"] in ("cache", "data")
                                for event in output["events"])
    out["post_served"] = sum(bool(exp.responses[job.id]["ok"]) for job in jobs if job.tick >= START)
    out["post_rare_served"] = sum(bool(exp.responses[job.id]["ok"]) and job.task == exp.rare
                                 for job in jobs if job.tick >= START)
    return out


def paired_results(rows, seeds):
    result = {}
    metrics = ("served", "rare_served", "post_served", "post_rare_served", "modeled_cost", "cost_per_success")
    for case in CASES:
        entries = {(r["seed"], r["mode"], r["reserve"]): r for r in rows if r["case"] == case}
        section = result[case] = {}
        for key in metrics:
            values = {}
            for seed in seeds:
                a, b, c, d = (entries[seed, m, r][key] for m, r in ARMS)
                values[seed] = (c - a, d - b, b - a, d - c)
            section[key] = {name: intervals([op(values[seed]) for seed in seeds])
                            for name, op in {
                "adaptive_at_0": lambda v: v[0], "adaptive_at_1": lambda v: v[1],
                "reserve_fixed": lambda v: v[2], "reserve_adaptive": lambda v: v[3],
                "adaptation": lambda v: (v[0] + v[1]) / 2, "reserve": lambda v: (v[2] + v[3]) / 2,
                "interaction": lambda v: v[1] - v[0],
            }.items()}
        section["net_crossover"] = (section["served"]["adaptation"]["bootstrap_95"][0] > 0
                                    and section["cost_per_success"]["adaptation"]["bootstrap_95"][1] < 0)
    return result


def run_one(seed, mode, reserve, condition, catalog, initial, recipes, primitives, fixed, configs, jobs, references):
    rare = primitives[-1]
    faults = faults_for(seed, condition, initial, rare)
    exp = RoleExperiment(seed, mode, reserve, catalog, initial, recipes, primitives, rare, DOMAINS, fixed,
                         configurations=configs, faults=faults, max_delay=condition.delay, loss_percent=4,
                         transfer_surcharge=condition.transfer)
    return exp, verified_run(exp, jobs, references, ticks=TICKS)


def run_benchmark(root, seeds=SEEDS, verify=False):
    history = historical()
    if verify:
        seeds = tuple(load_json(root / "settings.json")["seeds"])
    else:
        root.mkdir(parents=True, exist_ok=False)
    record(root / "settings.json", {"experiment": "SOIS-004", "history": history, "seeds": seeds, "arms": ARMS,
                                   "cases": {key: asdict(value) for key, value in CASES.items()}}, verify)
    tests = {}
    for label, output in fault_cases():
        record(root / "faults" / f"{label}.json.gz", output, verify)
        tests[label] = output["metrics"]
    rows = []
    for seed in seeds:
        directory = root / f"seed-{seed}"
        try:
            catalog, packages, references, primitives, recipes = fixture(directory / "learning", seed, verify)
            calibration, _ = workload(seed, "stable", primitives, recipes, references, calibration=True)
            for label, condition in CASES.items():
                jobs, metadata = workload(seed, condition.shift, primitives, recipes, references)
                initial, cfg = initial_state(seed, condition, packages, primitives)
                fixed, scores = calibrate(calibration, initial, cfg, recipes)
                record(directory / f"{label}-inputs.json", {
                    "fixed": fixed, "training_surrogate": scores, "shift": metadata,
                    "training_sha256": digest(canonical_json([asdict(job) for job in calibration])),
                    "jobs_sha256": digest(canonical_json([asdict(job) for job in jobs])),
                }, verify)
                matched = {}
                for mode, reserve in ARMS:
                    exp, output = run_one(seed, mode, reserve, condition, catalog, initial, recipes, primitives, fixed,
                                          cfg, jobs, references)
                    evidence = directory / f"{label}-{mode}-{reserve}.json.gz"
                    record(evidence, output, verify)
                    values = metrics_for(output, exp, jobs, metadata)
                    previous = matched.setdefault(reserve, values["storage_history"])
                    require(previous == values["storage_history"], "Matched cache or custody histories diverged")
                    rows.append({"seed": seed, "case": label, "mode": mode, "reserve": reserve, **values,
                                 "magnitude": metadata})
        except (ValueError, RuntimeError, OSError) as error:
            if not verify:
                record(root / "failure.json", {"seed": seed, "error": str(error), "type": type(error).__name__}, False)
            raise
        print(f"{'Audited' if verify else 'Completed'} seed {seed}", flush=True)
    output = {"runs": rows, "paired": paired_results(rows, seeds), "fault_cases": tests}
    record(root / "summary.json", output, verify)
    require(historical() == history, "Historical evidence changed during Experiment 004")
    return output


def fault_cases():
    catalog, rare_package, common_package = fault_fixtures()
    rare, common = rare_package.key, common_package.key
    refs = {digest(task.reference.serialize()): task for task in make_tasks(11)[0]}
    mixed = "e4-fault-cascade"
    refs[mixed] = Task(mixed, "fault", compose("cascade", refs[rare].reference, refs[common].reference), 771)
    recipes = {rare: ("single", (rare,)), common: ("single", (common,)), mixed: ("cascade", (rare, common))}
    scenarios = {
        "concurrent-adaptation": ((), (), "adaptive", 0),
        "shift-during-partition": ((Fault(4, "partition", (("east", "west"), (FOUNDER, "north"))),
                                   Fault(19, "heal", (("east", "west"), (FOUNDER, "north")))), (), "adaptive", 0),
        "crash-during-warmup": ((Fault(6, "crash", ("east",)), Fault(14, "recover", ("east",))), (), "adaptive", 0),
        "reserve-failure": ((Fault(23, "crash", ("north",)), Fault(29, "recover", ("north",))), (), "adaptive", 1),
        "eviction-stale-ad-between-stages": ((Fault(3, "evict-cache", ("west", common)),),
                                             (PacketRule("rpc", 1, "delay", 2),), "fixed", 0),
        "interrupted-acquisition": ((), (PacketRule("cache", 1, "drop"),), "adaptive", 0),
    }
    for label, (faults, rules, mode, reserve) in scenarios.items():
        initial = {FOUNDER: ({common: common_package}, (common,)),
                   "east": ({rare: rare_package, common: common_package}, (rare,)),
                   "west": ({common: common_package}, ()),
                   "north": ({rare: rare_package, common: common_package}, ())}
        assigned = dict.fromkeys(initial, common)
        jobs = [Job(i, 1 + i % 3, ("east", "north")[i % 2], rare, ("0", "1") * 6) for i in range(12)]
        jobs.sort(key=lambda job: job.tick)
        if label == "shift-during-partition":
            jobs = [Job(i, 5 + i % 3, "east", rare, ("0", "1") * 7) for i in range(8)]
            jobs.append(Job(8, 22, "north", mixed, ("0", "1")))
            jobs.sort(key=lambda job: job.tick)
        if label == "crash-during-warmup":
            jobs.append(Job(20, 18, "east", rare, ("0", "1")))
        if label == "reserve-failure":
            jobs = [Job(0, 24, "west", rare, ("0", "1")), Job(1, 32, "west", rare, ("1", "1"))]
        if label == "eviction-stale-ad-between-stages":
            initial = {FOUNDER: ({rare: rare_package}, (rare,)),
                       "north": ({common: common_package}, (common,)), "west": ({common: common_package}, ())}
            assigned = {FOUNDER: rare, "north": common, "west": common}
            jobs = [Job(0, 2, FOUNDER, mixed, ("0", "1", "1"))]
        if label == "interrupted-acquisition":
            initial["north"] = ({rare: rare_package}, ())
            assigned["north"] = rare
            jobs = [Job(i, 3 + i // 4 * 5, "north", common, ("0", "1") * 2) for i in range(28)]
        exp = RoleExperiment(11, mode, reserve, catalog, initial, recipes, (rare, common), rare, DOMAINS,
                             assigned, faults=faults, rules=rules)
        if label in ("eviction-stale-ad-between-stages", "interrupted-acquisition"):
            for name in initial:
                exp.advertise(name)
        output = verified_run(exp, jobs, refs, ticks=56)
        require(not output["counterexamples"], f"Custody safety failed for {label}")
        metrics = output["metrics"]
        if label == "concurrent-adaptation":
            changes = {e["node"] for e in output["events"] if e["event"] == "execution_role_change"}
            require({"east", "north"} <= changes, "The concurrent schedule did not switch both workers")
        elif label == "crash-during-warmup":
            starts = [e for e in output["events"] if e["event"] == "role_initialization" and e["node"] == "east"]
            require(starts[0]["tick"] < 6 < starts[0]["ready"] and exp.responses[20]["ok"],
                    "Warmup failure did not exercise restart and recovery")
        elif label == "shift-during-partition":
            require(metrics.get("execution_role_change", 0) > 0 and exp.responses[8]["ok"], "Partition test failed")
        elif label == "reserve-failure":
            require(metrics.get("destination_committed", 0) == 1 and exp.responses[0]["ok"] and exp.responses[1]["ok"],
                    "Reserve crash should leave the primary usable")
        elif label == "eviction-stale-ad-between-stages":
            require(metrics.get("rpc_miss", 0) > 0 and exp.responses[0]["ok"], "Stale route did not recover")
        elif label == "interrupted-acquisition":
            require(any(e["event"] == "drop" and e["kind"] == "cache" for e in output["events"])
                    and metrics.get("cache_admitted", 0) > 0, "Cache retry did not commit")
        yield label, output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "verify", "faults"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--seeds", nargs="+", type=int, default=SEEDS)
    args = parser.parse_args()
    if len(set(args.seeds)) != len(args.seeds):
        parser.error("Seeds must be distinct")
    if args.action == "faults":
        args.output.mkdir(parents=True, exist_ok=False)
        for label, output in fault_cases():
            record(args.output / f"{label}.json.gz", output, False)
            print(label, flush=True)
    else:
        run_benchmark(args.output, tuple(args.seeds), args.action == "verify")


if __name__ == "__main__":
    main()
