"""Derived paired controls and operating points for the sealed mobility study."""

import argparse
from collections import Counter
from pathlib import Path
from statistics import median

import exp006
from substrate.computation import require
from substrate.machine import digest
from substrate.mobility import Artifact, EXISTING, Link, NEW, Plan, REMOTE, RUNTIME_BYTES, Resources, Work, offer_cost
from substrate.mobility_benchmark import KNOWN


def analyze(study, validation):
    cases = exp006.read(study / "portfolios.json.gz")
    portfolios = exp006.read(study / "training.json.gz") + cases
    actual = Counter()
    novelty = Counter()
    cache_timing = {}
    for row in portfolios:
        distinct = {v["artifact"]["key"]: v["runtime"] for v in row["candidates"].values()}
        for rate in distinct.values():
            actual["calibration"] += rate["calibration_requests"]
            actual["holdout"] += rate["heldout_requests"]
    for row in cases:
        known = {row["candidates"][label]["artifact"]["key"] for label in KNOWN}
        for label in ("compact", "compute"):
            if row["candidates"][label]["artifact"]["key"] not in known:
                novelty[f"{row['task'][1]}/{label}"] += 1
    for label in (*KNOWN, "compact", "compute"):
        data = [r["candidates"][label]["destination"] for r in cases]
        cache_timing[label] = {phase: median(row[phase] for row in data) for phase in ("exact", "cache")}
    phases = {}
    blocks = [exp006.read(path)["rows"] for path in sorted(study.glob("*-shift.json.gz"))]
    for context in ("rpc", "bulk", "queue"):
        def totals(arm, remove_exchange=False):
            return [sum(entry["total_ns"] - (entry["cost"].get("coordination_network", 0) if remove_exchange else 0)
                        for step in block if step["context"] == context for entry in step["arms"][arm])
                    for block in blocks]
        forecast = totals("forecast")
        phases[context] = {arm: exp006.paired(totals(arm), forecast) for arm in (
            "conventional", "learned", "static", "hindsight", "centralized", "decentralized-stale")}
        phases[context]["centralized_without_exchange_cost"] = exp006.paired(totals("centralized", True), forecast)

    slow = Link(4000, 2_000_000, 0, 0)
    resources = Resources(6500, RUNTIME_BYTES + 512_000, 100)
    boundary = {}
    for bandwidth in (4000, 175_000, 4_000_000):
        link = Link(bandwidth, slow.rtt_ns, slow.queue_ns, slow.contention_ns)
        for requests in (4, 32, 96, 768):
            pair = []
            work = Work(requests, 48, 48, 1)
            for row in cases:
                if row["task"][1] != "reserve":
                    continue
                items = {label: Artifact(**record["artifact"]) for label, record in row["candidates"].items()}
                pair.append({
                    REMOTE: offer_cost(Plan(REMOTE, items["indexed"]), work, link, resources),
                    EXISTING: min(offer_cost(Plan(EXISTING, items[k]), work, link, resources) for k in KNOWN),
                    NEW: offer_cost(Plan(NEW, items["compact"]), work, link, resources),
                    "new_bytes": items["compact"].wire, "conventional_bytes": min(items[k].wire for k in KNOWN),
                })
            boundary[f"{bandwidth}/{requests}"] = {"median": {k: median(r[k] for r in pair) for k in pair[0]},
                "winners": dict(Counter(min((REMOTE, EXISTING, NEW), key=r.__getitem__) for r in pair))}
    proof = exp006.read(validation / "proofs.json")
    seeds = sorted({r["case"][0] for r in proof})
    sums = {key: [sum(r["wall"][key] for r in proof if r["case"][0] == seed) for seed in seeds]
            for key in ("full", "certificate", "enrollment")}
    full, cert, enrollment = (sums[key] for key in ("full", "certificate", "enrollment"))
    proof_effects = {
        "warm": exp006.paired(cert, full),
        "seven_checks_with_enrollment": exp006.paired([a + b for a, b in zip(cert, enrollment, strict=True)], full),
        "one_check_with_enrollment": exp006.paired([a / 7 + b for a, b in zip(cert, enrollment, strict=True)],
                                                  [a / 7 for a in full])}
    return {"measured_requests": dict(actual), "distinct_synthesis_records": dict(novelty),
            "destination_admission_ns": cache_timing, "shift_phase_comparisons": phases,
            "rare_route_operating_points": boundary, "proof_reuse": proof_effects}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=("run", "verify"))
    p.add_argument("root", type=Path)
    p.add_argument("study", type=Path)
    p.add_argument("validation", type=Path)
    options = p.parse_args()
    for directory in (options.study, options.validation):
        require(exp006.directory_manifest(directory) == exp006.read(directory / "manifest.json"), "Upstream files differ")
    data = analyze(options.study, options.validation)
    sources = {target.name: digest((target / "manifest.json").read_bytes())
               for target in (options.study, options.validation)}
    payload = {"results": data, "upstream": sources, "source": digest(Path(__file__).read_bytes())}
    if options.command == "run":
        options.root.mkdir()
        exp006.write(options.root / "derived.json", payload)
        exp006.write(options.root / "manifest.json", exp006.directory_manifest(options.root))
    else:
        require(exp006.directory_manifest(options.root) == exp006.read(options.root / "manifest.json") and
                payload == exp006.read(options.root / "derived.json"), "Paired analysis differs")
        print("Derived comparisons replayed")


if __name__ == "__main__":
    main()
