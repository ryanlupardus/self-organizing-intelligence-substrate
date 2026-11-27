"""Run and replay the offline Experiment 007 synthesis and transfer study."""

import argparse
from collections import Counter
from dataclasses import asdict
import gc
from itertools import product
import json
from pathlib import Path
from random import Random
from statistics import median
import subprocess
import sys
from time import perf_counter_ns, process_time_ns
import zlib

from benchmark import require
import exp006
from substrate.computation import Component, compile_fields, load_program, node, runner, verify_component, verify_program
from substrate.invention_study import (
    ARMS, CONVENTIONAL, DEVELOPMENT, ENVIRONMENTS, HELD_OUT, SEEDS, TRAINING, VALIDATION, VALIDATION_FAMILIES,
    jobs, task,
)
from substrate.machine import canonical_json, digest
from substrate.measurement_host import affinity, child_load, contention, host_cpu, host_info, memory, set_affinity
from substrate.representation import Contract, encode, load
from substrate.representation import verify as verify_layout
from substrate.representation_study import expected, fingerprint, rpc_bytes
from substrate.synthesis import (
    BUDGET, Library, discover, extraction, factored, initial_library, inline_program, novelty, observations, truth_body,
)


ROOT = Path(__file__).resolve().parent
SOURCES = ("exp007.py", "substrate/computation.py", "substrate/synthesis.py",
           "substrate/invention_study.py", "tests/test_computation.py", "EXP007_RESEARCH_DESIGN.md")
PROFILE = {"idle": "idle", "cpu": "heavy", "cache": "idle"}
METRIC_REPEATS = 5


def history():
    exp006_prior = {p.relative_to(ROOT).as_posix(): digest(p.read_bytes())
                    for p in (*ROOT.glob("EXP006_*.md"), ROOT / "exp006.py", *ROOT.glob("substrate/representation*.py"),
                              ROOT / "tests/test_representation.py")}
    exp006_evidence = {p.relative_to(ROOT).as_posix(): digest(p.read_bytes())
                       for p in (ROOT / "exp006-evidence").rglob("*") if p.is_file()}
    prior_sources = digest(canonical_json(exp006_prior))
    prior_evidence = digest(canonical_json(exp006_evidence))
    require(prior_sources == "e5299af54f1304a263cdeb53d47f411e24aaae1a67288f7de47ea41f92213474",
            "Experiment 006 source or report changed")
    require(prior_evidence == "fd3e7bbd07080f4ace4a9ffcd16677d61294e91d0166eff023d4cf72889ecf2f",
            "Experiment 006 evidence changed")
    return {"experiments_001_005": exp006.history(), "exp006_source": prior_sources, "exp006_evidence": prior_evidence}


def baseline():
    base = ROOT / "exp006-evidence" / "held-out-001"
    summary = exp006.read(base / "summary.json")
    dense = summary["representations"]["dense/idle"]
    reference, packed = dense["reference/identity/raw"], dense["packed/identity/deflate"]
    return {"manifest_sha256": digest((base / "manifest.json").read_bytes()),
            "manifest_files": len(exp006.read(base / "manifest.json")),
            "byte_reduction": 1 - packed["wire_bytes"] / reference["wire_bytes"],
            "packed_bytes": packed["wire_bytes"], "reference_bytes": reference["wire_bytes"],
            "warm_change": packed["percent"],
            "both_wins": {name: row["both"]["percent"] for name, row in summary["dispatch"].items()
                          if row["both"]["percent"]["bootstrap_95"][1] < 0},
            "same_pool": {name: arms["joint_same_pool"] for name, arms in summary["placement"].items()},
            "guided_pool": {name: arms["joint"] for name, arms in summary["placement"].items()},
            "cumulative": summary["cumulative"]}


def _sources():
    return {path: digest((ROOT / path).read_bytes()) for path in SOURCES}


def _object(root, blob):
    key = digest(blob)
    if root is not None:
        path = root / "objects" / key
        if not path.exists():
            path.write_bytes(blob)
    return key


def _read_object(root, key):
    payload = (root / "objects" / key).read_bytes()
    require(digest(payload) == key, "Object digest mismatch")
    return payload


def _wire(blob):
    compressed = zlib.compress(blob, level=9)
    encoded = b"\x01" + compressed if len(compressed) < len(blob) else b"\x00" + blob
    return bytes.fromhex(digest(blob)) + len(encoded).to_bytes(4, "big") + encoded


def _add_record(root, contract, blob, kind, library=None):
    key = _object(root, blob)
    before = perf_counter_ns()
    if kind == "layout":
        artifact = load(blob, None)
        proof = verify_layout(contract, artifact)
        proof.pop("verification_ns", None)
        links = {}
    else:
        proof = verify_program(contract, blob, library.fetch)
        links = {dep: _object(root, library.fetch(dep)[1]) for dep in proof["dependencies"]}
    verify_ns = perf_counter_ns() - before
    members = [blob]
    for dep in links:
        members.extend(library.fetch(dep))
    wire_ns = perf_counter_ns()
    encoded = b"".join(_wire(data) for data in members)
    wire_digest = _object(root, encoded)
    return key, {"kind": kind, "contract": contract.key, "links": links, "proof": proof,
                 "root_bytes": len(blob), "closure_bytes": sum(map(len, members)), "wire_bytes": len(encoded),
                 "wire_sha256": wire_digest, "known_dependencies_wire_bytes": len(_wire(blob)),
                 "verification_ns": verify_ns, "seal_ns": perf_counter_ns() - wire_ns}


def _measure_component(component):
    payload = component.serialize()
    started = perf_counter_ns()
    execute = compile_fields((Component.load(payload).expression,))
    activate = perf_counter_ns() - started
    values = tuple(product(range(16), repeat=component.arity))
    samples = []
    for _ in range(3):
        clock = process_time_ns()
        observed = bytes(execute(*point)[0] for point in values)
        samples.append(process_time_ns() - clock)
    return {"activate_ns": activate, "cpu_ns_per_call": median(samples) / len(values),
            "runtime_truth_sha256": digest(observed), "executable_bytes": len(payload), "contract_bytes": len(values),
            "process": memory()}


def next_search(root, contract, state, arm, profile, budget):
    """Same input table and per-field cap. Persistence differs by arm."""
    elapsed_start = perf_counter_ns()
    retain = arm in ("components", "joint-components")
    before = perf_counter_ns()
    known = state.solutions.get(contract.key) if arm == "solutions" else None
    lookup_ns = perf_counter_ns() - before
    require(known is None, "Identical task leaked into an episode")
    program, search = discover(contract, state, profile, budget, retain)
    key, record = _add_record(root, contract, program.serialize(), "ir", state)
    variants = {key: record}
    inline = inline_program(program, state)
    if inline != program:
        in_key, in_record = _add_record(root, contract, inline.serialize(), "ir", state)
        variants[in_key] = in_record
    else:
        in_key = key
    before = perf_counter_ns()
    rejected, additions = [], {}
    boundaries = 0
    if retain:
        points, _ = observations(contract)
        proposals, boundaries = extraction(points, program, state)
        for item in proposals:
            truth = truth_body(item.expression, item.arity)
            component_id = _object(root, item.serialize())
            spec_id = _object(root, truth)
            proof = verify_component(item.serialize(), truth)
            assessment = novelty(item, truth, initial_library())
            provenance = {"origin_contract": contract.key, "origin_program": key, "method": "exact projection and subtree extraction",
                          "availability": "after independently verified root", "full_parameter_domain": True}
            component_key = state.admit(item, truth, provenance)
            if component_key is None:
                rejected.append({"key": component_id, "truth": spec_id, "novelty": assessment, "proof": proof})
                continue
            additions[component_key] = {"key": component_id, "truth": spec_id, "proof": proof,
                                        "provenance": provenance, "novelty": assessment, "parameters": item.arity,
                                        "dependencies": [], "resources": _measure_component(item),
                                        "limitations": "U4 pure function, ordered parameters, full 16 x 16 interface"}
    if arm == "solutions":
        state.solutions[contract.key] = program
    if retain or arm == "ordering":
        for index, expr in enumerate(program.fields):
            state.ordering[index] = expr[0]
    retention_ns = perf_counter_ns() - before
    return {"root": key, "inline": in_key, "expanded_structure_sha256": digest(canonical_json(inline.fields)),
            "search": search, "lookup_ns": lookup_ns,
            "verification_ns": sum(row["verification_ns"] for row in variants.values()),
            "verification_points": sum(sum(row["proof"][kind] for kind in ("logical_edges", "product_edges",
                                                                         "dependency_points"))
                                       for row in variants.values()),
            "retention_ns": retention_ns, "elapsed_ns": perf_counter_ns() - elapsed_start,
            "additions": additions, "rejected_components": rejected, "unsupported_boundaries": boundaries,
            "looked_up_complete_solution": arm == "solutions", "complete_solution_hits": 0,
            "library_count": len(state.entries), "complete_solution_count": len(state.solutions),
            "ordering": dict(state.ordering)}, variants


def episode(root, seed, family, states, budget=BUDGET):
    contract = task(family, seed)
    _object(root, contract.serialize())
    begin = perf_counter_ns()
    conventional = {}
    for label, descriptor in CONVENTIONAL.items():
        blob = encode(contract, descriptor)
        conventional[label] = len(_wire(blob)), blob
    conventional_ns = perf_counter_ns() - begin
    wire_label = min(conventional, key=lambda label: (conventional[label][0], label))
    records = {}
    controls = {}
    for label in dict.fromkeys(("indexed", wire_label)):
        key, row = _add_record(root, contract, conventional[label][1], "layout")
        records[key] = row
        controls["indexed" if label == "indexed" else "wire"] = key
    controls.setdefault("wire", controls["indexed"])
    key, row = _add_record(root, contract, factored(contract).serialize(), "ir", Library())
    records[key], controls["factored"] = row, key
    modes = [(arm, "generic") for arm in ARMS if not arm.startswith("joint")]
    modes.extend((arm, profile) for profile in sorted({system.profile for system in ENVIRONMENTS})
                 for arm in ARMS if arm.startswith("joint"))
    Random(f"007-arms:{seed}:{family}").shuffle(modes)
    attempts = {}
    for arm, profile in modes:
        label = f"{arm}/{profile}" if arm.startswith("joint") else arm
        state = states.setdefault(label, Library())
        attempt, generated = next_search(root, contract, state, arm, profile, budget)
        attempts[label] = attempt
        for ident, record in generated.items():
            records.setdefault(ident, record)
    return {"family": family, "contract": contract.key, "arms": attempts, "controls": controls, "artifacts": records,
            "conventional_sizes": {key: item[0] for key, item in conventional.items()}, "conventional_ns": conventional_ns,
            "search_order": [f"{arm}/{profile}" if arm.startswith("joint") else arm for arm, profile in modes]}


def _activation(root, record, key, contract):
    packet = _read_object(root, record["wire_sha256"])
    index = 0
    members = {}
    while index < len(packet):
        ident = packet[index:index + 32].hex()
        length = int.from_bytes(packet[index + 32:index + 36], "big")
        codec = packet[index + 36]
        payload = packet[index + 37:index + 36 + length]
        require(codec in (0, 1) and 1 <= length <= 65537, "Invalid transport frame")
        if codec == 1:
            stream = zlib.decompressobj()
            payload = stream.decompress(payload, 65537)
            require(len(payload) <= 65536 and stream.eof and not stream.unused_data, "Invalid transport expansion")
        require(digest(payload) == ident, "Transport decoded unexpected bytes")
        members[ident] = payload
        index += 36 + length
    require(index == len(packet), "Incomplete transport frame")
    if record["kind"] == "layout":
        return load(members[key], None).request
    links = record["links"]
    _, step, _ = load_program(members[key], lambda dep: (members[dep], members[links[dep]]))
    return runner(contract, step)


def _measurement(root, record, key, contract, seed, profile, cpu):
    set_affinity([cpu])
    gc.collect()
    initial = memory()
    ballast = None
    if profile == "cache":
        ballast = bytearray(24 * 2**20)
        for offset in range(0, len(ballast), 4096):
            ballast[offset] = 1
    prepared = memory()
    cost = []
    for _ in range(3):
        start = perf_counter_ns()
        request = _activation(root, record, key, contract)
        cost.append(perf_counter_ns() - start)
        del request
    request = _activation(root, record, key, contract)
    gc.collect()
    activated = memory()
    data = {}
    for name in ("calibration", "held-out"):
        workload = jobs(contract, seed, name == "calibration")
        results = expected(contract, workload)
        require([request(*work) for work in workload[:6]] == results[:6], "Warmup mismatch")
        data[name] = exp006.timed_requests(request, workload, results, METRIC_REPEATS, ballast)
    return {"initial": initial, "prepared": prepared, "activated": activated, "warm": memory(),
            "cold_samples_ns": cost, "cold_ns": median(cost), "traces": data}


def _worker(*args):
    result = subprocess.run([sys.executable, "-B", str(ROOT / "exp007.py"), *map(str, args)],
                            capture_output=True, text=True, timeout=65)
    if result.returncode:
        raise RuntimeError(f"Measurement worker failed: {result.stderr}")
    return json.loads(result.stdout)


def measure(root, trial, seed, cpu, profiles):
    choices = list(product(trial["artifacts"], profiles))
    Random(f"007-measure:{seed}:{trial['family']}").shuffle(choices)
    rows = trial.setdefault("measurements", {})
    for key, profile in choices:
        row = _worker("_measure", root, key, seed, cpu, profile, json.dumps(trial["artifacts"][key]))
        rows.setdefault(key, {})[profile] = row
    trial.setdefault("measurement_order", []).extend(choices)
    return trial


def _observed_memory(sample):
    return max(sample[stage].get(metric, 0) for stage in ("activated", "warm") for metric in ("private_commit", "peak_rss"))


def _placement_cost(scenario, trial, ident, node, split, payload_bytes):
    row = trial["artifacts"][ident]
    resource = "idle" if node == "origin" else scenario.edge
    observation = trial["measurements"][ident][resource]
    if node == "edge" and (row["wire_bytes"] > scenario.storage_bytes or
                           _observed_memory(observation) > scenario.memory_bytes):
        return None
    starts = scenario.starts if node == "edge" else 1
    wire = starts * row["wire_bytes"] if node == "edge" else scenario.requests * payload_bytes
    hops = starts if node == "edge" else 2 * scenario.requests
    cold = starts * (observation["cold_ns"] + row["verification_ns"])
    transfer = wire / scenario.bandwidth_Bps * 1e9 + hops * scenario.latency_ns
    compute = scenario.requests * observation["traces"][split]["wall_ns"]
    return {"node": node, "key": ident, "wire_bytes": wire, "activation_ns": cold, "transfer_ns": transfer,
            "compute_ns": compute, "total_ns": cold + transfer + compute}


def candidate_pool(trial, arm):
    fixed = tuple(trial["controls"][label] for label in ("indexed", "wire", "factored"))
    if arm is None:
        return tuple(dict.fromkeys(fixed))
    row = trial["arms"][arm]
    return tuple(dict.fromkeys((*fixed, row["root"], row["inline"])))


def placement(trial, contract, seed):
    payload = {}
    for split in ("calibration", "held-out"):
        workload = jobs(contract, seed, split == "calibration")
        payload[split] = rpc_bytes(workload, expected(contract, workload))
    result = {}
    for scenario in ENVIRONMENTS:
        rows = {}
        for label, arm, co_select in (
            ("fixed", None, True),
            ("sequential-reset", "reset", False), ("same-pool-reset", "reset", True),
            ("sequential-components", "components", False), ("same-pool-components", "components", True),
            ("guided-reset", f"joint-reset/{scenario.profile}", True),
            ("guided-components", f"joint-components/{scenario.profile}", True),
        ):
            pool = candidate_pool(trial, arm)
            if co_select:
                eligible = pool
            else:
                fastest = min(pool, key=lambda key: (trial["measurements"][key]["idle"]["traces"]["calibration"]["wall_ns"],
                                                     key))
                eligible = (fastest,)
            feasibility = [_placement_cost(scenario, trial, key, node, "calibration", payload["calibration"])
                           for key, node in product(eligible, ("edge", "origin"))]
            selected = min((plan for plan in feasibility if plan), key=lambda plan: (plan["total_ns"], plan["key"]))
            held = _placement_cost(scenario, trial, selected["key"], selected["node"], "held-out", payload["held-out"])
            search = trial["arms"][arm]["elapsed_ns"] if arm else 0
            rows[label] = {"pool": pool, "selected": selected, "held-out": held, "feasible": feasibility,
                           "proposal_slots": 1 if arm else 0, "search_ns": search,
                           "including_search_ns": held["total_ns"] + search}
        result[scenario.name] = rows
    return result


def schedules(seeds, split):
    if split == "development":
        return [(seed, (*TRAINING, *VALIDATION_FAMILIES)) for seed in seeds]
    if split == "validation":
        return [(seed, (*TRAINING, *VALIDATION_FAMILIES)) for seed in seeds]
    result = []
    for seed in seeds:
        held = list(HELD_OUT)
        Random(f"007-episodes:{seed}").shuffle(held)
        result.append((seed, (*TRAINING, *held)))
    return result


def _same(x, y, label):
    require(canonical_json(x) == canonical_json(y), f"Replay differs in {label}")



def _search_count(row, name):
    return sum(field[name] for field in row["search"]["fields"])


def _strong_control(trial):
    options = (trial["controls"]["wire"], trial["controls"]["factored"])
    return min(options, key=lambda key: trial["artifacts"][key]["wire_bytes"])


def _compact_winner(trial, arm):
    row = trial["arms"][arm]
    return min((row["root"], row["inline"]), key=lambda key: trial["artifacts"][key]["wire_bytes"])


def _measurement_value(trial, key, profile, metric):
    row = trial["measurements"][key][profile]
    if metric == "memory":
        return row["activated"].get("private_commit", row["activated"]["rss"])
    if metric == "rss":
        return row["activated"]["rss"]
    if metric == "cold":
        return row["cold_ns"]
    return row["traces"]["held-out"][metric]


def summarize(blocks, dispatch):
    held = [[trial for trial in block["trials"] if trial["family"] in HELD_OUT] for block in blocks]
    learning = {}
    for label in ("solutions", "ordering", "components", "joint-reset/compact", "joint-components/compact",
                  "joint-reset/compute", "joint-components/compute"):
        base = f"joint-reset/{label.split('/')[1]}" if label.startswith("joint-components") else "reset"
        metrics = {}
        for name, value in (
            ("queries", lambda row: _search_count(row, "queries")),
            ("distinct_evaluations", lambda row: _search_count(row, "unique")),
            ("total_ns", lambda row: row["elapsed_ns"]),
            ("search_ns", lambda row: row["search"]["elapsed_ns"]),
            ("verification_ns", lambda row: row["verification_ns"]),
            ("verification_points", lambda row: row["verification_points"]),
            ("retention_ns", lambda row: row["retention_ns"]),
        ):
            metrics[name] = exp006.paired([sum(value(trial["arms"][label]) for trial in group) for group in held],
                                         [sum(value(trial["arms"][base]) for trial in group) for group in held])
        # Include acquisition on the training episode and charge actual cold activation and 512 verified requests.
        def amortized(trials, arm):
            return sum(trial["arms"][arm]["elapsed_ns"] + _measurement_value(
                trial, _compact_winner(trial, arm), "idle", "cold") + 512 * _measurement_value(
                trial, _compact_winner(trial, arm), "idle", "cpu_ns") for trial in trials) / (512 * len(trials))

        metrics["amortized_512_ns_per_request"] = exp006.paired(
            [amortized(block["trials"], label) for block in blocks], [amortized(block["trials"], base) for block in blocks])
        metrics["episodes_using_dependency"] = sum(bool(trial["arms"][label]["search"]["dependencies"])
                                                    for group in held for trial in group)
        metrics["table_fallbacks"] = sum(field["termination"] != "exact-field-match"
                                         for group in held for trial in group for field in trial["arms"][label]["search"]["fields"])
        metrics["complete_solution_hits"] = sum(trial["arms"][label]["complete_solution_hits"]
                                                for group in held for trial in group)
        learning[label] = metrics
    transfer = {}
    for family in sorted({trial["family"] for group in held for trial in group}):
        trials = [[trial for trial in group if trial["family"] == family][0] for group in held]
        controls = [_strong_control(trial) for trial in trials]
        winners = [_compact_winner(trial, "components") for trial in trials]
        metrics = {"wire": exp006.paired([t["artifacts"][k]["wire_bytes"] for t, k in zip(trials, winners)],
                                        [t["artifacts"][k]["wire_bytes"] for t, k in zip(trials, controls)])}
        metrics["reset_wire"] = exp006.paired([t["artifacts"][k]["wire_bytes"] for t, k in zip(trials, winners)],
                                              [t["artifacts"][_compact_winner(t, "reset")]["wire_bytes"] for t in trials])
        metrics["linked_cold_wire"] = exp006.paired(
            [t["artifacts"][t["arms"]["components"]["root"]]["wire_bytes"] for t in trials],
            [t["artifacts"][k]["wire_bytes"] for t, k in zip(trials, winners)])
        metrics["linked_cached_wire"] = exp006.paired(
            [t["artifacts"][t["arms"]["components"]["root"]]["known_dependencies_wire_bytes"] for t in trials],
            [t["artifacts"][k]["wire_bytes"] for t, k in zip(trials, winners)])
        for profile in trials[0]["measurements"][winners[0]]:
            metrics[profile] = {
                name: exp006.paired([_measurement_value(t, key, profile, name) for t, key in zip(trials, winners)],
                                    [_measurement_value(t, key, profile, name) for t, key in zip(trials, controls)])
                for name in ("cpu_ns", "wall_ns", "memory", "rss", "cold")}
        metrics["indexed_cpu"] = exp006.paired(
            [_measurement_value(t, key, "idle", "cpu_ns") for t, key in zip(trials, winners)],
            [_measurement_value(t, t["controls"]["indexed"], "idle", "cpu_ns") for t in trials])
        metrics["uses_cross_family_dependency"] = sum(t["cross_family"]["components"] > 0 for t in trials)
        break_even = []
        for trial, selected, control in zip(trials, winners, controls):
            row = trial["artifacts"][selected]
            standard = trial["artifacts"][control]
            cpu_gain = (_measurement_value(trial, control, "idle", "cpu_ns")
                        - _measurement_value(trial, selected, "idle", "cpu_ns"))
            startup = (trial["arms"]["components"]["elapsed_ns"] + _measurement_value(trial, selected, "idle", "cold")
                       - _measurement_value(trial, control, "idle", "cold"))
            # Cumulative discovery plus cold-start wall cost, compared to CPU savings.
            cpu_cross = max(0, startup) / cpu_gain if cpu_gain > 0 else None
            wire_gain = (standard["wire_bytes"] - row["wire_bytes"]) / ENVIRONMENTS[0].bandwidth_Bps * 1e9
            transfer_cross = trial["arms"]["components"]["elapsed_ns"] / wire_gain if wire_gain > 0 else None
            break_even.append({"execution_requests_if_cpu_faster": cpu_cross,
                               "fresh_transfers_if_wire_smaller": transfer_cross,
                               "cpu_ns_gain_per_request": cpu_gain, "transfer_ns_gain_per_copy": wire_gain})
        metrics["break_even"] = break_even
        transfer[family] = metrics
    placement_summary = {}
    for scenario in ENVIRONMENTS:
        aggregate = {}
        for label, control in (("same-pool-reset", "sequential-reset"),
                               ("same-pool-components", "sequential-components"),
                               ("guided-reset", "same-pool-reset"),
                               ("guided-components", "same-pool-components"),
                               ("guided-components", "guided-reset"),
                               ("guided-components", "fixed")):
            name = f"{label} vs {control}"
            aggregate[name] = {}
            for metric, func in (("operation_ns", lambda row: row["held-out"]["total_ns"]),
                                 ("total_ns", lambda row: row["including_search_ns"]),
                                 ("wire", lambda row: row["held-out"]["wire_bytes"])):
                aggregate[name][metric] = exp006.paired(
                    [sum(func(t["placement"][scenario.name][label]) for t in group) for group in held],
                    [sum(func(t["placement"][scenario.name][control]) for t in group) for group in held])
            aggregate[name]["different_selected_keys"] = sum(
                t["placement"][scenario.name][label]["selected"]["key"]
                != t["placement"][scenario.name][control]["selected"]["key"] for group in held for t in group)
            aggregate[name]["edges"] = sum(t["placement"][scenario.name][label]["selected"]["node"] == "edge"
                                           for group in held for t in group)
        placement_summary[scenario.name] = aggregate
    dispatch_summary = {}
    for profile in ("idle", "cpu"):
        for dwell in exp006.DWELLS:
            rows = [block["dispatch"][profile]["blocks"][str(dwell)]["arms"] for block in dispatch]
            dispatch_summary[f"{profile}/{dwell}"] = {
                mode: exp006.paired([row[mode]["wall_ns"] for row in rows], [row["adaptive"]["wall_ns"] for row in rows])
                for mode in ("fixed", "both", "static", "cost-aware")}
    return {"learning": learning, "transfer": transfer, "placement": placement_summary, "dispatch": dispatch_summary,
            "tasks": sum(map(len, held)),
            "timed_requests": sum(
                stats["requests_per_sample"] * len(stats["samples"]) for block in blocks for t in block["trials"]
                for sample in t["measurements"].values() for profile in sample.values() for stats in profile["traces"].values()),
            "dispatch_requests": sum(row["requests"] * len(row["samples"]) for block in dispatch
                                     for profile in block["dispatch"].values() for case in profile["blocks"].values()
                                     for row in case["arms"].values())}


def _cross_family(trial, origins):
    return {arm: sum(origins[arm].get(key) not in (None, trial["family"]) for key in attempt["search"]["dependencies"])
            for arm, attempt in trial["arms"].items()}


def _update_origins(trial, origins):
    for arm, attempt in trial["arms"].items():
        origins.setdefault(arm, {}).update({key: trial["family"] for key in attempt["additions"]})


def _reuse_ledger(blocks):
    ledger = {}
    for block in blocks:
        for trial in block["trials"]:
            for arm in sorted(trial["arms"]):
                attempt = trial["arms"][arm]
                for ident, entry in attempt["additions"].items():
                    row = ledger.setdefault(ident, {"admissions": [], "uses": []})
                    row["admissions"].append({"seed": block["seed"], "family": trial["family"], "arm": arm, **entry})
                for key in attempt["search"]["dependencies"]:
                    row = ledger[key]
                    row["uses"].append({"seed": block["seed"], "family": trial["family"], "arm": arm,
                                        "contract": trial["contract"], "root": attempt["root"]})
    for row in ledger.values():
        row["reuse_count"] = len(row["uses"])
    return ledger


def _dispatch(root, seeds, cpu):
    results = []
    for index, seed in enumerate(seeds):
        measurements, cases = {}, {}
        profiles = ("idle", "cpu") if index % 2 == 0 else ("cpu", "idle")
        for profile in profiles:
            observations = measurements.setdefault(profile, [])
            with contention(ROOT / "exp007.py", cpu, PROFILE[profile], observations):
                cases[profile] = exp006.dispatch_block(seed, index, profile)
        result = {"seed": seed, "dispatch": cases, "load": measurements}
        exp006.write(root / f"dispatch-{seed}.json.gz", result)
        results.append(result)
    return results


def _pressure(root, block):
    stress = {}
    for family in ("relay", "noise"):
        contract = task(family, block["seed"])
        for cap in (400, BUDGET, 12_800):
            arm, records = next_search(root, contract, Library(), "reset", "generic", cap)
            stress[f"{family}/count-{cap}"] = {"attempt": arm, "artifacts": records, "contract": contract.key}
    trainer = task("clock", block["seed"])
    trained = Library()
    next_search(root, trainer, trained, "components", "generic", BUDGET)
    target = task("relay", block["seed"])
    # Insert correct but mostly irrelevant functions before the learned component.
    for size in (0, 8, 20):
        clutter = Library()
        for value in range(1, size + 1):
            p, q = ("arg", 0), ("arg", 1)
            expr = node("xor" if value < 16 else "add", node("and", p, q), ("lit", value % 16))
            component = Component(2, expr)
            truth = truth_body(expr, 2)
            clutter.admit(component, truth, {"method": "synthetic inventory pressure"})
            _object(root, component.serialize())
            _object(root, truth)
        clutter.entries.update(trained.entries)
        arm, records = next_search(root, target, clutter, "components", "generic", BUDGET)
        stress[f"relay/irrelevant-{size}"] = {"attempt": arm, "artifacts": records, "contract": target.key,
                                             "initial_entries": len(clutter.entries) - len(arm["additions"])}
    return stress


def _measure_block(root, block, cpu, with_cache):
    profiles = ["idle", "cpu"] + (["cache"] if with_cache else [])
    Random(f"007-profiles:{block['seed']}").shuffle(profiles)
    cover = {}
    for profile in profiles:
        samples = cover.setdefault(profile, [])
        with contention(ROOT / "exp007.py", cpu, PROFILE[profile], samples):
            for trial in block["trials"]:
                measure(root, trial, block["seed"], cpu, (profile,))
    for trial in block["trials"]:
        trial["placement"] = placement(trial, task(trial["family"], block["seed"]), block["seed"])
    block["load"] = cover
    block["profile_order"] = profiles


def _split_guard(blocks, split):
    signatures = {}
    for block in blocks:
        for trial in block["trials"]:
            family = trial["family"]
            contract = task(family, block["seed"])
            semantic = digest(contract.machine.minimize().serialize())
            if semantic in signatures:
                require(signatures[semantic] == family, "Canonical behavior leaked across task families")
            signatures[semantic] = family
            require(family in (*TRAINING, *(HELD_OUT if split == "held-out" else VALIDATION_FAMILIES)),
                    "Task leaked across split")
    return signatures


def run(root, split, dispatch_enabled):
    root.mkdir(parents=True, exist_ok=False)
    (root / "objects").mkdir()
    source = _sources()
    before = history()
    cpu = affinity()[-1]
    set_affinity([cpu])
    seeds = SEEDS if split == "held-out" else (VALIDATION,) if split == "validation" else (DEVELOPMENT,)
    environment = {"split": split, "seeds": seeds, "sources": source, "history": before,
                   "host": host_info(), "cpu": cpu, "llm": {"calls": 0, "tokens": 0},
                   "environments": [asdict(item) for item in ENVIRONMENTS], "budget_per_field": BUDGET,
                   "dispatch": dispatch_enabled, "clock_start": host_cpu()}
    exp006.write(root / "environment.json", environment)
    exp006.write(root / "exp006-baseline.json", baseline())
    dispatch = _dispatch(root, seeds, cpu) if dispatch_enabled else []
    blocks = []
    for seed, families in schedules(seeds, split):
        print(f"Synthesis and measurements for seed {seed}", flush=True)
        states, origins, trials = {}, {}, []
        for family in families:
            trial = episode(root, seed, family, states)
            _update_origins(trial, origins)
            trial["cross_family"] = _cross_family(trial, origins)
            trials.append(trial)
        block = {"seed": seed, "trials": trials}
        _measure_block(root, block, cpu, split == "held-out")
        exp006.write(root / f"episodes-{seed}.json.gz", block)
        if split == "held-out" and seed in (seeds[0], seeds[-1]):
            exp006.write(root / f"limits-{seed}.json.gz", _pressure(root, block))
        blocks.append(block)
    exp006.write(root / "split-guard.json", _split_guard(blocks, split))
    if split == "held-out":
        exp006.write(root / "summary.json", summarize(blocks, dispatch))
    exp006.write(root / "library.json", _reuse_ledger(blocks))
    require(history() == before and _sources() == source, "Historical evidence or present sources changed during run")
    manifest = exp006.directory_manifest(root)
    require(sum(path.stat().st_size for path in root.rglob("*") if path.is_file()) <= 64 * 2**20,
            "Evidence exceeded disk budget")
    exp006.write(root / "manifest.json", manifest)
    print(f"Sealed {len(manifest)} evidence files", flush=True)


def _deterministic(data):
    if isinstance(data, dict):
        return {k: _deterministic(v) for k, v in data.items()
                if not (isinstance(k, str) and (k.endswith("_ns") or k in ("cpu_ns_per_call", "process")))}
    if isinstance(data, (tuple, list)):
        return [_deterministic(value) for value in data]
    return data


def _artifact_replay(root, trial, contract, idents, seed):
    for key, record in idents.items():
        blob = _read_object(root, key)
        links = record["links"]
        fetch = lambda dep: (_read_object(root, dep), _read_object(root, links[dep]))
        if record["kind"] == "ir":
            proof = verify_program(contract, blob, fetch)
        else:
            proof = verify_layout(contract, load(blob, None))
        _same(proof, record["proof"], "formal verification")
        require(record["root_bytes"] == len(blob), "Recorded root size differs")
        members = [blob]
        for dep in links:
            members.extend(fetch(dep))
        packet = b"".join(_wire(item) for item in members)
        _same(record["wire_bytes"], len(packet), "serialized transfer byte count")
        _same(packet.hex(), _read_object(root, record["wire_sha256"]).hex(), "serialized transport")
        request = _activation(root, record, key, contract)
        for calibration, name in ((True, "calibration"), (False, "held-out")):
            workload = jobs(contract, seed, calibration)
            reference = expected(contract, workload)
            require([request(*work) for work in workload] == reference, "Independent replay request differs")
            if "measurements" not in trial:
                continue
            for sample in trial["measurements"][key].values():
                exp006._measurement_audit(sample["traces"][name], reference)
                _same(sample["cold_ns"], median(sample["cold_samples_ns"]), "cold activation timing")


def audit(root):
    manifest = exp006.read(root / "manifest.json")
    _same(manifest, exp006.directory_manifest(root), "file manifest")
    environment = exp006.read(root / "environment.json")
    _same(environment["sources"], _sources(), "source fingerprint")
    _same(environment["history"], history(), "historical archive")
    _same(exp006.read(root / "exp006-baseline.json"), baseline(), "Experiment 006 baseline")
    blocks, dispatch = [], []
    for seed, families in schedules(environment["seeds"], environment["split"]):
        recorded = exp006.read(root / f"episodes-{seed}.json.gz")
        states, origins = {}, {}
        _same([trial["family"] for trial in recorded["trials"]], families, "held-out episode order")
        for family, trial in zip(families, recorded["trials"], strict=True):
            expected_trial = episode(None, seed, family, states)
            _update_origins(expected_trial, origins)
            expected_trial["cross_family"] = _cross_family(expected_trial, origins)
            _same(_deterministic(expected_trial),
                  _deterministic({name: trial[name] for name in expected_trial}), "synthesis and library history")
            contract = Contract.deserialize(_read_object(root, trial["contract"]))
            _same(contract.key, task(family, seed).key, "generated contract")
            _artifact_replay(root, trial, contract, trial["artifacts"], seed)
            _same(placement(trial, contract, seed), trial["placement"], "candidate pools and modeled costs")
        if environment["dispatch"]:
            data = exp006.read(root / f"dispatch-{seed}.json.gz")
            exp006._dispatch_audit(data)
            dispatch.append(data)
        limit_path = root / f"limits-{seed}.json.gz"
        if limit_path.exists():
            limits = exp006.read(limit_path)
            _same(_deterministic(limits), _deterministic(_pressure(None, recorded)), "stress search")
            for row in limits.values():
                contract = Contract.deserialize(_read_object(root, row["contract"]))
                _artifact_replay(root, {}, contract, row["artifacts"], seed)
        blocks.append(recorded)
        print(f"Audited seed {seed}", flush=True)
    _same(exp006.read(root / "library.json"), _reuse_ledger(blocks), "library ledger")
    _same(exp006.read(root / "split-guard.json"), _split_guard(blocks, environment["split"]), "split guard")
    if environment["split"] == "held-out":
        _same(exp006.read(root / "summary.json"), summarize(blocks, dispatch), "paired summary")
    print(f"Verified {len(manifest)} evidence files", flush=True)


def main():
    if sys.argv[1:2] == ["load"]:
        child_load(int(sys.argv[2]), float(sys.argv[3]))
        return
    if sys.argv[1:2] == ["_measure"]:
        _, _, root, key, seed, cpu, profile, metadata = sys.argv
        root = Path(root)
        row = json.loads(metadata)
        contract = Contract.deserialize(_read_object(root, row["contract"]))
        print(json.dumps(_measurement(root, row, key, contract, int(seed), profile, int(cpu))))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run", "verify", "baseline"))
    parser.add_argument("directory", nargs="?", type=Path)
    parser.add_argument("--split", choices=("development", "validation", "held-out"), default="held-out")
    args = parser.parse_args()
    if args.command == "baseline":
        exp006.audit(ROOT / "exp006-evidence" / "held-out-001")
        print(json.dumps(baseline(), indent=2))
    else:
        require(args.directory is not None, "A run directory is required")
        if args.command == "run":
            run(args.directory.resolve(), args.split, args.split == "held-out")
        else:
            audit(args.directory.resolve())


if __name__ == "__main__":
    main()
