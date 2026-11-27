"""Post-factorial evaluation of selective adaptation on separate held-out seeds."""

import argparse
from dataclasses import asdict
from pathlib import Path

from benchmark import intervals, load_json, require
from exp002 import fault_fixtures, fixture, record
from exp003 import DOMAINS, verified_run
from exp004 import CASES, TICKS, calibrate, faults_for, historical, initial_state, metrics_for, workload
from substrate.collective import FOUNDER, Job
from substrate.evaluator import make_tasks
from substrate.machine import canonical_json, digest
from substrate.selective_role import SelectiveExperiment


SEEDS = (347, 349, 353, 359, 367, 373)
TEST_CASES = ("stable", "reversal", "alternating", "novel", "reversal-tight-cpu", "reversal-correlated")
MODES = ("fixed", "adaptive", "selective")


def rollback_case():
    catalog, rare, common = fault_fixtures()
    refs = {digest(task.reference.serialize()): task for task in make_tasks(11)[0]}
    initial = {FOUNDER: ({common.key: common}, (common.key,)),
               "east": ({rare.key: rare, common.key: common}, (rare.key,))}
    assignment = dict.fromkeys(initial, common.key)
    recipes = {key: ("single", (key,)) for key in (rare.key, common.key)}
    jobs = []
    for tick in (2, 4, 7, 10, 13, 16, 19, 22, 25, 28, 31):
        key = rare.key if tick < 11 else common.key
        start = len(jobs)
        jobs.extend(Job(start + i, tick, "east", key, ("0", "1") * 12) for i in range(5))
    exp = SelectiveExperiment(11, "selective", 0, catalog, initial, recipes, tuple(recipes), rare.key, DOMAINS, assignment)
    output = verified_run(exp, jobs, refs, ticks=50)
    require(output["metrics"].get("rollbacks", 0) >= 1, "Rollback fixture needs a rejected trial")
    require(exp.assignment["east"] == common.key and not output["counterexamples"],
            "Rollback did not restore the prior execution role")
    return output


def summarize(rows):
    output = {}
    for case in TEST_CASES:
        by_seed = {(r["seed"], r["mode"]): r for r in rows if r["case"] == case}
        output[case] = {
            f"selective-minus-{other}": {
                metric: intervals([by_seed[seed, "selective"].get(metric, 0) - by_seed[seed, other].get(metric, 0)
                                   for seed in SEEDS])
                for metric in ("served", "rare_served", "modeled_cost", "cost_per_success", "execution_role_change",
                               "role_warmup_node_ticks", "rollbacks")
            } for other in ("fixed", "adaptive")
        }
    return output


def benchmark(root, primary, verify=False):
    history = historical()
    data = primary.read_bytes()
    done = load_json(primary)
    require(len(done.get("runs", [])) >= 480 and "paired" in done, "The primary factorial run must be complete")
    if not verify:
        root.mkdir(parents=True, exist_ok=False)
    record(root / "settings.json", {"experiment": "SOIS-004-selective", "primary_sha256": digest(data),
                                   "seeds": SEEDS, "cases": TEST_CASES, "history": history, "reserve": 1}, verify)
    fault = rollback_case()
    record(root / "faults" / "rollback.json.gz", fault, verify)
    rows = []
    for seed in SEEDS:
        directory = root / f"seed-{seed}"
        try:
            catalog, packages, references, primitives, recipes = fixture(directory / "learning", seed, verify)
            calibration, _ = workload(seed, "stable", primitives, recipes, references, calibration=True)
            for label in TEST_CASES:
                condition = CASES[label]
                jobs, metadata = workload(seed, condition.shift, primitives, recipes, references)
                initial, cfg = initial_state(seed, condition, packages, primitives)
                fixed, scores = calibrate(calibration, initial, cfg, recipes)
                record(directory / f"{label}-inputs.json", {
                    "fixed": fixed, "training_surrogate": scores, "shift": metadata,
                    "training_sha256": digest(canonical_json([asdict(job) for job in calibration])),
                }, verify)
                matched = None
                for mode in MODES:
                    exp = SelectiveExperiment(seed, mode, 1, catalog, initial, recipes, primitives,
                                              primitives[-1], DOMAINS, fixed, configurations=cfg,
                                              faults=faults_for(seed, condition, initial, primitives[-1]),
                                              max_delay=condition.delay, loss_percent=4,
                                              transfer_surcharge=condition.transfer)
                    output = verified_run(exp, jobs, references, ticks=TICKS)
                    record(directory / f"{label}-{mode}.json.gz", output, verify)
                    values = metrics_for(output, exp, jobs, metadata)
                    matched = values["storage_history"] if matched is None else matched
                    require(values["storage_history"] == matched, "Secondary package and custody histories diverged")
                    rows.append({"seed": seed, "case": label, "mode": mode, **values})
        except (RuntimeError, ValueError, OSError) as error:
            if not verify:
                record(root / "failure.json", {"seed": seed, "error": str(error), "type": type(error).__name__}, False)
            raise
        print(f"{'Audited' if verify else 'Completed'} selective seed {seed}", flush=True)
    result = {"runs": rows, "paired": summarize(rows), "rollback_fixture": fault["metrics"]}
    record(root / "summary.json", result, verify)
    require(historical() == history, "Historical evidence changed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "verify"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--primary", type=Path, default=Path("exp004-evidence/held-out-001/summary.json"))
    args = parser.parse_args()
    benchmark(args.output, args.primary, args.action == "verify")


if __name__ == "__main__":
    main()
