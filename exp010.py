"""Run and replay SOIS-010 beyond the Mealy transition-table substrate."""

import argparse
from collections import Counter
from pathlib import Path
from statistics import median
import sys

import exp006
import exp007
import exp008
import exp009
import exp009_analysis
import exp009_validation
from substrate.bounded_study import (ARMS, DEVELOPMENT, HORIZONS, PLACEMENT, SEEDS, Portfolio,
                                    placement_block, run_block, split)
from substrate.computation import require
from substrate.machine import canonical_json, digest
from substrate.measurement_host import affinity, host_info, memory, set_affinity

ROOT = Path(__file__).resolve().parent
SOURCE_FILES = ("exp010.py", "EXP010_RESEARCH_DESIGN.md", "tests/test_bounded_computation.py",
                "substrate/bounded_ir.py", "substrate/bounded_contracts.py", "substrate/bounded_native.py",
                "substrate/bounded_search.py", "substrate/bounded_study.py")
ANCHORED = {
    "held-out-001": "de980d03aaf7c57e4812987178b536af50619536a46e5ccee37a085d69e46892",
    "validation-003": "c9666c47fdb3f1931fdc9e4f786cf418099c15596cf3996bb6a0b4a42ede90ab",
    "analysis-003": "65e9d3aa58b8e612f828fd2b71be7f384ba2036bf9511d5a4963a2a592fe0fc9",
}


def history():
    evidence = [ROOT / "evidence", *(ROOT / f"exp{i:03}-evidence" for i in range(2, 10))]
    paths = [path for folder in evidence for path in folder.rglob("*") if path.is_file()]
    paths.extend(path for pattern in ("EXP00*.md", "exp00*.py", "benchmark.py", "candidate_worker.py",
                                     "model_compare.py", "model_worker.py", "VALIDATION_REPORT.md")
                 for path in ROOT.glob(pattern))
    paths.extend(path for folder in ("substrate", "tests") for path in (ROOT / folder).glob("*.py")
                 if path.relative_to(ROOT).as_posix() not in SOURCE_FILES)
    keys = {p.relative_to(ROOT).as_posix(): digest(p.read_bytes()) for p in paths}
    return {"files": len(keys), "sha256": digest(canonical_json(keys))}


def source():
    files = {name: digest((ROOT / name).read_bytes()) for name in SOURCE_FILES}
    return {"files": files, "sha256": digest(canonical_json(files)), "git_revision": None}


def baseline(snapshot=None):
    prior = ROOT / "exp009-evidence"
    for name, key in ANCHORED.items():
        path = prior / name
        require(digest((path / "manifest.json").read_bytes()) == key and
                exp006.directory_manifest(path) == exp006.read(path / "manifest.json"),
                "Anchored Experiment 009 archive changed")
    main = prior / "held-out-001"
    env = exp006.read(main / "environment.json")
    require(env["source"] == exp009.source(), "Experiment 009 source changed")
    checks = {}
    comparisons = (("conventional", "always-remote"), ("conventional", "always-transfer"),
                   ("forecast", "conventional"), ("learned", "conventional"), ("centralized", "forecast"))
    for regime in ("rpc", "bulk", "shift"):
        blocks = [exp006.read(path)["rows"] for path in sorted(main.glob(f"*-{regime}.json.gz"))]
        sums = {arm: [sum(e["total_ns"] for ep in block for e in ep["arms"][arm]) for block in blocks]
                for arm in {arm for pair in comparisons for arm in pair}}
        checks[regime] = {f"{a}/{b}": exp006.paired(sums[a], sums[b]) for a, b in comparisons}
    derived = exp009_analysis.analyze(main, prior / "validation-003")
    live = exp006.read(prior / "validation-003/live-synthesis.json")
    return {"archives": ANCHORED, "history": history() if snapshot is None else snapshot,
            "comparisons": checks, "rare": derived["rare_route_operating_points"]["4000/4"],
            "live": [{name: row["source"][name] for name in ("queries", "source_reused", "kept")} |
                     {"key": row["key"], "proof": row["proof"], "requests": row["verified_requests"]}
                     for row in live["rows"]]}


def baseline_capture(path):
    path.mkdir()
    original = baseline()
    exp006.write(path / "reproduction.json", original)
    live = exp009_validation.live_synthesis(ROOT / "exp009-evidence/held-out-001")
    exp006.write(path / "physical-live-reproduction.json", live)
    expected = original["live"]
    for row, sealed in zip(live["rows"], expected, strict=True):
        require(row["key"] == sealed["key"] and row["proof"] == sealed["proof"] and
                row["verified_requests"] == sealed["requests"] and
                all(row["source"][name] == sealed[name] for name in ("queries", "source_reused", "kept")),
                "Physical prior-experiment reproduction differed")
    require(history() == original["history"], "Historical files changed during reproduction")
    exp006.write(path / "manifest.json", exp006.directory_manifest(path))


def row_summary(rows, arm):
    totals = Counter()
    phase_wall, phase_cpu, family = Counter(), Counter(), {}
    for episode in rows:
        result = episode["arms"][arm]
        phase_wall.update(result["phases"]["wall"])
        phase_cpu.update(result["phases"]["cpu"])
        totals.update(result["route_cost"])
        family_name = episode["case"]["task"][0]
        metrics = family.setdefault(family_name, Counter())
        metrics.update(episodes=1, proposals=result["search"]["attempts"],
                       discovery_wall=sum(result["phases"]["wall"].values()),
                       exact_rejections=len(result["rejections"]), root_hits=int(result["root_reuse"]),
                       linked=int(bool(result["dependencies"])), solved=int(result["solution"] is not None),
                       unresolved=int(bool(result["synthesized"] and result["solution"] is None)),
                       selected_new=int(bool(result["solution"] and result["solution"] == result["plan"][1])),
                       retained=int(result["retained"] is not None), requests=result["requests"])
        totals[f"route/{result['plan'][0]}"] += 1
        totals["residency_hits"] += int(result["plan"][2])
        totals["proposals"] += result["search"]["attempts"]
        totals["requests"] += result["requests"]
        totals["all_ns"] += result["total_ns"]
        totals["peak_destination_bytes"] = max(totals["peak_destination_bytes"], result["destination_bytes"])
        totals["peak_source_bytes"] = max(totals["peak_source_bytes"], result["source_bytes"])
    return {"total": dict(totals), "phases": {"wall": dict(phase_wall), "cpu": dict(phase_cpu)},
            "family": {f: dict(t) for f, t in family.items()}}


def summary(blocks, placement, profiles):
    prefixes = {}
    for h in HORIZONS:
        if h > min(len(rows) for rows in blocks):
            continue
        detail = [{arm: row_summary(block[:h], arm) for arm in ARMS} for block in blocks]

        def compare(arm, control, key):
            return exp006.paired([block[arm]["total"][key] for block in detail],
                                 [block[control]["total"][key] for block in detail])

        prefixes[str(h)] = {"detail": detail, "effects": {
            arm: {control: {k: compare(arm, control, k) for k in ("all_ns", "proposals")}
                  for control in ("conventional", "fresh", "complete") if arm != control} for arm in ARMS}}
    phases = {}
    for phase in ("thin", "fast", "bulk"):
        detail = [tuple(row for row in block if row["case"]["context"] == phase) for block in blocks]
        phases[phase] = {arm: [row_summary(rows, arm) for rows in detail] for arm in ARMS}
    placement_effects = {}
    for arm in PLACEMENT[1:]:
        controls = ("conventional", "generic-then-place") if arm != "generic-then-place" else ("conventional",)
        placement_effects[arm] = {control: {metric: exp006.paired(
            [sum(r["arms"][arm][metric] for r in items) for items in placement],
            [sum(r["arms"][control][metric] for r in items) for items in placement])
            for metric in ("total_ns", "runtime_ns")} for control in controls}
    cases = [r for rows in placement for r in rows]
    for row in cases:
        require(all(p["attempts"] <= 96 for p in row["pools"].values()), "Proposal bound exceeded")
    usage = {"profiles": len(profiles), "exact_domain_points": sum(p["proof"]["points"] for p in profiles.values()),
             "physical_requests": sum(p["checked_requests"] for p in profiles.values()),
             "cpu_timed_requests": sum(p["cpu_service_requests"] for p in profiles.values())}
    return {"prefixes": prefixes, "regimes": phases, "placement": {
        "effects": placement_effects, "cases": len(cases),
        "different_candidate_sets": sum(set(r["pools"]["generic"]["pool"]) != set(r["pools"]["guided"]["pool"])
                                        for r in cases),
        "different_routes": sum(r["arms"]["joint-same-pool"]["route"] != r["arms"]["joint-guided-pool"]["route"]
                                for r in cases),
        "improved_same_pool_operating_points": sum(
            r["arms"]["joint-same-pool"]["runtime_ns"] < r["arms"]["generic-then-place"]["runtime_ns"]
            for r in cases),
        "selected_synthesized_route": {arm: sum(r["arms"][arm]["route"][1] in
                                           {p for v in r["pools"].values() for p in v["pool"]} for r in cases)
                                      for arm in PLACEMENT}},
        "verification": usage}


def run(path, pilot):
    path.mkdir()
    (path / "objects").mkdir()
    previous = baseline()
    exp006.write(path / "baseline.json", previous)
    host = host_info()
    set_affinity([affinity()[0]])
    seeds = DEVELOPMENT if pilot else SEEDS
    length = 36 if pilot else 120
    exp006.write(path / "environment.json", {"source": source(), "host": host, "cpu": affinity()[0],
                                            "pilot": pilot, "seeds": seeds, "length": length,
                                            "guidance": {"condition": "offline-classical", "model_calls": 0,
                                                         "model_tokens": 0}, "initial_memory": memory()})
    exp006.write(path / "split.json", split())
    portfolio = Portfolio(exp007._wire, lambda blob: exp008.store(path, blob))
    blocks, placement = [], []
    for seed in seeds:
        rows = run_block(seed, length, pilot, portfolio)
        exp006.write(path / f"episodes-{seed}.json.gz", rows)
        blocks.append(rows)
        places = placement_block(seed, pilot, portfolio)
        exp006.write(path / f"placement-{seed}.json.gz", places)
        placement.append(places)
        print(f"Completed {seed} with {len(portfolio.measured)} calibrated executables", flush=True)
    exp006.write(path / "profiles.json.gz", portfolio.measured)
    exp006.write(path / "summary.json", summary(blocks, placement, portfolio.measured))
    exp006.write(path / "process-memory.json", memory())
    require(history() == previous["history"], "Historical material changed during the study")
    exp006.write(path / "manifest.json", exp006.directory_manifest(path))
    print("Evidence sealed", flush=True)


def replay(path):
    manifest = exp006.read(path / "manifest.json")
    require(exp006.directory_manifest(path) == manifest, "Evidence integrity failure")
    require(baseline() == exp006.read(path / "baseline.json"), "Experiment 009 baseline changed")
    env = exp006.read(path / "environment.json")
    require(source() == env["source"] and canonical_json(split()) == canonical_json(exp006.read(path / "split.json")),
            "Source or domain split changed")
    measurements = exp006.read(path / "profiles.json.gz")
    portfolio = Portfolio(exp007._wire, None, measurements, lambda key: exp008.read_object(path, key))
    blocks, placement = [], []
    for seed in env["seeds"]:
        old = exp006.read(path / f"episodes-{seed}.json.gz")
        rows = run_block(seed, env["length"], env["pilot"], portfolio, old)
        require(canonical_json(old) == canonical_json(rows), "Discovery or lifecycle replay differs")
        for row in rows:
            require({r["requests"] for r in row["arms"].values()} == {row["case"]["work"]["requests"]},
                    "Unequal useful work")
        blocks.append(rows)
        old = exp006.read(path / f"placement-{seed}.json.gz")
        places = placement_block(seed, env["pilot"], portfolio, old)
        require(canonical_json(old) == canonical_json(places), "Placement replay differed")
        placement.append(places)
    require(portfolio.checked == set(measurements), "An executable was not audited")
    require(canonical_json(summary(blocks, placement, measurements)) ==
            canonical_json(exp006.read(path / "summary.json")), "Paired aggregation changed")
    print(f"Audited {len(manifest)} files, {len(portfolio.checked)} exact executable proofs "
          f"and {sum(map(len, blocks))} matched episodes.")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("baseline", "pilot", "run", "verify"))
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    if args.command == "baseline":
        baseline_capture(args.path)
    elif args.command == "verify":
        replay(args.path)
    else:
        run(args.path, args.command == "pilot")


if __name__ == "__main__":
    main()
