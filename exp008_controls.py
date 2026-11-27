"""Replay additional matched controls against a completed evidence directory."""

from collections import Counter
from pathlib import Path
import sys

import exp006
import exp008
from substrate.lifecycle import Demand, synthesis_action


SEARCH_PHASES = ("enumeration_and_fitting", "canonicalization", "root_equivalence", "wire_and_artifact")


def evaluate(source, residual_path):
    environment = exp006.read(source / "environment.json")
    residual = exp006.read(residual_path)
    groups = {}
    immediate = []
    measured_batches = {}
    for regime in exp008.REGIMES:
        seeds, checkpoints = [], {n: [] for n in (12, 36, 72)}
        for seed in environment["seeds"]:
            block = exp006.read(source / f"{seed}-{regime}.json.gz")
            data = {"gate_no_library": 0, "gate_searches": 0, "forecast": 0, "baseline": 0, "forecast_residual_bound": 0,
                    "hindsight_conventional": 0, "discovery_wall_ns": 0, "bench_requests": 0, "episodes": 0}
            for row in block["episodes"]:
                for arm, decision in row["arms"].items():
                    immediate.extend(f"{seed}/{regime}/{arm}/{row['episode']}/{entry['blob']}"
                                     for entry in decision["added"] if entry["blob"] in decision["evicted"]
                                     and entry["blob"] not in decision["live"])
                actual = Demand(**row["actual"])
                forecast = Demand(**row["forecast"])
                control = row["arms"]["never"]
                search = row["arms"]["reset"]
                sample = block["measurements"][row["contract"]]
                assets = object.__new__(exp008.TaskAssets)
                assets.controls, assets.options, assets.measured = sample["controls"], sample["options"], sample["samples"]
                bytes_at_stake = 0.40 * assets.options[control["conventional"]]["wire"]
                if control["conventional_fallback"]:
                    rpc = 0.4 * forecast.requests * (128 + 2 * forecast.latency_ns * forecast.bandwidth / 1e9)
                    bytes_at_stake = min(bytes_at_stake, rpc / max(1, forecast.copies))
                search_on = synthesis_action("forecast", forecast, 12_000_000, bytes_at_stake, 25_000)
                added = sum(search["acquisition_wall"].get(phase, 0) for phase in SEARCH_PHASES) if search_on else 0
                options = search["portfolio"] if search_on else control["portfolio"]
                key, local = assets.choose(options, forecast, regime != "thin")
                local = local or not assets.known(key, actual)[0]
                key = assets.controls[0] if local else key
                data["gate_no_library"] += exp008.operation(
                    assets, key, actual, row["setup_ns"] + added + sum(control["acquisition_wall"].values()), local
                )["total_ns"]
                data["gate_searches"] += search_on
                data["forecast"] += row["arms"]["forecast"]["cost"]["total_ns"]
                data["baseline"] += control["cost"]["total_ns"]
                data["forecast_residual_bound"] += residual["forecast"]["max_ns"]
                data["hindsight_conventional"] += row["conventional_hindsight"][0] + row["setup_ns"]
                data["episodes"] += 1
                if data["episodes"] in checkpoints:
                    checkpoints[data["episodes"]].append(data.copy())
            for case in block["measurements"].values():
                for key, sample in case["samples"].items():
                    marker = (seed, key, sample["warm_wall_ns"], sample["cpu_batch_ns"], sample["requests"])
                    measured_batches[marker] = sample
            data["bench_requests"] = sum(s["requests"] for case in block["measurements"].values()
                                         for s in case["samples"].values())
            seeds.append(data)
        forecast = [row["forecast"] for row in seeds]
        pessimistic = [row["forecast"] + row["forecast_residual_bound"] for row in seeds]
        groups[regime] = {
            "forecast_vs_gate_only": exp006.paired(forecast, [row["gate_no_library"] for row in seeds]),
            "forecast_vs_optimistic_conventional": exp006.paired(forecast, [row["hindsight_conventional"] for row in seeds]),
            "forecast_with_residual_vs_conventional": exp006.paired(pessimistic, [row["baseline"] for row in seeds]),
            "max_forecast_residual_ns_per_episode": residual["forecast"]["max_ns"],
            "gate_no_library_searches": sum(row["gate_searches"] for row in seeds),
            "seeds": seeds,
            "horizons": {str(n): {
                "gate_only": exp006.paired([r["forecast"] for r in rows], [r["gate_no_library"] for r in rows]),
                "hindsight_conventional": exp006.paired([r["forecast"] for r in rows],
                                                       [r["hindsight_conventional"] for r in rows]),
                "decision_residual": exp006.paired([r["forecast"] + r["forecast_residual_bound"] for r in rows],
                                                  [r["baseline"] for r in rows])
            } for n, rows in checkpoints.items() if rows},
        }
    groups["integrity"] = {"measured_portfolio_requests": sum(row["requests"] for row in measured_batches.values()),
                           "measured_portfolio_batches": len(measured_batches), "immediately_evicted_entries": immediate}
    return groups


if __name__ == "__main__":
    root = Path(sys.argv[2])
    data = evaluate(Path(sys.argv[1]), exp008.ROOT / "exp008-evidence/sensitivity-001/decision-overhead.json")
    root.mkdir()
    exp006.write(root / "matched-controls.json", data)
    ledger = exp006.read(Path(sys.argv[1]) / "component-ledger.json.gz")
    for key in data["integrity"]["immediately_evicted_entries"]:
        entry = ledger[key]
        assert entry["byte_episodes"] == 0 and entry["search_reuses"] == 0
        entry["evicted_episode"] = int(key.split("/")[3])
    exp006.write(root / "component-ledger-reviewed.json.gz", ledger)
    exp006.write(root / "manifest.json", exp006.directory_manifest(root))

