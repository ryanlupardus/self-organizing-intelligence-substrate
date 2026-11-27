"""Independent resource measurements and a library scaling fixture."""

from collections import Counter
from itertools import product
from pathlib import Path
from random import Random
from statistics import median
import sys
from time import perf_counter_ns, process_time_ns

import exp006
import exp007
import exp007_cpu
from substrate.computation import Component, node, verify_component
from substrate.invention_study import jobs, task
from substrate.lifecycle import Certificates, Cost, Inventory
from substrate.machine import digest
from substrate.measurement_host import affinity, host_info, memory, set_affinity
from substrate.representation import Contract
from substrate.representation_study import expected, fingerprint
from substrate.synthesis import Lanes, Library, initial_library, novelty, observations, solve_field, truth_body


def scaling():
    """Index build and hit cost, proof work and macro cost at matched enumeration caps."""
    a, b = ("arg", 0), ("arg", 1)
    different = []
    legacy = Library()
    for left, right, value in product(("add", "xor", "or", "and"), ("add", "xor", "or", "and"), range(2, 16)):
        item = Component(2, node(left, a, node(right, b, ("lit", value))))
        truth = truth_body(item.expression, 2)
        if legacy.admit(item, truth, {"fixture": "scaling"}):
            different.append((item, truth))
        if len(different) == 20:
            break
    target = Component(2, node("add", node("xor", a, b), b))
    target_truth = truth_body(target.expression, 2)
    points, fields = observations(task("relay", 701))
    results = []
    for count in (0, 4, 8, 16, 20):
        trials = []
        for _ in range(4):
            cost = Cost()
            inventory = cost.measure("index_setup", Inventory, 24, 32_768)
            for item, truth in different[:count]:
                inventory.insert(item, truth, "verified fixture", 0, cost)
            inventory.insert(target, target_truth, "clock truth contract", 0, cost)
            key = target.key
            for _ in range(128):
                cost.measure("lookup", inventory.fetch, key)
                cost.measure("cached_certificate", inventory.authority.resolve, key, target.serialize(), target_truth)
            for _ in range(8):
                cost.measure("full_leaf_proof", verify_component, target.serialize(), target_truth)
                cost.measure("legacy_novelty", novelty, target, target_truth, initial_library())
            macros = [(key, entry.component.expression, entry.component.arity) for key, entry in inventory.entries.items()]
            _, data = cost.measure("macro_evaluation_with_generation", solve_field, points, fields[0], macros, "generic", 3200)
            trials.append({"wall": cost.wall, "cpu": cost.cpu, "field": data,
                           "count": len(inventory.entries), "occupancy": inventory.occupancy})
        results.append({"distractors": count, "trials": trials})
    complexity = []
    for depth in (1, 2, 4, 8, 12):
        expr = a
        for i in range(depth):
            expr = node(("xor", "add")[i % 2], expr, b)
        item = Component(2, expr)
        truth = truth_body(expr, 2)
        for trial in range(5):
            cost = Cost()
            authority = Certificates()
            blob = cost.measure("serialization", item.serialize)
            for _ in range(8):
                cost.measure("component_verification", authority.admit, blob, truth)
            complexity.append({"depth": depth, "wall": cost.wall, "cpu": cost.cpu, "bytes": len(blob)})
    return {"inventory_size": results, "complexity": complexity}


def reference(root):
    archive = exp007.ROOT / "exp007-evidence" / "held-out-001"
    rows = {}
    for seed in exp007.SEEDS:
        relay = next(t for t in exp006.read(archive / f"episodes-{seed}.json.gz")["trials"] if t["family"] == "relay")
        contract = Contract.deserialize(exp007._read_object(archive, relay["contract"]))
        keys = {"retained": exp007._compact_winner(relay, "components"),
                "compact": exp007._strong_control(relay), "indexed": relay["controls"]["indexed"]}
        traces = jobs(contract, seed + 801, False)
        truth = expected(contract, traces)
        order = list(keys)
        Random(f"008/reference-cpu/{seed}").shuffle(order)
        samples = {}
        for name in order:
            key = keys[name]
            artifact = relay["artifacts"][key]
            timings = []
            for _ in range(7):
                now = perf_counter_ns()
                run = exp007._activation(archive, artifact, key, contract)
                timings.append(perf_counter_ns() - now)
            base = []
            for _ in range(2):
                repeats = 8
                while True:
                    sample = exp007_cpu._sample(run, traces, truth, repeats)
                    if sample["cpu_ns"] >= 40_000_000:
                        break
                    repeats *= 2
                    if repeats > 4096:
                        raise RuntimeError("CPU sample exceeded measurement budget")
                base.append(sample)
            samples[name] = {"cold_ns": timings, "batches": base, "memory": memory(), "wire": artifact["wire_bytes"]}
        rows[str(seed)] = {"order": order, "samples": samples, "trace_sha256": fingerprint(truth)}
        print(f"Fresh reference seed {seed}", flush=True)
    exp006.write(root / "reference.json", rows)
    return rows


def run(root):
    root.mkdir()
    host = host_info()
    set_affinity([affinity()[-1]])
    exp006.write(root / "host.json", host)
    exp006.write(root / "scaling.json", scaling())
    reference(root)
    exp006.write(root / "manifest.json", exp006.directory_manifest(root))


if __name__ == "__main__":
    run(Path(sys.argv[1]))

