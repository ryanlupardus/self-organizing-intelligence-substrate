"""Offline measured execution and switching experiment. Timings are host observations."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import gc
import gzip
import json
from itertools import product
from pathlib import Path
import random
import shutil
from statistics import mean, median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time_ns, sleep
import tracemalloc
from unittest.mock import patch

from benchmark import intervals, require
from exp002 import ROOT, record
from exp004 import historical as previous_history
from substrate.evaluator import make_tasks
from substrate.local_runtime import LocalRuntime, binary, indexed, initialize, lookup, verify_tree
from substrate.machine import canonical_json, digest, equivalent
from substrate.measurement_host import affinity, child_load, contention, host_info, memory, set_affinity
from substrate.registry import Registry, inspect_package
from substrate.role_shift import SETUP_UNITS, warm_units


SEEDS = (401, 409, 419, 421, 431, 433, 439, 443, 449)
FIXTURES = (277, 281, 283)
LEVELS = ("idle", "moderate", "heavy")
PROFILES = ("reuse", "rebuild", "revalidate")
DWELLS = (0, 8, 32, 128, 512)
MODES = ("fixed", "adaptive", "selective")
WINDOW = 8
PAST_SOURCE = "fbc3f8d32f54d47fa5ec71f8dff0459fb1bf7fc5ba33fbd0b460e2425d34ff2f"
HISTORY_004 = {"count": 1690, "sha256": "c2237d7b07680fad662d8e82e2146e66f862a254cfb8ba78e0fd905eb57f5f8a"}


def manifest(files):
    return {path.relative_to(ROOT).as_posix(): digest(path.read_bytes()) for path in files}


def history():
    previous = previous_history()
    files = manifest(path for name in ("development-001", "held-out-001", "selective-001")
                     for path in (ROOT / "exp004-evidence" / name).rglob("*") if path.is_file())
    current = {"count": len(files), "sha256": digest(canonical_json(files))}
    require(current == HISTORY_004, "Historical Experiment 004 evidence changed")
    return {**previous, "exp004": current}


def source():
    return manifest(path for pattern in ("*.py", "substrate/*.py", "tests/*.py") for path in ROOT.glob(pattern))


def fixture(seed):
    registry = Registry(ROOT / "exp004-evidence" / "held-out-001" / f"seed-{seed}" / "learning/registry/library")
    packages = [registry.get(key) for key in registry.catalog()]
    by_name = {json.loads(package.blob)["provenance"]["task"]: package for package in packages}
    references = {task.name: task.reference for group in make_tasks(seed) for task in group}
    names = ("component-0", "component-1", "component-3")
    selected = tuple(by_name[name].key for name in names)
    machines = {package.key: package.machine for package in by_name.values()}
    for name, package in by_name.items():
        require(equivalent(package.machine, references[name]).equivalent, f"Reference mismatch for {name}")
    return registry, selected, machines


def workload(seed, dwell, keys):
    rng = random.Random(f"exp005-workload-v1:{seed}:{dwell}")
    total = max(1536, dwell * 4)
    jobs = []
    for index in range(total):
        favorite = int(bool(dwell) and index // dwell % 2 == 1)
        draw = rng.random()
        capability = 2 if draw < 0.03 else favorite if draw < 0.87 else 1 - favorite
        trace = tuple(rng.choice("01") for _ in range(rng.randrange(14, 31)))
        jobs.append((keys[capability], trace))
    return jobs


def reference(machine, trace, state=None):
    if state is None:
        state = machine.initial
    outputs = []
    for symbol in trace:
        edge = machine.rows[state][machine.inputs.index(symbol)]
        state = edge[0]
        outputs.append(edge[1])
    return tuple(outputs), state


def distribution(values):
    ordered = sorted(values)
    if not ordered:
        return None
    return {"median": median(ordered), "p95": ordered[(95 * len(ordered) + 99) // 100 - 1],
            "p99": ordered[(99 * len(ordered) + 99) // 100 - 1], "n": len(ordered)}


def samples(function, count, batch=1):
    for _ in range(min(count, 12)):
        function()
    observations = []
    for _ in range(count):
        start = perf_counter_ns()
        for _ in range(batch):
            function()
        observations.append((perf_counter_ns() - start) / batch)
    return distribution(observations)


def installed_runtime(registry, keys, profile, first):
    runtime = LocalRuntime(registry)
    for key in keys:
        runtime.install(key)
    if profile == "reuse":
        for key in keys[:2]:
            runtime.activate(key, profile)
    runtime.activate(first, profile)
    return runtime


def calibrate(registry, keys, machines, seed):
    jobs = workload(f"calibration:{seed}", 0, keys)
    first = Counter(key for key, _ in jobs).most_common(1)[0][0]
    runtime = installed_runtime(registry, keys, "reuse", first)
    rng = random.Random(f"kernel-order:{seed}")
    kernels = {"ordinary": {}, "fast": {}, "binary": {}}
    costs = {tag: [] for tag in (*kernels, "historical_interpreter")}
    for key in keys:
        machine = machines[key]
        for name, factory in (("ordinary", indexed), ("fast", initialize), ("binary", binary)):
            kernels[name][key] = factory(machine)
        for state, symbol in product(range(len(machine.rows)), machine.inputs):
            for compiled in kernels.values():
                require(compiled[key]((symbol,), state) == reference(machine, (symbol,), state),
                        f"Compiled edge mismatch: {key} state {state} symbol {symbol}")
    probes = [(key, trace) for key, trace in jobs if key in keys[:2]][:96]
    def batch(name):
        start = perf_counter_ns()
        if name == "historical_interpreter":
            for key, trace in probes:
                machines[key].run(trace)
        else:
            available = kernels[name]
            for key, trace in probes:
                available[key](trace, machines[key].initial)
        return (perf_counter_ns() - start) / len(probes)

    for _ in range(24):
        order = list(costs)
        rng.shuffle(order)
        for name in order:
            costs[name].append(batch(name))

    def switch_cycle(profile):
        runtime.activate(keys[0], profile)
        runtime.activate(keys[1], profile)

    def decision_observations():
        counts = Counter()
        for key, _ in probes:
            counts[key] += 1

    profile_costs = {profile: samples(lambda: switch_cycle(profile), 25, 3) for profile in PROFILES}
    calibration = {"first": first, "kernels": {name: distribution(values) for name, values in costs.items()},
                   "switch_pair_ns": profile_costs, "observation_batch_ns": samples(decision_observations, 18, 5),
                   "probe_count": len(probes)}
    calibration["decision_ns"] = {}
    for mode in MODES[1:]:
        controller = Controller(mode, keys, "rebuild", calibration)
        values = []
        for offset in range(0, len(jobs) - WINDOW, WINDOW):
            controller.counts.update(key for key, _ in jobs[offset:offset + WINDOW])
            start = perf_counter_ns()
            controller.decide(first)
            values.append(perf_counter_ns() - start)
        calibration["decision_ns"][mode] = distribution(values)
    return calibration


class Controller:
    def __init__(self, mode, keys, profile, calibration):
        self.mode = mode
        self.keys = keys[:2]
        self.counts = Counter()
        self.pending = None
        self.cooldown = 0
        self.gain = max(0, calibration["kernels"]["ordinary"]["median"] - calibration["kernels"]["fast"]["median"])
        self.setup = calibration["switch_pair_ns"][profile]["median"] / 2

    def decide(self, current):
        candidate = max(self.keys, key=lambda key: (self.counts[key], key == current))
        margin = self.counts[candidate] - self.counts[current]
        self.counts.clear()
        if self.mode == "adaptive":
            return candidate if margin >= 2 else current
        self.cooldown = max(0, self.cooldown - 1)
        if margin < 2:
            self.pending = None
        elif (candidate == self.pending and not self.cooldown
              and 4 * margin * self.gain > 1.25 * self.setup):
            self.pending = None
            self.cooldown = 4
            return candidate
        else:
            self.pending = candidate
        return current


def trial(registry, keys, jobs, mode, profile, calibration, expected):
    first = calibration["first"]
    setup = perf_counter_ns()
    runtime = installed_runtime(registry, keys, profile, first)
    startup_ns = perf_counter_ns() - setup
    for key, trace in jobs[:32]:
        runtime.reset(key, trace)
    controller = Controller(mode, keys, profile, calibration)
    role = first
    results, latency, switches, schedule = [], [], [], []
    legacy = fast_requests = decision_ns = 0
    cpu = process_time_ns()
    wall = perf_counter_ns()
    for tick, (key, trace) in enumerate(jobs):
        begin = perf_counter_ns()
        if mode != "fixed" and tick and tick % WINDOW == 0:
            target = controller.decide(role)
            decision_ns += perf_counter_ns() - begin
            if target != role:
                before = perf_counter_ns()
                runtime.activate(target, profile)
                switches.append(perf_counter_ns() - before)
                schedule.append((tick, target))
                role = target
        output = runtime.reset(key, trace)
        if mode != "fixed":
            controller.counts[key] += 1
        latency.append(perf_counter_ns() - begin)
        results.append(output)
    elapsed_ns = perf_counter_ns() - wall
    cpu_ns = process_time_ns() - cpu
    switches_at = dict(schedule)
    role = first
    for i, ((key, trace), correct, observed) in enumerate(zip(jobs, expected, results, strict=True)):
        if correct != observed:
            raise ValueError({"request": i, "key": key, "trace": trace, "expected": correct,
                              "observed": observed, "mode": mode, "profile": profile, "schedule": schedule})
        role = switches_at.get(i, role)
        active = key == role
        fast_requests += active
        legacy += warm_units(len(trace)) if active else len(trace)
    return {"mode": mode, "requests": len(jobs), "rare_completed": sum(key == keys[-1] for key, _ in jobs),
            "elapsed_ns": elapsed_ns, "cpu_ns": cpu_ns, "startup_ns": startup_ns, "latency": latency,
            "switch_ns": switches, "schedule": schedule, "decision_ns": decision_ns,
            "fast_requests": fast_requests, "legacy_units": legacy + SETUP_UNITS * len(schedule),
            "result_hash": digest(canonical_json(results))}


def microbench(root, registry, keys, machines):
    key = keys[0]
    machine = machines[key]
    trace = workload("startup-micro", 0, keys)[0][1]
    address = registry.path / f"{key}.json"
    runtime = LocalRuntime(registry, root / "state")
    runtime.install(key)
    session = "a" * 32
    revision = 0

    def advance():
        nonlocal revision
        _, _, revision = runtime.advance(key, session, trace, revision)

    def install():
        LocalRuntime(registry).install(key)

    cached_artifacts = {key: address.read_bytes()}
    authority = registry.catalog()
    results = {"file_lookup_ns": samples(lambda: lookup(registry, key), 50),
               "cache_lookup_ns": samples(lambda: cached_artifacts[key], 60, 256),
               "warm_install_lookup_ns": samples(lambda: runtime.install(key), 60, 64),
               "verify_blob_ns": samples(lambda: inspect_package(key, cached_artifacts[key], authority), 50),
               "verified_dependency_lookup_ns": samples(lambda: verify_tree(registry, key), 50),
               "cold_install_ns": samples(install, 50),
               "initialize_ns": samples(lambda: initialize(machine), 50, 4),
               "state_checkpoint_ns": samples(advance, 48),
               "process_start_ns": samples(lambda: subprocess.run([sys.executable, "-B", "-c", "pass"],
                                                                    check=True, timeout=5), 24)}

    new_process = subprocess.Popen([sys.executable, "-B", str(ROOT / "exp005.py"), "pipe"],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        def echo():
            new_process.stdin.write(b"SOIS\n")
            new_process.stdin.flush()
            require(new_process.stdout.readline() == b"SOIS\n", "Pipe echo failed")
        results["pipe_round_trip_ns"] = samples(echo, 120)
    finally:
        new_process.stdin.close()
        try:
            new_process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            new_process.kill()
            new_process.wait()
        new_process.stdout.close()

    tracemalloc.start()
    baseline = tracemalloc.get_traced_memory()[0]
    retained = [initialize(machines[item]) for item in keys[:2]]
    live, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    require(all(callable(item) for item in retained), "Could not retain measured kernels")
    results["two_kernel_heap_bytes"] = {"retained": live - baseline, "peak": peak - baseline}
    results["checkpoint_bytes"] = (root / "state" / f"{session}.json").stat().st_size
    return results


def projection(run, fixed, calibration, profile):
    gain = calibration["kernels"]["ordinary"]["median"] - calibration["kernels"]["fast"]["median"]
    setup = calibration["switch_pair_ns"][profile]["median"] / 2
    overhead = calibration["observation_batch_ns"]["median"] / calibration["probe_count"]
    decisions = calibration["decision_ns"][run["mode"]]["median"] * ((run["requests"] - 1) // WINDOW)
    estimate = ((fixed["fast_requests"] - run["fast_requests"]) * gain + setup * len(run["schedule"])
                + overhead * run["requests"] + decisions) / run["requests"]
    return estimate


def summarize(blocks):
    cells = {}
    for level, profile, dwell in product(LEVELS, PROFILES, DWELLS):
        runs = []
        for block in blocks:
            matching = next(case for case in block["cases"] if case["profile"] == profile and case["dwell"] == dwell) if block["level"] == level else None
            if matching is not None:
                runs.append((matching["arms"], block["calibration"]))
        if not runs:
            continue
        values = {}
        for mode in MODES:
            group = [arms[mode] for arms, _ in runs]
            values[mode] = {"completed": sum(row["requests"] for row in group),
                            "rare_completed": sum(row["rare_completed"] for row in group),
                            "elapsed_ns_per_request": median(row["elapsed_ns"] / row["requests"] for row in group),
                            "cpu_ns_per_request": median(row["cpu_ns"] / row["requests"] for row in group),
                            "verified_requests_per_second": median(1e9 * row["requests"] / row["elapsed_ns"] for row in group),
                            "request_latency_ns": distribution([value for row in group for value in row["latency"]]),
                            "switch_latency_ns": distribution([value for row in group for value in row["switch_ns"]]),
                            "startup_ns": distribution([row["startup_ns"] for row in group]),
                            "mean_switches": mean(len(row["schedule"]) for row in group),
                            "mean_decision_ns": mean(row["decision_ns"] for row in group),
                            "mean_slot_hits": mean(row["fast_requests"] / row["requests"] for row in group)}
            if mode == "fixed":
                continue
            elapsed, cpu, legacy, revised, residual, payback = [], [], [], [], [], []
            for arms, calibration in runs:
                row, fixed = arms[mode], arms["fixed"]
                count = row["requests"]
                difference = (row["elapsed_ns"] - fixed["elapsed_ns"]) / count
                elapsed.append(difference)
                cpu.append((row["cpu_ns"] - fixed["cpu_ns"]) / count)
                legacy.append(100 * (row["legacy_units"] / fixed["legacy_units"] - 1))
                guess = projection(row, fixed, calibration, profile)
                revised.append(guess)
                residual.append(difference - guess)
                gain = calibration["kernels"]["ordinary"]["median"] - calibration["kernels"]["fast"]["median"]
                if gain > 0:
                    payback.append(calibration["switch_pair_ns"][profile]["median"] / (2 * gain))
            values[mode].update({"paired_elapsed_delta_ns": intervals(elapsed), "paired_cpu_delta_ns": intervals(cpu),
                                 "legacy_delta_pct": intervals(legacy), "revised_delta_ns": intervals(revised),
                                 "revised_residual_ns": intervals(residual),
                                 "net_slot_hits_to_pay_one_switch": distribution(payback)})
        cells[f"{level}/{profile}/{dwell}"] = values
    return {"cells": cells, "blocks": len(blocks), "runs": sum(3 * len(block["cases"]) for block in blocks),
            "requests": sum(row["requests"] for block in blocks for case in block["cases"] for row in case["arms"].values())}


def block_run(root, seed, level, selected, prior, fixtures):
    rng = random.Random(f"exp005-factor-order:{seed}:{level}")
    registry, keys, machines = fixtures[selected]
    start = perf_counter_ns()
    calibration = calibrate(registry, keys, machines, seed)
    calibration["shared_elapsed_ns"] = perf_counter_ns() - start
    cases = []
    conditions = list(product(PROFILES, DWELLS))
    rng.shuffle(conditions)
    memory_before = memory()
    for profile, dwell in conditions:
        jobs = workload(seed, dwell, keys)
        expected = [reference(machines[key], trace) for key, trace in jobs]
        modes = list(MODES)
        random.Random(f"exp005-mode-order:{profile}:{dwell}:{level}").shuffle(modes)
        order = modes[prior % len(modes):] + modes[:prior % len(modes)]
        arms = {}
        for mode in order:
            gc.collect()
            try:
                arms[mode] = trial(registry, keys, jobs, mode, profile, calibration, expected)
            except (ValueError, RuntimeError, OSError) as error:
                record(root / "failure.json", {"seed": seed, "fixture": selected, "level": level, "profile": profile,
                                               "dwell": dwell, "mode": mode, "error": repr(error)}, False)
                raise
        cases.append({"profile": profile, "dwell": dwell, "order": order, "arms": arms,
                      "trace_sha256": digest(canonical_json(jobs))})
    return {"seed": seed, "level": level, "fixture": selected, "calibration": calibration,
            "memory_before": memory_before, "memory_after": memory(), "cases": cases}


def fault_examples(registry, keys, machines):
    events = []

    def denied(action, expected, operation):
        try:
            operation()
        except expected as error:
            events.append({"action": action, "result": "rejected", "error": type(error).__name__})
        else:
            raise ValueError(f"Fault fixture unexpectedly accepted {action}")

    old, new = keys[:2]
    session = "b" * 32
    with TemporaryDirectory() as directory:
        path = Path(directory)
        damaged = Registry(path / "registry")
        shutil.copyfile(registry.path / "admissions.index", damaged.path / "admissions.index")
        (damaged.path / f"{old}.json").write_bytes(b"{}")
        denied("install corrupted bytes", ValueError, lambda: LocalRuntime(damaged).install(old))
        composed = next(key for key in machines if registry.get(key).dependencies)
        shutil.copyfile(registry.path / f"{composed}.json", damaged.path / f"{composed}.json")
        denied("install without dependency files", FileNotFoundError, lambda: LocalRuntime(damaged).install(composed))
        runtime = LocalRuntime(registry, path / "state", capacity=2)
        for key in (old, new):
            runtime.install(key)
        runtime.activate(old)
        events.append({"action": "activate prior role", "key": runtime.role})
        with patch("substrate.local_runtime.initialize", side_effect=MemoryError("injected")):
            denied("switch with injected allocation failure", MemoryError, lambda: runtime.activate(new))
        require(runtime.role == old, "Failed activation displaced the old role")
        denied("install beyond capacity", ValueError, lambda: runtime.install(keys[2]))
        original = runtime.advance(old, session, ("1",), 0)
        events.append({"action": "commit first checkpoint", "trace": ("1",), "checkpoint": original})
        with patch("substrate.local_runtime._replace_atomically", side_effect=OSError("injected")):
            denied("interrupt before atomic replacement", OSError, lambda: runtime.advance(old, session, ("0",), 1))
        recovered = LocalRuntime(registry, path / "state")
        recovered.install(old)
        actual = recovered.advance(old, session, ("0",), 1)
        require(actual == (*reference(machines[old], ("0",), original[1]), 2), "Checkpoint recovery changed state")
        events.append({"action": "reopen and resume", "trace": ("0",), "checkpoint": actual})
        denied("retry stale revision", ValueError, lambda: recovered.advance(old, session, ("0",), 1))
        runtime.invalidate(old)
        require(runtime.reset(old, ("1",)) == reference(machines[old], ("1",)), "Invalidation changed admission")
        events.append({"action": "invalidate warm kernel", "role": runtime.role, "ordinary_service": True})
    return events


def measured_run(root, seeds, levels):
    previous = history()
    files = source()
    original = {name: value for name, value in files.items()
                if name not in {"exp005.py", "substrate/local_runtime.py", "substrate/measurement_host.py",
                                "tests/test_local_runtime.py"}}
    require(len(original) == 26 and digest(canonical_json(original)) == PAST_SOURCE, "Baseline Python source changed")
    root.mkdir(parents=True, exist_ok=False)
    host = host_info()
    original_cpus = affinity()
    cpu = original_cpus[-1]
    record(root / "environment.json", {"experiment": "SOIS-005", "host": host, "affinity_cpu": cpu, "seeds": seeds,
                                       "levels": levels, "history": previous, "source_files": files,
                                       "source_sha256": digest(canonical_json(files)), "baseline_source_sha256": PAST_SOURCE,
                                       "started_utc": datetime.now(timezone.utc).isoformat()}, False)
    fixtures = {seed: fixture(seed) for seed in FIXTURES}
    record(root / "faults.json", fault_examples(*fixtures[FIXTURES[0]]), False)
    blocks = []
    set_affinity([cpu])
    try:
        sleep(0.20)
        record(root / "micro.json", microbench(root, *fixtures[FIXTURES[0]]), False)
        for index, seed in enumerate(seeds):
            order = list(levels)
            random.Random(f"exp005-load-order:{seed}").shuffle(order)
            for level in order:
                measurements = []
                with contention(ROOT / "exp005.py", cpu, level, measurements):
                    block = block_run(root, seed, level, FIXTURES[index % len(FIXTURES)], index, fixtures)
                block["background"] = measurements[0]
                record(root / f"{seed}-{level}.json.gz", block, False)
                blocks.append(block)
                print(f"Measured {seed} {level}", flush=True)
    finally:
        set_affinity(original_cpus)
    record(root / "summary.json", summarize(blocks), False)
    require(history() == previous and source() == files, "Evidence or source changed during measurement")


def read(path):
    return json.loads(gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes())


def check_source(root, recorded):
    current = source()
    if current == recorded:
        return
    # A completed measurement may predate a replay-only fix. Validate its original runner bytes.
    snapshot = root / "source-measurement.py.snapshot"
    require(snapshot.is_file(), "Measurement source revision differs")
    current["exp005.py"] = digest(snapshot.read_bytes())
    require(current == recorded, "Measurement source revision differs")


def verify(root):
    configuration = read(root / "environment.json")
    require(history() == configuration["history"], "Historical evidence changed")
    check_source(root, configuration["source_files"])
    blocks = [read(root / f"{seed}-{level}.json.gz") for seed in configuration["seeds"] for level in configuration["levels"]]
    fixtures = {seed: fixture(seed) for seed in FIXTURES}
    record(root / "faults.json", fault_examples(*fixtures[FIXTURES[0]]), True)
    for block in blocks:
        registry, keys, machines = fixtures[block["fixture"]]
        for case in block["cases"]:
            jobs = workload(block["seed"], case["dwell"], keys)
            expected = [reference(machines[key], trace) for key, trace in jobs]
            require(case["trace_sha256"] == digest(canonical_json(jobs)), "Workload changed")
            for mode in MODES:
                stored = case["arms"][mode]
                rerun = trial(registry, keys, jobs, mode, case["profile"], block["calibration"], expected)
                for key in ("requests", "rare_completed", "schedule", "fast_requests", "legacy_units", "result_hash"):
                    require(canonical_json(rerun[key]) == canonical_json(stored[key]),
                            f"Replay mismatch for {block['seed']} {mode} {key}")
                require(len(stored["latency"]) == stored["requests"] and
                        len(stored["switch_ns"]) == len(stored["schedule"]) and
                        all(value > 0 for value in stored["latency"] + stored["switch_ns"]), "Invalid observed samples")
        print(f"Audited {block['seed']} {block['level']}", flush=True)
    require(summarize(blocks) == read(root / "summary.json"), "Timing summary differs from raw evidence")


def cpu_probe(root):
    """Remeasure CPU utilization over longer windows to reduce Windows accounting quantization."""
    root.mkdir(parents=True, exist_ok=False)
    registry, keys, machines = fixture(277)
    original_cpus = affinity()
    cpu = original_cpus[-1]
    host = host_info()
    output = []
    set_affinity([cpu])
    try:
        for index, seed in enumerate((457, 461, 463)):
            levels = list(LEVELS)
            random.Random(seed).shuffle(levels)
            jobs = workload(seed, 128, keys)
            expected = [reference(machines[key], trace) for key, trace in jobs]
            for level in levels:
                background = []
                with contention(ROOT / "exp005.py", cpu, level, background):
                    calibration = calibrate(registry, keys, machines, seed)
                    for mode in MODES[index:] + MODES[:index]:
                        first = calibration["first"]
                        runtime = installed_runtime(registry, keys, "reuse", first)

                        def process_batch():
                            runtime.activate(first, "reuse")
                            role = first
                            controller = Controller(mode, keys, "reuse", calibration)
                            results = []
                            for request, (key, trace) in enumerate(jobs):
                                if mode != "fixed" and request and request % WINDOW == 0:
                                    target = controller.decide(role)
                                    if target != role:
                                        runtime.activate(target, "reuse")
                                        role = target
                                results.append(runtime.reset(key, trace))
                                if mode != "fixed":
                                    controller.counts[key] += 1
                            return results

                        require(process_batch() == expected, "CPU probe failed behavioral verification")
                        before = memory()
                        cpu_started, wall_started = process_time_ns(), perf_counter_ns()
                        batches = 0
                        elapsed = 0
                        while elapsed < 600_000_000:
                            observed = process_batch()
                            batches += 1
                            elapsed = perf_counter_ns() - wall_started
                        elapsed_cpu = process_time_ns() - cpu_started
                        require(observed == expected, "CPU probe failed behavioral verification")
                        output.append({"seed": seed, "mode": mode, "level": level, "wall_ns": elapsed,
                                       "cpu_ns": elapsed_cpu, "requests": batches * len(jobs),
                                       "memory_before": before, "memory_after": memory()})
                for row in output[-3:]:
                    row["background"] = background[0]
    finally:
        set_affinity(original_cpus)
    record(root / "cpu.json", {"host": host, "affinity_cpu": cpu, "history": history(), "rows": output,
                               "source_sha256": digest(canonical_json(source()))}, False)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "load":
        child_load(int(sys.argv[2]), float(sys.argv[3]))
        return
    if sys.argv[1:] == ["pipe"]:
        for line in sys.stdin.buffer:
            sys.stdout.buffer.write(line)
            sys.stdout.buffer.flush()
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run", "verify", "cpu"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("--seeds", type=int, nargs="+", default=SEEDS)
    parser.add_argument("--levels", nargs="+", choices=LEVELS, default=LEVELS)
    args = parser.parse_args()
    require(len(set(args.seeds)) == len(args.seeds) and len(set(args.levels)) == len(args.levels)
            and len(args.seeds) <= 12, "Use distinct seeds and CPU levels and at most twelve seeds")
    if args.command == "run":
        measured_run(args.directory, args.seeds, args.levels)
    elif args.command == "verify":
        verify(args.directory)
    else:
        cpu_probe(args.directory)


if __name__ == "__main__":
    main()
