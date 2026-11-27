"""Offline representation discovery, matched measurement and independent replay."""

import argparse
from collections import Counter
from dataclasses import asdict
import gc
import gzip
from itertools import product
import json
from pathlib import Path
import random
from statistics import median
import subprocess
import sys
from time import perf_counter_ns, process_time_ns
from unittest.mock import patch
import zlib

from benchmark import intervals, require
import exp005
from substrate.local_runtime import LocalRuntime, binary, indexed, initialize
from substrate.machine import canonical_json, digest
from substrate.measurement_host import affinity, child_load, contention, host_info, memory, set_affinity
from substrate.representation import Contract, Descriptor, Executable, load_closure, verify
from substrate.representation_study import (
    BUDGET, COMPOSITE, FAMILIES, PACKED_Z, REFERENCE, ROWS_Z, SCENARIOS, SPARSE_Z,
    benchmark_seed, candidate, expected, fingerprint, generic_order, make_task, placement, process_bytes,
    random_controller, rpc_bytes, traces,
)


ROOT = Path(__file__).resolve().parent
SEEDS = (601, 607, 613, 617, 624, 632, 638, 643)
PROFILE = {"idle": "idle", "cpu": "heavy", "cache": "idle"}
DWELLS = (0, 8, 512)
DISPATCH = ("fixed", "adaptive", "both", "static", "cost-aware")
LAYOUT_LABEL = ("indexed", "map", "binary")
CUMULATIVE = ("event", "product", "dense", "product", "event", "product", "dense", "product")
BASELINES = ("exp005-evidence/held-out-001", "exp006-evidence/baseline-001", "exp006-evidence/baseline-002")


def read(path):
    return exp005.read(path)


def write(path, data):
    raw = canonical_json(data)
    if path.suffix == ".gz":
        raw = gzip.compress(raw, mtime=0)
    path.write_bytes(raw)


def directory_manifest(path):
    return {item.relative_to(path).as_posix(): digest(item.read_bytes())
            for item in path.rglob("*") if item.is_file() and item != path / "manifest.json"}


def old_paths():
    return read(ROOT / "exp005-evidence/held-out-001/environment.json")["source_files"]


def old_sources():
    return exp005.manifest(ROOT / name for name in old_paths())


def history():
    paths = list((ROOT / "exp005-evidence").rglob("*"))
    paths.extend(ROOT.glob("EXP00[2-5]_*.md"))
    paths.append(ROOT / "VALIDATION_REPORT.md")
    sources = old_sources()
    require(digest(canonical_json({name: value for name, value in sources.items()
                                   if name not in {"exp005.py", "substrate/local_runtime.py",
                                                   "substrate/measurement_host.py", "tests/test_local_runtime.py"}}))
            == exp005.PAST_SOURCE, "Original source changed")
    retained = {name: value for name, value in sources.items() if name != "exp005.py"}
    require(retained == {name: value for name, value in old_paths().items() if name != "exp005.py"},
            "Experiment 005 substrate source changed")
    require(sources["exp005.py"] == "16f78284c2d67cee8da431a3b1719f3f0a6a514b669f075fd790875be2f353db",
            "Experiment 005 replay source changed")
    archives = exp005.manifest(item for item in paths if item.is_file())
    require(digest(canonical_json(archives)) == "872c2143db85ecd4d80af1e92ceb524b33ed1e4b349a9f3d6caf2005cd91c48e",
            "Prior reports or Experiment 005 evidence changed")
    return {"exp001_to_exp004": exp005.history(), "sources": sources,
            "prior_reports_and_exp005_evidence": archives}


def baseline_facts(path):
    summary = read(path / "summary.json")
    idle_blocks = [read(path / f"{seed}-idle.json.gz") for seed in exp005.SEEDS]
    kernels = {name: median(block["calibration"]["kernels"][name]["median"] for block in idle_blocks)
               for name in ("ordinary", "fast", "binary")}
    switches = {}
    for profile in exp005.PROFILES:
        cell = summary["cells"][f"idle/{profile}/{'8' if profile == 'revalidate' else '512'}"]["adaptive"]
        switches[profile] = cell["switch_latency_ns"]
    result = {"requests": summary["requests"], "runs": summary["runs"], "cells": len(summary["cells"]),
              "kernels_ns": kernels, "kernel_gain_pct": 100 * (1 - kernels["fast"] / kernels["ordinary"]),
              "dwell512_adaptive_delta_ns": summary["cells"]["idle/reuse/512"]["adaptive"]["paired_elapsed_delta_ns"],
              "switch_ns": switches, "micro": read(path / "micro.json"), "crossover": {}}
    for mode in exp005.MODES[1:]:
        effects = [cell[mode]["paired_elapsed_delta_ns"]["bootstrap_95"] for cell in summary["cells"].values()]
        result["crossover"][mode] = {"wins": sum(high < 0 for _, high in effects),
                                     "slower": sum(low > 0 for low, _ in effects),
                                     "inconclusive": sum(low <= 0 <= high for low, high in effects)}
    return result


def baseline(command, path):
    with patch.object(exp005, "source", old_sources):
        if command == "baseline-run":
            exp005.measured_run(path, exp005.SEEDS, exp005.LEVELS)
        else:
            archived = ROOT / "exp005-evidence/held-out-001"
            cpu = ROOT / "exp005-evidence/cpu-001"
            require(digest(canonical_json(exp005.manifest(p for p in archived.rglob("*") if p.is_file())))
                    == "7703a04b9a4b00dc182dde71fd2c2840d247ad359b22ef1562407fc60e4d0f2d",
                    "Experiment 005 archive digest changed")
            require(digest(canonical_json(exp005.manifest(p for p in cpu.rglob("*") if p.is_file())))
                    == "29e664a36c7a8e730f2fda338a2fe69b038ff6d1d2020f5734506bdd187728c7",
                    "Experiment 005 CPU evidence digest changed")
            for folder in (archived, path):
                exp005.verify(folder)
                print(json.dumps(baseline_facts(folder)), flush=True)


def _store(root, task, blobs):
    for contract in (task.contract, *task.parts):
        path = root / "contracts" / f"{contract.key}.json"
        if not path.exists():
            path.write_bytes(contract.serialize())
    for key, blob in blobs.items():
        path = root / "objects" / key
        if not path.exists():
            path.write_bytes(blob)


def _read_contract(root, key):
    raw = (root / "contracts" / f"{key}.json").read_bytes()
    require(digest(raw) == key, "Contract address mismatch")
    return Contract.deserialize(raw)


def _worker(command, *args):
    # Prevent a console window for the subprocess on Windows. The child's affinity is set explicitly.
    launch = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    return json.loads(subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), command, *map(str, args)],
                                     capture_output=True, text=True, check=True, timeout=30, **launch).stdout)


def _assert_requests(observed, correct, jobs, stage):
    if observed != correct:
        for job, actual, wanted in zip(jobs, observed, correct, strict=True):
            if actual != wanted:
                raise ValueError({"stage": stage, "request": job, "expected": wanted, "observed": actual})


def timed_requests(request, jobs, correct, repeat, ballast=None):
    rows = []
    for _ in range(repeat):
        if ballast is not None:
            zlib.crc32(ballast)
        cpu = process_time_ns()
        wall = perf_counter_ns()
        observed = [request(trace, state) for trace, state in jobs]
        elapsed, cpu = perf_counter_ns() - wall, process_time_ns() - cpu
        _assert_requests(observed, correct, jobs, "timed requests")
        rows.append({"wall_ns": elapsed, "cpu_ns": cpu})
    return {"samples": rows, "requests_per_sample": len(jobs),
            "wall_ns": median(row["wall_ns"] for row in rows) / len(jobs),
            "cpu_ns": median(row["cpu_ns"] for row in rows) / len(jobs),
            "timed_wall_ns": sum(row["wall_ns"] for row in rows), "result": fingerprint(correct)}


def _measure_worker(root, key, contract_key, seed, profile, cpu):
    set_affinity([cpu])
    gc.collect()
    initial = memory()
    ballast = None
    if profile == "cache":
        ballast = bytearray(24 * 2**20)
        for index in range(0, len(ballast), 4096):
            ballast[index] = 1
    pressured = memory()
    costs = []
    for _ in range(3):
        disk = []

        def fetch(item):
            start = perf_counter_ns()
            data = (root / "objects" / item).read_bytes()
            disk.append(perf_counter_ns() - start)
            return data

        start = perf_counter_ns()
        executable, _, _ = load_closure(key, fetch)
        elapsed = perf_counter_ns() - start
        costs.append({"read_ns": sum(disk), "activate_ns": elapsed - sum(disk)})
        # Keep a single activation resident during the memory probe.
        if len(costs) < 3:
            del executable
    gc.collect()
    activated = memory()
    contract = _read_contract(root, contract_key)
    order = ["calibration", "validation"]
    random.Random(f"exp006-sample-order:{seed}:{key}:{profile}").shuffle(order)
    rows = {}
    for split in order:
        jobs = traces(contract, benchmark_seed(seed, split), split)
        correct = expected(contract, jobs)
        _assert_requests([executable.request(*job) for job in jobs], correct, jobs, "representation warmup")
        rows[split] = timed_requests(executable.request, jobs, correct, 7, ballast)
    return {**rows, "order": order, "cold_samples": costs, "cold": {kind: median(item[kind] for item in costs)
                                                                  for kind in ("read_ns", "activate_ns")},
            "memory": {"initial": initial, "pressured": pressured, "activated": activated, "after": memory()},
            "ballast_bytes": len(ballast) if ballast is not None else 0}


class DirectDispatch(LocalRuntime):
    """Same LocalRuntime reset guard and lock with preselected per-key callables."""

    def _run(self, key, trace, state=None):
        machine, run = self.direct[key]
        if type(trace) not in (tuple, list) or len(trace) > 4096:
            raise ValueError("Trace must be a bounded tuple or list")
        if any(type(symbol) is not str or symbol not in machine.inputs for symbol in trace):
            raise ValueError("Input outside contract")
        return run(trace, machine.initial if state is None else state)


def _legacy_kernel(machine, layout):
    return dict(zip(LAYOUT_LABEL, (indexed, initialize, binary), strict=True))[layout](machine)


def _dispatch_install(registry, keys, machines, most, mode, selections):
    if mode in ("fixed", "adaptive"):
        # The fixed worker keeps one warmed kernel. The cached adaptive arm keeps both.
        runtime = LocalRuntime(registry)
        for key in keys:
            runtime.install(key)
        if mode == "adaptive":
            for key in keys[:2]:
                runtime.activate(key, "reuse")
        runtime.activate(most, "reuse")
        return runtime
    runtime = DirectDispatch(registry)
    for key in keys:
        runtime.install(key)
    runtime.direct = {key: (machines[key], _legacy_kernel(machines[key], selections[key]))
                      for key in keys}
    return runtime


def _dispatch_calibration(keys, machines, seed):
    counts = Counter(key for key, _ in exp005.workload(f"006-prior:{seed}", 512, keys))
    choice = {"both": {key: "map" if key in keys[:2] else "indexed" for key in keys},
              "static": {}, "cost-aware": {}}
    observations = {}
    for key in keys:
        machine = machines[key]
        contract = Contract(machine)
        jobs = traces(contract, f"dispatch:{seed}", "calibration")
        coarse = {}
        order = list(LAYOUT_LABEL)
        random.Random(f"exp006-dispatch-calib:{seed}:{key}").shuffle(order)
        for layout in order:
            costs = []
            for _ in range(15):
                start = perf_counter_ns()
                run = _legacy_kernel(machine, layout)
                costs.append(perf_counter_ns() - start)
            executable = Executable(contract.key, REFERENCE, machine.inputs, machine.outputs, len(machine.rows),
                                    machine.initial, run, (), 1)
            proof = verify(contract, executable)
            measurement = timed_requests(executable.run, jobs, expected(contract, jobs), 5)
            coarse[layout] = {"startup_ns": median(costs), "runtime_ns": measurement["wall_ns"], "proof": proof}
        observations[key] = coarse
        choice["static"][key] = min(coarse, key=lambda layout: coarse[layout]["runtime_ns"])
        # A short restart-prone service epoch. Rare keys get fewer expected requests.
        visits = max(1, counts[key] * 48 / sum(counts.values()))
        choice["cost-aware"][key] = min(coarse, key=lambda layout: coarse[layout]["startup_ns"]
                                       + visits * coarse[layout]["runtime_ns"])
    return choice, observations


def _dispatch_trial(registry, keys, machines, jobs, correct, mode, selections, calibration):
    role = calibration["first"]
    start = perf_counter_ns()
    runtime = _dispatch_install(registry, keys, machines, role, mode, selections)
    startup = perf_counter_ns() - start
    for key, trace in jobs[:32]:
        runtime.reset(key, trace)
    samples, schedules = [], []
    for _ in range(4):
        outputs, schedule = [], []
        controller = exp005.Controller("adaptive", keys, "reuse", calibration) if mode == "adaptive" else None
        if controller is not None:
            role = calibration["first"]
            runtime.activate(role, "reuse")
        cpu = process_time_ns()
        wall = perf_counter_ns()
        if controller is None:
            for key, trace in jobs:
                outputs.append(runtime.reset(key, trace))
        else:
            for tick, (key, trace) in enumerate(jobs):
                if tick and tick % exp005.WINDOW == 0:
                    target = controller.decide(role)
                    if target != role:
                        runtime.activate(target, "reuse")
                        role = target
                        schedule.append((tick, target))
                outputs.append(runtime.reset(key, trace))
                controller.counts[key] += 1
        elapsed, cpu = perf_counter_ns() - wall, process_time_ns() - cpu
        _assert_requests(outputs, correct, jobs, f"{mode} dispatch")
        samples.append({"wall_ns": elapsed, "cpu_ns": cpu})
        schedules.append(schedule)
    return {"samples": samples, "schedules": schedules, "startup_ns": startup, "requests": len(jobs),
            "result": fingerprint(correct), "wall_ns": median(row["wall_ns"] for row in samples) / len(jobs),
            "cpu_ns": median(row["cpu_ns"] for row in samples) / len(jobs)}


def dispatch_block(seed, index, profile):
    fixture = exp005.FIXTURES[index % len(exp005.FIXTURES)]
    registry, keys, machines = exp005.fixture(fixture)
    calibration = exp005.calibrate(registry, keys, machines, f"exp006:{seed}:{profile}")
    selections, control = _dispatch_calibration(keys, machines, seed)
    blocks = {}
    dwells = list(DWELLS)
    random.Random(f"exp006-dispatch-dwell:{seed}:{profile}").shuffle(dwells)
    for dwell in dwells:
        jobs = exp005.workload(f"006-dispatch:{seed}", dwell, keys)
        correct = [exp005.reference(machines[key], trace) for key, trace in jobs]
        base_order = list(DISPATCH)
        random.Random(f"exp006-dispatch:{profile}:{dwell}").shuffle(base_order)
        offset = index % len(base_order)
        order = base_order[offset:] + base_order[:offset]
        arms = {}
        for mode in order:
            gc.collect()
            arms[mode] = _dispatch_trial(registry, keys, machines, jobs, correct, mode, selections.get(mode), calibration)
        blocks[str(dwell)] = {"order": order, "arms": arms, "workload": fingerprint(jobs)}
    return {"seed": seed, "fixture": fixture, "prior": calibration, "selections": selections,
            "selection_evidence": control, "blocks": blocks}


def _dispatch_memory_worker(fixture, mode, cpu, json_choices):
    set_affinity([cpu])
    registry, keys, machines = exp005.fixture(fixture)
    choices = json.loads(json_choices)
    gc.collect()
    before = memory()
    runtime = _dispatch_install(registry, keys, machines, keys[0], mode, choices)
    gc.collect()
    installed = memory()
    for key, trace in exp005.workload("006-dispatch-memory", 8, keys)[:128]:
        runtime.reset(key, trace)
    return {"before": before, "installed": installed, "warm": memory()}


def _cumulative_order(task, template):
    standard = [Descriptor("map"), Descriptor("dense"), Descriptor("sparse"),
                *([COMPOSITE] if task.parts else []), ROWS_Z, PACKED_Z, SPARSE_Z, REFERENCE]
    return list(dict.fromkeys(([template] if template else []) + standard))


def _cumulative_attempt(task, root, seed, position, template, components, part_keys):
    search_start = perf_counter_ns()
    order = _cumulative_order(task, template)
    limit = int(0.45 * len(task.contract.serialize()))
    jobs = traces(task.contract, f"{seed}:{position}", "cumulative")
    correct = expected(task.contract, jobs)
    initial_bytes = memory()
    attempts, blobs, selected_dependencies = [], {}, {}
    selected = None
    for descriptor in order[:7]:
        # Artifacts retained from earlier tasks are part of the retained arm's input only.
        if descriptor == COMPOSITE:
            for part in task.parts:
                key = part_keys.get(part.key)
                if key is not None and key not in blobs:
                    blobs[key] = (root / "objects" / key).read_bytes()
        row, executable, deps = candidate(task, descriptor, blobs, components, part_keys)
        measured = timed_requests(executable.request, jobs, correct, 3)
        acceptable = row["closure_bytes"] <= limit and measured["wall_ns"] < 50_000
        attempts.append({**row, "measurement": measured, "meets_target": acceptable})
        if acceptable:
            selected, selected_dependencies = row["key"], deps
            chosen = attempts[-1]
            break
    if selected is None:
        chosen = min(attempts, key=lambda row: (row["closure_bytes"], row["measurement"]["wall_ns"]))
        selected = chosen["key"]
    search_cost = perf_counter_ns() - search_start
    final_bytes = memory()
    _store(root, task, blobs)
    startup = perf_counter_ns()
    installed, _, _ = load_closure(selected, blobs.__getitem__)
    activate_ns = perf_counter_ns() - startup
    holdout = traces(task.contract, f"reuse:{seed}:{position}", "validation")
    warm = timed_requests(installed.request, holdout, expected(task.contract, holdout), 3)
    wire = chosen["closure_bytes"]
    modeled_transfer = 400_000 + wire / 500_000 * 1e9
    deployments = 1
    served = 512
    return {"attempts": attempts, "target_bytes": limit, "target_ns": 50_000, "selected": selected,
            "queries": len(attempts), "evaluations": len(attempts), "membership_queries": 0,
            "llm_calls": 0, "llm_tokens": 0, "retained_template": asdict(template) if template else None,
            "template_selected": template is not None and chosen["descriptor"] == asdict(template),
            "search_wall_ns": search_cost, "runtime": warm, "bytes": wire, "deployments": deployments,
            "modeled_transfer_ns": modeled_transfer, "activate_ns": activate_ns, "requests_per_deployment": served,
            "amortized_ns_per_request": (search_cost + deployments * (activate_ns + modeled_transfer)) / served + warm["wall_ns"],
            "memory": {"before": initial_bytes, "after_search": final_bytes}}, selected_dependencies


def cumulative_block(root, seed):
    base_bits = ("0", "1")
    shared = random_controller(random.Random(f"exp006-shared:{seed}"), 16, base_bits, base_bits)
    components, part_keys, templates = {}, {}, {}
    sequence = []
    for position, family in enumerate(CUMULATIVE):
        task = make_task(family, seed * 100 + position + position // 2, shared if family == "product" else None)
        label = task.family if task.operator is None else f"{task.family}/{task.operator}"
        arms = {}
        order = ("fresh", "retained") if (seed + position) % 2 else ("retained", "fresh")
        for arm in order:
            keep = arm == "retained"
            row, reusable = _cumulative_attempt(task, root, seed, position, templates.get(label) if keep else None,
                                               components if keep else {}, part_keys if keep else {})
            arms[arm] = row
            if keep:
                chosen = next(item for item in row["attempts"] if item["key"] == row["selected"])
                if chosen["meets_target"]:
                    templates[label] = Descriptor(**chosen["descriptor"])
                    components.update(reusable)
                    part_keys.update((item.contract_key, key) for key, item in reusable.items())
        sequence.append({"position": position, "family": family, "contract": task.contract.key,
                         "parts": [part.key for part in task.parts], "order": order, "arms": arms})
    return {"seed": seed, "sequence": sequence}


def _total_verification(arm, kind):
    return sum(proof[kind] for attempt in arm["attempts"] for proof in attempt["checks"].values())


def paired(actual, control):
    pairs = list(zip(actual, control, strict=True))
    return {"delta": intervals([a - b for a, b in pairs]),
            "percent": intervals([(a / b - 1) * 100 for a, b in pairs]) if all(b > 0 for _, b in pairs) else None,
            "actual_median": median(a for a, _ in pairs), "control_median": median(b for _, b in pairs)}


def summarize(blocks, dispatch, cumulative):
    dispatch_summary = {}
    for profile, dwell in product(("idle", "cpu"), DWELLS):
        cells = [block["dispatch"][profile]["blocks"][str(dwell)]["arms"] for block in dispatch]
        dispatch_summary[f"{profile}/{dwell}"] = {
            mode: {**paired([cell[mode]["wall_ns"] for cell in cells], [cell["adaptive"]["wall_ns"] for cell in cells]),
                   "startup_ns": median(cell[mode]["startup_ns"] for cell in cells),
                   "verified": sum(cell[mode]["requests"] * len(cell[mode]["samples"]) for cell in cells)}
            for mode in DISPATCH}
    representation_summary = {}
    for family, profile in product(FAMILIES, PROFILE):
        trials = [block["families"][family] for block in blocks]
        variants = {}
        labels = {tuple(sorted(record["descriptor"].items())) for trial in trials for record in trial["candidates"]}
        for items in sorted(labels):
            descriptor = dict(items)
            matches = [(trial, next((row for row in trial["candidates"] if row["descriptor"] == descriptor), None))
                       for trial in trials]
            data, reference = [], []
            bytes_rows, process, rss, process_delta, construction, decoding = [], [], [], [], [], []
            for trial, row in matches:
                if row is None:
                    continue
                ref = next(item for item in trial["candidates"] if item["descriptor"] == asdict(REFERENCE))
                measurement = trial["metrics"][row["key"]][profile]
                data.append(measurement["validation"]["wall_ns"])
                reference.append(trial["metrics"][ref["key"]][profile]["validation"]["wall_ns"])
                bytes_rows.append(row["closure_bytes"])
                process.append(process_bytes(measurement))
                rss.append(measurement["memory"]["activated"]["rss"])
                pressured = measurement["memory"]["pressured"]
                process_delta.append(process[-1] - pressured.get("private_commit", pressured["rss"]))
                construction.append(row["generation_ns"])
                decoding.append(measurement["cold"]["activate_ns"])
            variants["/".join(descriptor[k] for k in ("layout", "encoding", "codec"))] = {
                **paired(data, reference), "wire_bytes": median(bytes_rows), "process_bytes": median(process),
                "working_set_bytes": median(rss), "process_increment_bytes": median(process_delta),
                "generation_ns": median(construction), "activate_ns": median(decoding)}
        representation_summary[f"{family}/{profile}"] = variants
    placement_summary = {}
    for scenario in SCENARIOS:
        trials = [[block["families"][family]["placement"][scenario.name] for family in FAMILIES] for block in blocks]
        placement_summary[scenario.name] = {}
        for arm in ("joint", "joint_same_pool"):
            outputs = {}
            for label, measure in (
                ("operation_ns", lambda row: row["held_out"]["total_ns"]),
                ("including_search_ns", lambda row: row["held_out_plus_search_ns"]),
                ("wire_bytes", lambda row: row["held_out"]["bytes"]),
            ):
                outputs[label] = paired([sum(measure(trial[arm]) for trial in group) for group in trials],
                                        [sum(measure(trial["sequential"]) for trial in group) for group in trials])
            outputs["edge_chosen"] = dict(Counter(trial[arm]["held_out"]["node"] for group in trials for trial in group))
            outputs["sequential_nodes"] = dict(Counter(trial["sequential"]["held_out"]["node"]
                                                       for group in trials for trial in group))
            placement_summary[scenario.name][arm] = outputs
    reuse = {}
    for name, measure in (
        ("queries", lambda arm: arm["queries"]), ("evaluations", lambda arm: arm["evaluations"]),
        ("verification_ns", lambda arm: _total_verification(arm, "verification_ns")),
        ("verification_edges", lambda arm: _total_verification(arm, "logical_edges") + _total_verification(arm, "macro_edges")),
        ("wire_bytes", lambda arm: arm["bytes"]), ("runtime_ns", lambda arm: arm["runtime"]["wall_ns"]),
        ("search_wall_ns", lambda arm: arm["search_wall_ns"]),
        ("modeled_transfer_ns", lambda arm: arm["modeled_transfer_ns"]),
        ("amortized_ns_per_request", lambda arm: arm["amortized_ns_per_request"]),
    ):
        values = {arm: [sum(measure(item["arms"][arm]) for item in block["sequence"]) for block in cumulative]
                  for arm in ("fresh", "retained")}
        reuse[name] = paired(values["retained"], values["fresh"])
    reuse["template_selections"] = sum(item["arms"]["retained"]["template_selected"]
                                       for block in cumulative for item in block["sequence"])
    reuse["dependency_reuses"] = sum(len(attempt["reused_dependencies"])
                                     for block in cumulative for item in block["sequence"]
                                     for attempt in item["arms"]["retained"]["attempts"])
    reuse["tasks"] = sum(len(block["sequence"]) for block in cumulative)
    reuse["total_amortized_per_request_ns"] = {
        name: sum(item["arms"][name]["amortized_ns_per_request"] for block in cumulative for item in block["sequence"])
        / reuse["tasks"] for name in ("fresh", "retained")}
    return {"dispatch": dispatch_summary, "representations": representation_summary, "placement": placement_summary,
            "cumulative": reuse}


def source_manifest():
    return exp005.manifest(ROOT / name for name in ("exp006.py", "substrate/representation.py",
                                                   "substrate/representation_study.py", "tests/test_representation.py",
                                                   "EXP006_RESEARCH_DESIGN.md"))


def _tasks(root, seed):
    families = {}
    for family in FAMILIES:
        task = make_task(family, seed)
        rows, rejected, blobs = [], [], {}
        for descriptor in generic_order(task):
            try:
                record, _, _ = candidate(task, descriptor, blobs)
            except ValueError as error:
                rejected.append({"descriptor": asdict(descriptor), "reason": repr(error)})
                continue
            rows.append(record)
        require(any(row["descriptor"] == asdict(REFERENCE) for row in rows), "No reference admitted")
        keys = {item for row in rows for item in row["members"]}
        _store(root, task, {key: blob for key, blob in blobs.items() if key in keys})
        families[family] = {"contract": task.contract.key, "operator": task.operator,
                            "parts": [part.key for part in task.parts], "candidates": rows,
                            "rejected": rejected, "metrics": {row["key"]: {} for row in rows}}
    return families


def _plan(seed, task, row):
    rpc = {}
    workload = {}
    for split in ("calibration", "validation"):
        split_seed = benchmark_seed(seed, split)
        jobs = traces(task.contract, split_seed, split)
        outputs = expected(task.contract, jobs)
        rpc[split] = rpc_bytes(jobs, outputs)
        workload[split] = {"seed": split_seed, "trace": fingerprint(jobs), "result": fingerprint(outputs), "rpc_bytes": rpc[split]}
    records = {Descriptor(**item["descriptor"]): item for item in row["candidates"]}
    return workload, placement(task, records, row["metrics"], rpc["calibration"], rpc["validation"])


def _usage(blocks, cumulative):
    usage = {}

    def hit(key, field, count=1):
        usage.setdefault(key, {"admissions": 0, "selections": 0, "verified_warm_requests": 0,
                               "retained_dependency_uses": 0})[field] += count

    for block in blocks:
        for family in block["families"].values():
            for row in family["candidates"]:
                for key in row["checks"]:
                    hit(key, "admissions")
                for resource in family["metrics"][row["key"]].values():
                    for split in ("calibration", "validation"):
                        trial = resource[split]
                        hit(row["key"], "verified_warm_requests", trial["requests_per_sample"] * len(trial["samples"]))
            for arms in family["placement"].values():
                for arm in arms.values():
                    hit(arm["held_out"]["key"], "selections")
    for block in cumulative:
        for result in block["sequence"]:
            for arm in result["arms"].values():
                hit(arm["selected"], "selections")
                check = arm["runtime"]
                hit(arm["selected"], "verified_warm_requests", check["requests_per_sample"] * len(check["samples"]))
                for item in arm["attempts"]:
                    check = item["measurement"]
                    hit(item["key"], "verified_warm_requests", check["requests_per_sample"] * len(check["samples"]))
                    for key in item["checks"]:
                        hit(key, "admissions")
                    for key in item["reused_dependencies"]:
                        hit(key, "retained_dependency_uses")
    return usage


def run(root, seeds):
    preserved, sources = history(), source_manifest()
    root.mkdir(parents=True, exist_ok=False)
    (root / "objects").mkdir()
    (root / "contracts").mkdir()
    cpus = affinity()
    cpu = cpus[-1]
    write(root / "environment.json", {"host": host_info(), "seeds": seeds, "cpu": cpu, "sources": sources,
                                      "history": preserved, "scenarios": [asdict(item) for item in SCENARIOS],
                                      "placement_proposals": BUDGET, "cumulative_proposals": 7,
                                      "llm": "Offline experiment with no model calls or tokens"})
    for rel in BASELINES:
        path = ROOT / rel
        if not (path / "summary.json").is_file():
            continue
        write(root / f"exp005-{path.name}.json", {"files": directory_manifest(path), "metrics": baseline_facts(path)})
    all_tasks, all_dispatch, all_reuse = [], [], []
    set_affinity([cpu])
    try:
        for index, seed in enumerate(seeds):
            families = _tasks(root, seed)
            seed_tasks, dispatch = {"seed": seed, "families": families, "traffic": {}}, {"seed": seed, "dispatch": {}}
            orders = list(PROFILE)
            random.Random(f"exp006-profile-order:{seed}").shuffle(orders)
            seed_tasks["profile_order"] = orders
            for profile in orders:
                resource, workers = [], [(tag, row) for tag, group in families.items() for row in group["candidates"]]
                random.Random(f"exp006-worker-order:{seed}:{profile}").shuffle(workers)
                seed_tasks["traffic"][profile] = {"order": [row["key"] for _, row in workers]}
                with contention(Path(__file__).resolve(), cpu, PROFILE[profile], resource):
                    for family, row in workers:
                        measurement = _worker("_measure", root, row["key"], families[family]["contract"], seed, profile, cpu)
                        families[family]["metrics"][row["key"]][profile] = measurement
                    if profile in ("idle", "cpu"):
                        dispatch["dispatch"][profile] = dispatch_block(seed, index, profile)
                seed_tasks["traffic"][profile]["background"] = resource[0]
                print(f"Measured {seed} {profile}", flush=True)
            for family, row in families.items():
                row["workload"], row["placement"] = _plan(seed, make_task(family, seed), row)
            sequence = cumulative_block(root, seed)
            write(root / f"representations-{seed}.json.gz", seed_tasks)
            write(root / f"dispatch-{seed}.json.gz", dispatch)
            write(root / f"cumulative-{seed}.json.gz", sequence)
            all_tasks.append(seed_tasks)
            all_dispatch.append(dispatch)
            all_reuse.append(sequence)
        dispatcher_memory = {}
        for fixture in exp005.FIXTURES:
            selection = next(block["dispatch"]["idle"]["selections"] for block in all_dispatch
                             if block["dispatch"]["idle"]["fixture"] == fixture) if len(seeds) >= 3 else None
            if selection is None:
                _, keys, machines = exp005.fixture(fixture)
                selection, _ = _dispatch_calibration(keys, machines, seeds[0])
            modes = list(DISPATCH)
            random.Random(f"exp006-memory-order:{fixture}").shuffle(modes)
            dispatcher_memory[str(fixture)] = {mode: _worker("_dispatch-memory", fixture, mode, cpu,
                                                             json.dumps(selection.get(mode))) for mode in modes}
        write(root / "dispatch-memory.json", dispatcher_memory)
    except (AssertionError, OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        detail = {"error": repr(error)}
        if isinstance(error, subprocess.CalledProcessError):
            detail["worker_stderr"] = error.stderr
        write(root / "failure.json", detail)
        raise
    finally:
        set_affinity(cpus)
    write(root / "summary.json", summarize(all_tasks, all_dispatch, all_reuse))
    write(root / "reuse-ledger.json", _usage(all_tasks, all_reuse))
    require(history() == preserved and source_manifest() == sources, "Historical or measurement input changed")
    write(root / "manifest.json", directory_manifest(root))
    print(f"Sealed {root}", flush=True)


def _same(actual, expected, message):
    require(canonical_json(actual) == canonical_json(expected), message)


def _measurement_audit(sample, results):
    count = len(results)
    require(sample["requests_per_sample"] == count and sample["result"] == fingerprint(results), "Request hash differs")
    raw = sample["samples"]
    require(all(row["wall_ns"] > 0 and row["cpu_ns"] >= 0 for row in raw), "Invalid timer")
    require(sample["wall_ns"] == median(row["wall_ns"] for row in raw) / count
            and sample["cpu_ns"] == median(row["cpu_ns"] for row in raw) / count
            and sample["timed_wall_ns"] == sum(row["wall_ns"] for row in raw), "Timer summary differs")


def _artifact_audit(root, task, row, reused=()):
    contracts = {item.key: item for item in (task.contract, *task.parts)}
    for key, contract in contracts.items():
        require(_read_contract(root, key) == contract, "Source contract mismatch")
    fetch = lambda key: (root / "objects" / key).read_bytes()
    executable, ready, checks = load_closure(row["key"], fetch, contracts)
    require(set(ready) == set(row["members"]) and executable.contract_key == row["contract"]
            and asdict(executable.descriptor) == row["descriptor"], "Artifact manifest differs")
    require(len(fetch(row["key"])) == row["bytes"] and sum(len(fetch(key)) for key in ready) == row["closure_bytes"],
            "Artifact byte accounting differs")
    require(set(reused) == set(row["reused_dependencies"]) and not (set(reused) & set(row["checks"])),
            "Unaccounted prior dependency proof")
    for key in reused:
        del checks[key]
    _same({key: {name: value for name, value in item.items() if name != "verification_ns"}
           for key, item in checks.items()},
          {key: {name: value for name, value in item.items() if name != "verification_ns"}
           for key, item in row["checks"].items()}, "Equivalence proof summary differs")
    return executable


def _dispatch_audit(block):
    seed = block["seed"]
    for profile in block["dispatch"]:
        data = block["dispatch"][profile]
        registry, keys, machines = exp005.fixture(data["fixture"])
        for dwell in DWELLS:
            case = data["blocks"][str(dwell)]
            jobs = exp005.workload(f"006-dispatch:{seed}", dwell, keys)
            require(fingerprint(jobs) == case["workload"] and set(case["order"]) == set(DISPATCH),
                    "Dispatch trial schedule differs")
            correct = [exp005.reference(machines[key], trace) for key, trace in jobs]
            for mode, row in case["arms"].items():
                replayed = _dispatch_trial(registry, keys, machines, jobs, correct, mode,
                                           data["selections"].get(mode), data["prior"])
                require(row["result"] == replayed["result"] and row["requests"] == len(jobs), "Dispatch replay differs")
                _same(row["schedules"], replayed["schedules"], "Adaptive trace differs")
                require(row["wall_ns"] == median(item["wall_ns"] for item in row["samples"]) / len(jobs),
                        "Dispatch timer summary differs")


def _cumulative_audit(root, block):
    seed = block["seed"]
    shared = random_controller(random.Random(f"exp006-shared:{seed}"), 16, ("0", "1"), ("0", "1"))
    templates, components = {}, set()
    for position, family in enumerate(CUMULATIVE):
        stored = block["sequence"][position]
        task = make_task(family, seed * 100 + position + position // 2, shared if family == "product" else None)
        label = task.family if task.operator is None else f"{task.family}/{task.operator}"
        jobs = traces(task.contract, f"{seed}:{position}", "cumulative")
        benchmark_jobs = traces(task.contract, f"reuse:{seed}:{position}", "validation")
        require(stored["contract"] == task.contract.key, "Cumulative source differs")
        for mode in stored["order"]:
            arm = stored["arms"][mode]
            keep = mode == "retained"
            template = templates.get(label) if keep else None
            _same(arm["retained_template"], asdict(template) if template else None, "Retained template lineage differs")
            order = _cumulative_order(task, template)
            require(arm["queries"] == arm["evaluations"] == len(arm["attempts"]) <= 7, "Discovery budget differs")
            successful = []
            for index, row in enumerate(arm["attempts"]):
                _same(row["descriptor"], asdict(order[index]), "Proposal order differs")
                reused = [key for key in row["members"][1:] if keep and key in components]
                executable = _artifact_audit(root, task, row, reused)
                results = expected(task.contract, jobs)
                require([executable.request(*job) for job in jobs] == results, "Candidate execution differs")
                _measurement_audit(row["measurement"], results)
                target = int(0.45 * len(task.contract.serialize()))
                require(arm["target_bytes"] == target and arm["target_ns"] == 50_000, "Cumulative target differs")
                meets = row["closure_bytes"] <= target and row["measurement"]["wall_ns"] < arm["target_ns"]
                require(meets == row["meets_target"], "Stopping criterion differs")
                if meets:
                    successful.append(row)
            chosen = successful[0] if successful else min(arm["attempts"], key=lambda row: (row["closure_bytes"],
                                                                                             row["measurement"]["wall_ns"]))
            require(chosen["key"] == arm["selected"] and (not successful or successful == arm["attempts"][-1:]),
                    "Selected candidate differs")
            installed, _, _ = load_closure(chosen["key"], lambda key: (root / "objects" / key).read_bytes())
            results = expected(task.contract, benchmark_jobs)
            require([installed.request(*job) for job in benchmark_jobs] == results, "Cumulative validation differs")
            _measurement_audit(arm["runtime"], results)
            if keep and successful:
                templates[label] = Descriptor(**chosen["descriptor"])
                components.update(chosen["members"][1:])


def audit(root):
    require(directory_manifest(root) == read(root / "manifest.json"), "Evidence manifest mismatch")
    environment = read(root / "environment.json")
    require(environment["sources"] == source_manifest() and environment["history"] == history(),
            "Source or historical evidence changed")
    for item in BASELINES:
        source = ROOT / item
        path = root / f"exp005-{source.name}.json"
        if path.is_file():
            record = read(path)
            _same(record, {"files": directory_manifest(source), "metrics": baseline_facts(source)},
                  "Historical baseline metrics or files changed")
    all_tasks, all_dispatch, all_reuse = [], [], []
    for seed in environment["seeds"]:
        block = read(root / f"representations-{seed}.json.gz")
        for family, trial in block["families"].items():
            task = make_task(family, seed)
            require(trial["contract"] == task.contract.key, "Held-out task changed")
            for row in trial["candidates"]:
                executable = _artifact_audit(root, task, row)
                for split in ("calibration", "validation"):
                    jobs = traces(task.contract, benchmark_seed(seed, split), split)
                    results = expected(task.contract, jobs)
                    require([executable.request(*job) for job in jobs] == results, "Held-out replay differs")
                    for resource in trial["metrics"][row["key"]].values():
                        _measurement_audit(resource[split], results)
            workload, plans = _plan(seed, task, trial)
            _same(workload, trial["workload"], "Reference workload or network bytes differ")
            _same(plans, trial["placement"], "Placement choices or resource totals differ")
        dispatch = read(root / f"dispatch-{seed}.json.gz")
        _dispatch_audit(dispatch)
        cumulative = read(root / f"cumulative-{seed}.json.gz")
        _cumulative_audit(root, cumulative)
        all_tasks.append(block)
        all_dispatch.append(dispatch)
        all_reuse.append(cumulative)
        print(f"Audited {seed}", flush=True)
    _same(summarize(all_tasks, all_dispatch, all_reuse), read(root / "summary.json"), "Summary differs from evidence")
    _same(_usage(all_tasks, all_reuse), read(root / "reuse-ledger.json"), "Reuse ledger differs from evidence")
    print(f"Verified {len(read(root / 'manifest.json'))} files", flush=True)


def main():
    if sys.argv[1:2] == ["load"]:
        child_load(int(sys.argv[2]), float(sys.argv[3]))
        return
    if sys.argv[1:2] == ["_measure"]:
        _, _, root, key, contract, seed, profile, cpu = sys.argv
        print(json.dumps(_measure_worker(Path(root), key, contract, int(seed), profile, int(cpu))))
        return
    if sys.argv[1:2] == ["_dispatch-memory"]:
        _, _, fixture, mode, cpu, choices = sys.argv
        print(json.dumps(_dispatch_memory_worker(int(fixture), mode, int(cpu), choices)))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run", "verify", "baseline-run", "baseline-verify"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("--seeds", type=int, nargs="+", default=SEEDS)
    options = parser.parse_args()
    require(1 <= len(options.seeds) <= 12 and len(set(options.seeds)) == len(options.seeds), "Use distinct seeds")
    if options.command == "run":
        run(options.directory.resolve(), options.seeds)
    elif options.command == "verify":
        audit(options.directory.resolve())
    else:
        baseline(options.command, options.directory.resolve())


if __name__ == "__main__":
    main()
