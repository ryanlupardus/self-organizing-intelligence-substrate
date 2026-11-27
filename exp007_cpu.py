"""Independent long-batch CPU validation for the sealed Experiment 007 evidence."""

import argparse
from pathlib import Path
from random import Random
from statistics import median
import sys
from time import perf_counter_ns, process_time_ns
import zlib

from benchmark import require
import exp006
import exp007
from substrate.computation import Program, node, verify_program
from substrate.invention_study import HELD_OUT, jobs
from substrate.machine import Machine, digest
from substrate.measurement_host import child_load, contention, host_info, set_affinity
from substrate.representation import Contract
from substrate.representation_study import expected, fingerprint
from substrate.synthesis import Library, extraction, observations


WINDOW_NS = 140_000_000
MIN_CPU_NS = 45_000_000


def _variants(trial):
    return {
        "retained": exp007._compact_winner(trial, "components"),
        "retained-linked": trial["arms"]["components"]["root"],
        "reset": exp007._compact_winner(trial, "reset"),
        "whole-solutions": exp007._compact_winner(trial, "solutions"),
        "ordering": exp007._compact_winner(trial, "ordering"),
        "fixed-compact": exp007._strong_control(trial),
        "indexed": trial["controls"]["indexed"],
    }


def _sample(request, workload, correct, groups):
    wall = perf_counter_ns()
    cpu = process_time_ns()
    for _ in range(groups):
        require([request(*job) for job in workload] == correct, "Long-batch service verification failed")
    used = process_time_ns() - cpu
    elapsed = perf_counter_ns() - wall
    return {"cpu_ns": used, "wall_ns": elapsed, "groups": groups, "requests": groups * len(workload),
            "result": fingerprint(correct)}


def _measure(primary, trials, seed, profile):
    rows = {}
    for trial in trials:
        contract = Contract.deserialize(exp007._read_object(primary, trial["contract"]))
        workload = jobs(contract, seed, False)
        correct = expected(contract, workload)
        variants = _variants(trial)
        order = sorted(set(variants.values()))
        Random(f"long-cpu/{seed}/{profile}/{trial['family']}").shuffle(order)
        samples = {}
        ballast = bytearray(24 * 2**20) if profile == "cache" else None
        if ballast is not None:
            for offset in range(0, len(ballast), 4096):
                ballast[offset] = 1
        for key in order:
            artifact = trial["artifacts"][key]
            request = exp007._activation(primary, artifact, key, contract)
            require([request(*job) for job in workload] == correct, "CPU warm-up service verification failed")
            estimate = trial["measurements"][key][profile]["traces"]["held-out"]["wall_ns"] * len(workload)
            groups = min(2048, max(5, int(WINDOW_NS / estimate)))
            observations = []
            for _ in range(2):
                if ballast is not None:
                    zlib.crc32(ballast)
                result = _sample(request, workload, correct, groups)
                if result["cpu_ns"] < MIN_CPU_NS and groups < 2048:
                    groups = min(2048, groups * 4)
                    result = _sample(request, workload, correct, groups)
                require(result["cpu_ns"] >= MIN_CPU_NS, "CPU batch did not span enough clock ticks")
                observations.append(result)
            samples[key] = observations
        rows[trial["family"]] = {"contract": trial["contract"], "variants": variants, "order": order, "samples": samples}
    return rows


def _per_request(rows, family, label, metric):
    variant = rows[family]
    return median(sample[metric] / sample["requests"] for sample in variant["samples"][variant["variants"][label]])


def _summary(blocks, cpu):
    output = {}
    for profile in ("idle", "cpu", "cache"):
        measurements = [value[profile] for value in cpu if profile in value]
        effects = {}
        for family in HELD_OUT:
            effects[family] = {}
            for label in ("reset", "fixed-compact", "indexed", "retained-linked"):
                effects[family][label] = exp006.paired(
                    [_per_request(data, family, "retained", "cpu_ns") for data in measurements],
                    [_per_request(data, family, label, "cpu_ns") for data in measurements])
        output[profile] = effects
    idle = [items["idle"] for items in cpu]
    amortized = {}
    for label, arm in (("retained", "components"), ("reset", "reset"), ("ordering", "ordering"),
                       ("whole-solutions", "solutions")):
        totals = []
        for block, data in zip(blocks, idle, strict=True):
            total = 0
            for trial in block["trials"]:
                family = trial["family"]
                ident = data[family]["variants"][label]
                total += trial["arms"][arm]["elapsed_ns"] + trial["measurements"][ident]["idle"]["cold_ns"]
                total += 512 * _per_request(data, family, label, "cpu_ns")
            totals.append(total / (512 * len(block["trials"])))
        amortized[label] = totals
    output["amortized_512"] = {label: exp006.paired(totals, amortized["reset"])
                               for label, totals in amortized.items() if label != "reset"}
    output["break_even"] = {}
    for family in HELD_OUT:
        break_even = []
        for block, data in zip(blocks, idle, strict=True):
            trial = next(item for item in block["trials"] if item["family"] == family)
            variants = data[family]["variants"]
            selected, control = (trial["artifacts"][variants[label]] for label in ("retained", "fixed-compact"))
            extra = trial["arms"]["components"]["elapsed_ns"]
            selected_cold = trial["measurements"][variants["retained"]]["idle"]["cold_ns"]
            control_cold = trial["measurements"][variants["fixed-compact"]]["idle"]["cold_ns"]
            gain = (_per_request(data, family, "fixed-compact", "cpu_ns")
                    - _per_request(data, family, "retained", "cpu_ns"))
            wire_gain = (control["wire_bytes"] - selected["wire_bytes"]) / 125_000 * 1e9
            break_even.append({
                "seed": block["seed"],
                "requests_if_faster": max(0, extra + selected_cold - control_cold) / gain if gain > 0 else None,
                "fresh_copies_if_smaller": extra / wire_gain if wire_gain > 0 else None,
                "cpu_ns_saved_per_request": gain,
                "modeled_ns_saved_per_copy": wire_gain,
            })
        output["break_even"][family] = break_even
    output["total_verified_requests"] = sum(
        sample["requests"] for row in cpu for group in row.values() for t in group.values()
        for variant in t["samples"].values() for sample in variant)
    return output


def _inputs(primary):
    environment = exp006.read(primary / "environment.json")
    require(environment["split"] == "held-out", "CPU extension requires held-out evidence")
    return environment, [exp006.read(primary / f"episodes-{seed}.json.gz") for seed in environment["seeds"]]


def _guard(primary, validation):
    signatures = exp006.read(primary / "split-guard.json")
    other = exp006.read(validation / "split-guard.json")
    overlap = set(signatures) & set(other)
    require(all(signatures[ident] == "clock" and other[ident] == "clock" for ident in overlap),
            "Equivalent behavior crossed the validation and held-out splits")
    return {"clock_behavior_overlap": len(overlap),
            "validation_nontraining_hashes": sum(family != "clock" for family in other.values()),
            "held_out_nontraining_hashes": sum(family != "clock" for family in signatures.values())}


def _boundary_check():
    alphabet = tuple(f"{i:02}" for i in range(16))
    rows = []
    for state in range(48):
        high, low = divmod(state, 16)
        rows.append(tuple((16 * high + ((high ^ x) + x) % 16, alphabet[low]) for x in range(16)))
    contract = Contract(Machine(alphabet, alphabet, rows))
    a, x, h = (("arg", i) for i in range(3))
    body = node("add", x, node("xor", h, x))
    program = Program(contract.key, (body, h, a))
    proof = verify_program(contract, program.serialize(), {}.__getitem__)
    points, _ = observations(contract)
    proposals, rejected = extraction(points, program, Library())
    require(rejected == 1 and not proposals, "Partial-domain abstraction escaped the extraction boundary")
    return {"contract": contract.key, "program": program.serialize().decode(), "proof": proof,
            "covered_component_points": len({(high, x) for _, x, high in points}),
            "declared_component_points": 256, "example_unobserved_parameters": [3, 0], "rejected": rejected}


def run(primary, validation, root):
    environment, blocks = _inputs(primary)
    root.mkdir(parents=True, exist_ok=False)
    cpu = environment["cpu"]
    set_affinity([cpu])
    sources = {"source": digest(Path(__file__).read_bytes()),
               "primary_manifest": digest((primary / "manifest.json").read_bytes()),
               "validation_manifest": digest((validation / "manifest.json").read_bytes()),
               "primary_sources": environment["sources"]}
    exp006.write(root / "environment.json", {"sources": sources, "host": host_info(), "cpu": cpu,
                                           "target_wall_ns": WINDOW_NS, "minimum_process_ns": MIN_CPU_NS})
    exp006.write(root / "split-check.json", _guard(primary, validation))
    exp006.write(root / "abstraction-boundary.json", _boundary_check())
    evidence = []
    for index, block in enumerate(blocks):
        seed = block["seed"]
        profiles = ["idle", "cpu", "cache"] if index in (0, len(blocks) - 1) else ["idle"]
        Random(f"long-cpu/profiles/{seed}").shuffle(profiles)
        observed, raw = {}, {}
        for profile in profiles:
            with contention(Path(__file__).resolve(), cpu, "heavy" if profile == "cpu" else "idle",
                            observed.setdefault(profile, [])):
                raw[profile] = _measure(primary, block["trials"], seed, profile)
        evidence.append(raw)
        exp006.write(root / f"cpu-{seed}.json.gz", {"profiles": raw, "contention": observed})
        print(f"Measured aggregate process CPU for seed {seed}", flush=True)
    exp006.write(root / "summary.json", _summary(blocks, evidence))
    exp006.write(root / "manifest.json", exp006.directory_manifest(root))


def audit(primary, validation, root):
    environment, blocks = _inputs(primary)
    meta = exp006.read(root / "environment.json")
    exp007._same(meta["sources"], {"source": digest(Path(__file__).read_bytes()),
                                  "primary_manifest": digest((primary / "manifest.json").read_bytes()),
                                  "validation_manifest": digest((validation / "manifest.json").read_bytes()),
                                  "primary_sources": environment["sources"]}, "CPU source lineage")
    exp007._same(exp006.read(root / "manifest.json"), exp006.directory_manifest(root), "CPU evidence manifest")
    exp007._same(exp006.read(root / "split-check.json"), _guard(primary, validation), "cross-split audit")
    exp007._same(exp006.read(root / "abstraction-boundary.json"), _boundary_check(), "component boundary")
    evidence = []
    for block in blocks:
        seed = block["seed"]
        profiles = exp006.read(root / f"cpu-{seed}.json.gz")["profiles"]
        for trial in block["trials"]:
            contract = Contract.deserialize(exp007._read_object(primary, trial["contract"]))
            workload = jobs(contract, seed, False)
            reference = expected(contract, workload)
            variants = _variants(trial)
            for raw in profiles.values():
                row = raw[trial["family"]]
                require(row["contract"] == contract.key and set(row["samples"]) == set(variants.values()),
                        "CPU benchmark candidate set changed")
                exp007._same(row["variants"], variants, "CPU arm candidate")
                for ident, samples in row["samples"].items():
                    request = exp007._activation(primary, trial["artifacts"][ident], ident, contract)
                    require([request(*job) for job in workload] == reference, "CPU replay service changed")
                    for sample in samples:
                        require(sample["groups"] * len(workload) == sample["requests"] and
                                sample["cpu_ns"] >= MIN_CPU_NS and sample["wall_ns"] > 0 and
                                sample["result"] == fingerprint(reference), "CPU sample or service count changed")
        evidence.append(profiles)
    exp007._same(exp006.read(root / "summary.json"), _summary(blocks, evidence), "CPU estimates")
    print("Verified aggregate CPU and split evidence", flush=True)


def main():
    if sys.argv[1:2] == ["load"]:
        child_load(int(sys.argv[2]), float(sys.argv[3]))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run", "verify"))
    parser.add_argument("primary", type=Path)
    parser.add_argument("validation", type=Path)
    parser.add_argument("output", type=Path)
    options = parser.parse_args()
    runner = run if options.command == "run" else audit
    runner(options.primary.resolve(), options.validation.resolve(), options.output.resolve())


if __name__ == "__main__":
    main()
