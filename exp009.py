"""Run and independently replay the bounded offline Experiment 009 study."""

import argparse
from collections import Counter
from pathlib import Path
import sys

import exp006
import exp007
import exp008
import exp008_profile
from substrate.computation import require
from substrate.machine import canonical_json, digest
from substrate.measurement_host import affinity, host_info, set_affinity
from substrate.mobility_benchmark import prior_calibration, report, run_block, sensitivity
from substrate.mobility_study import DEV, REGIMES, SEEDS, build_portfolio, check_portfolio, contract_for, task_keys

ROOT = Path(__file__).resolve().parent
PREVIOUS_MANIFEST = "ff4c7aa564e16f9e0429511fc94bdab5c945c233878997f525aef7fd6182a04a"
SOURCES = ("exp009.py", "substrate/mobility.py", "substrate/mobility_study.py",
           "substrate/mobility_benchmark.py", "EXP009_RESEARCH_DESIGN.md")


def history():
    paths = [p for p in (ROOT / "exp008-evidence").rglob("*") if p.is_file()]
    paths.extend(ROOT.glob("EXP008_*.md"))
    paths.extend(ROOT.glob("exp008*.py"))
    paths.extend(ROOT / name for name in exp008.SOURCES)
    paths.append(ROOT / "tests/test_lifecycle_validation.py")
    keys = {p.relative_to(ROOT).as_posix(): digest(p.read_bytes()) for p in paths}
    return {"earlier": exp008_profile.history(), "exp008_files": len(keys),
            "exp008_sha256": digest(canonical_json(keys))}


def baseline():
    root = ROOT / "exp008-evidence/held-out-002"
    require(digest((root / "manifest.json").read_bytes()) == PREVIOUS_MANIFEST and
            exp006.directory_manifest(root) == exp006.read(root / "manifest.json"), "Experiment 008 archive differs")
    env = exp006.read(root / "environment.json")
    require(env["history"] == exp008_profile.history(), "Earlier history differs")
    require(all(digest((ROOT / path).read_bytes()) == key for path, key in env["source"].items()),
            "Experiment 008 source differs")
    blocks = [exp006.read(path) for path in sorted(root.glob("[0-9]*.json.gz"))]
    comparisons = {}
    for regime, horizon, control in (("thin", 12, "never"), ("thin", 36, "never"), ("thin", 72, "never"),
                                      ("thin", 72, "reset"), ("thin-flex", 72, "never")):
        group = [b for b in blocks if b["regime"] == regime]
        result = exp008._comparison(group, "forecast", control, horizon)
        comparisons[f"{regime}/{horizon}/{control}"] = result
    earlier = exp008_profile.baseline()["discovery_recomputed"]
    delta = {key: row["totals"][0] - row["totals"][1] for key, row in earlier.items()}
    return {"manifest": PREVIOUS_MANIFEST, "evidence_files": len(exp006.read(root / "manifest.json")),
            "historical_digests": history(), "comparisons": comparisons, "exp007_delta": delta,
            "exp007_retention_and_verification_fraction": (delta["verification"] + delta["retention"]) / delta["elapsed"]}


def source():
    files = {name: digest((ROOT / name).read_bytes()) for name in SOURCES}
    return {"files": files, "source_sha256": digest(canonical_json(files)), "git_revision": None}


def key_map(rows):
    return {tuple(row["task"]): row for row in rows}


def paired_reports(blocks):
    return {regime: report([b["rows"] for b in blocks if b["regime"] == regime], exp006.paired)
            for regime in REGIMES}


def behavioral_split(training, experiment):
    records = {}
    for name, rows in (("development", training), ("evaluation", experiment)):
        records[name] = {digest(canonical_json(contract_for(key).machine.rows)) for key in rows if key[1] != "reserve"}
    return {"development": len(records["development"]), "evaluation": len(records["evaluation"]),
            "shared_transition_rows": len(records["development"] & records["evaluation"])}


def run(root, length, held):
    root.mkdir()
    (root / "objects").mkdir()
    origin = baseline()
    exp006.write(root / "baseline.json", origin)
    host = host_info()
    set_affinity([affinity()[0]])
    exp006.write(root / "environment.json", {"host": host, "source": source(), "cpu": affinity()[0],
                                           "length": length, "held": held, "seeds": SEEDS if held else DEV})
    def build(seeds, is_held):
        return [build_portfolio(key, exp007._wire, lambda blob: exp008.store(root, blob))
                for seed in seeds for key in task_keys(seed, is_held)]
    training = key_map(build(DEV, False))
    portfolios = key_map(build(SEEDS, True)) if held else training
    exp006.write(root / "training.json.gz", list(training.values()))
    exp006.write(root / "portfolios.json.gz", list(portfolios.values()))
    split = behavioral_split(training, portfolios)
    if held:
        require(split["shared_transition_rows"] == 0, "Family split crossed transition identities")
    exp006.write(root / "split.json", split)
    priors = prior_calibration(training)
    exp006.write(root / "priors.json", priors)
    blocks = []
    for seed in (SEEDS if held else DEV):
        for regime in REGIMES:
            block = {"seed": seed, "regime": regime, "rows": run_block(seed, regime, length, held, portfolios, priors)}
            exp006.write(root / f"{seed}-{regime}.json.gz", block)
            blocks.append(block)
            print(f"Completed {seed} / {regime}", flush=True)
    subset = list(portfolios.values())
    exp006.write(root / "sensitivity.json.gz", sensitivity(subset[::max(1, len(subset) // 12)]))
    exp006.write(root / "summary.json", paired_reports(blocks))
    require(history() == origin["historical_digests"], "Historical evidence changed during run")
    exp006.write(root / "manifest.json", exp006.directory_manifest(root))
    print("Evidence sealed", flush=True)


def audit(root):
    files = exp006.read(root / "manifest.json")
    require(exp006.directory_manifest(root) == files, "Evidence files differ")
    require(baseline() == exp006.read(root / "baseline.json"), "Historical reproduction differs")
    env = exp006.read(root / "environment.json")
    require(env["source"] == source(), "Study source changed")
    training = key_map(exp006.read(root / "training.json.gz"))
    portfolios = key_map(exp006.read(root / "portfolios.json.gz"))
    require(set(training) == set(task_keys(DEV[0], False)), "Training contracts differ")
    require(set(portfolios) == {key for seed in env["seeds"] for key in task_keys(seed, env["held"])},
            "Evaluation contracts differ")
    require(behavioral_split(training, portfolios) == exp006.read(root / "split.json"), "Split differences")
    checks = sum(check_portfolio(key, row, lambda key: exp008.read_object(root, key), exp007._wire)
                 for key, row in {**training, **portfolios}.items())
    priors = prior_calibration(training)
    require(priors == exp006.read(root / "priors.json"), "Calibration differs")
    blocks = []
    for seed in env["seeds"]:
        for regime in REGIMES:
            block = exp006.read(root / f"{seed}-{regime}.json.gz")
            rows = run_block(seed, regime, env["length"], env["held"], portfolios, priors, block["rows"])
            require(rows == block["rows"], "Strategy, resource or arithmetic replay differed")
            for step in rows:
                require(all(sum(e["requests"] for e in data) == step["work"] for data in step["arms"].values()),
                        "Work differs across strategies")
            blocks.append(block)
    require(paired_reports(blocks) == exp006.read(root / "summary.json"), "Summary differs")
    exclude = max(1, len(portfolios) // 12)
    require(sensitivity(list(portfolios.values())[::exclude]) == exp006.read(root / "sensitivity.json.gz"),
            "Resource sensitivity differs")
    print(f"Audited {len(files)} sealed files, {checks} exact admissions, {len(blocks)} matched blocks.")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=("baseline", "run", "verify"))
    p.add_argument("root", type=Path)
    p.add_argument("--development", action="store_true")
    p.add_argument("--length", type=int, choices=(12, 36, 72, 144), default=144)
    options = p.parse_args()
    if options.command == "baseline":
        options.root.mkdir()
        exp006.write(options.root / "baseline.json", baseline())
        exp006.write(options.root / "manifest.json", exp006.directory_manifest(options.root))
    elif options.command == "run":
        run(options.root, options.length, not options.development)
    else:
        audit(options.root)


if __name__ == "__main__":
    main()
