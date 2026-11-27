"""Deterministic task families, candidate budgets and placement costs for SOIS-006."""

from dataclasses import asdict, dataclass
import random
from itertools import product
from time import perf_counter_ns

from .machine import Machine, canonical_json, digest
from .representation import Contract, Descriptor, encode, full_product, load_closure


FAMILIES = ("event", "dense", "product")
BUDGET = 5
REFERENCE = Descriptor("reference")
MAP = Descriptor("map")
COMPOSITE = Descriptor("composite")
PACKED = Descriptor("packed")
PACKED_Z = Descriptor("packed", codec="deflate")
ROWS_Z = Descriptor("rows", codec="deflate")
SPARSE_Z = Descriptor("sparse", codec="deflate")


@dataclass(frozen=True)
class Task:
    family: str
    contract: Contract
    operator: str | None = None
    parts: tuple = ()


def random_controller(rng, count, inputs, outputs):
    rows = []
    for state in range(count):
        # The first column is a cycle, so all source states are reachable.
        row = [((state + 1) % count, rng.choice(outputs))]
        row.extend((rng.randrange(count), rng.choice(outputs)) for _ in inputs[1:])
        rows.append(tuple(row))
    return Contract(Machine(inputs, outputs, tuple(rows), rng.randrange(count)))


def make_task(family, seed, shared=None):
    rng = random.Random(f"exp006-source-v1:{family}:{seed}")
    if family == "event":
        inputs = tuple("abcdefgh")
        outputs = ("ack", "idle", "warning")
        count = rng.randrange(144, 225)
        prototypes = []
        for _ in range(12):
            default = (rng.randrange(count), "idle")
            row = [default] * len(inputs)
            row[rng.randrange(1, len(inputs))] = (rng.randrange(count), rng.choice(outputs))
            prototypes.append(tuple(row))
        leaders = (count + 1) // 2
        rows = []
        for state in range(leaders):
            defaults = rng.choice(prototypes)
            follower = min(state + leaders, count - 1)
            rows.append((((state + 1) % leaders, "ack"), *defaults[1:-1], (follower, "warning")))
        rows.extend(rng.choice(prototypes) for _ in range(count - leaders))
        return Task(family, Contract(Machine(inputs, outputs, tuple(rows), rng.randrange(count))))
    if family == "dense":
        return Task(family, random_controller(rng, rng.randrange(104, 193), tuple("abcdef"), tuple("0123")))
    if family == "product":
        bits = ("0", "1")
        operator = "xor" if int(seed) % 2 else "cascade"
        left = shared or random_controller(rng, rng.randrange(13, 19), bits, bits)
        right = random_controller(rng, rng.randrange(17, 25), bits, bits)
        return Task(family, full_product(operator, left.machine, right.machine), operator, (left, right))
    raise ValueError("Unknown task family")


def traces(contract, seed, split):
    table = contract.machine
    rng = random.Random(f"exp006-trace-v1:{seed}:{split}")
    jobs = []
    count = {"calibration": 64, "validation": 112, "cumulative": 40}[split]
    for index in range(count):
        length = 0 if index == 0 else rng.randrange(4, 25) if index % 3 else rng.randrange(32, 113)
        if split == "validation" and index % 2:
            trace = tuple(rng.choices(table.inputs, (6, *([1] * (len(table.inputs) - 1))), k=length))
        else:
            trace = tuple(rng.choice(table.inputs) for _ in range(length))
        state = None if index % 4 else rng.randrange(len(table.rows))
        jobs.append((trace, state))
    return jobs


def benchmark_seed(seed, split):
    return 10_000 + 23 * seed if split == "calibration" else 20_000 + 19 * seed


def expected(contract, jobs):
    machine = contract.machine
    results = []
    for trace, start in jobs:
        state = machine.initial if start is None else start
        output = []
        for symbol in trace:
            state, out = machine.rows[state][machine.inputs.index(symbol)]
            output.append(out)
        results.append((tuple(output), state))
    return results


def fingerprint(results):
    return digest(canonical_json(results))


def generic_order(task):
    first = [MAP, Descriptor("dense"), Descriptor("pairs"), PACKED_Z, Descriptor("columns")]
    return first + [REFERENCE, Descriptor("sparse"), PACKED, ROWS_Z, SPARSE_Z,
                    Descriptor("dense", "reverse"), Descriptor("map", codec="deflate"),
                    *([COMPOSITE, Descriptor("binary")] if task.parts else [])]


def joint_order(task, scenario):
    if scenario.storage * 3 < len(task.contract.serialize()):
        first = ([COMPOSITE] if task.parts else []) + [ROWS_Z, SPARSE_Z, PACKED_Z, Descriptor("map", codec="deflate"), PACKED]
    elif scenario.process_bytes <= 64 * 2**20:
        first = [PACKED, PACKED_Z, ROWS_Z, Descriptor("columns"), Descriptor("map", codec="deflate")]
    else:
        first = [MAP, Descriptor("pairs"), Descriptor("columns"), PACKED_Z, Descriptor("map", codec="deflate")]
    return list(dict.fromkeys(first + generic_order(task)))


def prepare(task, descriptor, blobs, part_keys):
    contracts = {item.key: item for item in (task.contract, *task.parts)}
    dependencies = []
    decomposition = None
    if descriptor.layout == "composite":
        for part in task.parts:
            key = part_keys.get(part.key)
            if key is None:
                blob = encode(part, PACKED_Z)
                key = digest(blob)
                blobs[key] = blob
            dependencies.append(key)
        decomposition = (task.operator, *dependencies)
    blob = encode(task.contract, descriptor, decomposition)
    key = digest(blob)
    blobs[key] = blob
    return key, contracts, tuple(dependencies)


def candidate(task, descriptor, blobs, retained=None, part_keys=None):
    before = perf_counter_ns()
    key, contracts, dependencies = prepare(task, descriptor, blobs, {} if part_keys is None else part_keys)
    generation = perf_counter_ns() - before
    reusable = {} if retained is None else {dep: retained[dep] for dep in dependencies if dep in retained}
    before = perf_counter_ns()
    executable, closure, checks = load_closure(key, blobs.__getitem__, contracts, reusable)
    admission = perf_counter_ns() - before
    members = tuple(dict.fromkeys((key, *dependencies)))
    row = {"key": key, "descriptor": asdict(descriptor), "contract": task.contract.key, "members": members,
           "generation_method": "bounded-declarative-lowering",
           "bytes": len(blobs[key]), "closure_bytes": sum(len(blobs[item]) for item in members),
           "generation_ns": generation, "admission_ns": admission, "checks": checks, "reused_dependencies": list(reusable)}
    return row, executable, {dep: closure[dep] for dep in dependencies}


@dataclass(frozen=True)
class Scenario:
    name: str
    storage: int
    process_bytes: int
    bandwidth_Bps: int
    one_way_ns: int
    requests: int
    starts: int
    edge: str
    origin: str


SCENARIOS = (
    Scenario("thin-frequent-restart", 2200, 80 * 2**20, 125_000, 400_000, 160, 4, "cache", "idle"),
    Scenario("thin-long-epoch", 2200, 80 * 2**20, 500_000, 800_000, 4096, 1, "cache", "idle"),
    Scenario("roomy-local", 131072, 96 * 2**20, 20_000_000, 90_000, 4096, 1, "idle", "cpu"),
    Scenario("short-low-latency", 131072, 96 * 2**20, 200_000, 25_000, 12, 3, "cpu", "idle"),
    Scenario("memory-limited-edge", 131072, 60 * 2**20, 20_000_000, 90_000, 4096, 1, "cache", "idle"),
)


def process_bytes(measured):
    snapshot = measured["memory"]["activated"]
    return snapshot.get("private_commit", snapshot["rss"])


def plan_cost(row, measured, scenario, node, split, rpc_bytes):
    if node == "edge":
        if exceeds_edge_budget(row, measured, scenario):
            return None
        wire = scenario.starts * row["closure_bytes"]
        transfer = scenario.starts * scenario.one_way_ns
    else:
        wire = scenario.requests * rpc_bytes
        transfer = scenario.requests * 2 * scenario.one_way_ns
    transfer += wire / scenario.bandwidth_Bps * 1e9
    # Assume a cold origin start once per epoch. The edge loses its local copy on each restart.
    starts = scenario.starts if node == "edge" else 1
    setup = starts * (measured["cold"]["read_ns"] + measured["cold"]["activate_ns"]
                      + sum(item["verification_ns"] for item in row["checks"].values()))
    compute = scenario.requests * measured[split]["wall_ns"]
    return {"node": node, "key": row["key"], "bytes": wire, "cold_ns": setup, "transfer_ns": transfer,
            "compute_ns": compute, "total_ns": setup + transfer + compute}


def exceeds_edge_budget(row, measured, scenario):
    peak = measured["memory"]["activated"]["peak_rss"]
    limits = []
    if row["closure_bytes"] > scenario.storage:
        limits.append("serialized-storage")
    if max(process_bytes(measured), peak) > scenario.process_bytes:
        limits.append("process-memory")
    return limits


def rpc_bytes(jobs, outputs):
    return sum(len(canonical_json(job)) + len(canonical_json(output))
               for job, output in zip(jobs, outputs, strict=True)) / len(jobs)


def placement(task, records, metrics, calibration_bytes, validation_bytes):
    results = {}
    for scenario in SCENARIOS:
        generic = generic_order(task)[:BUDGET]
        topo = joint_order(task, scenario)[:BUDGET]
        options = {}
        for label, order in (("sequential", generic), ("joint", topo), ("joint_same_pool", generic)):
            evaluated = [records[descriptor] for descriptor in order if descriptor in records]
            if label == "sequential":
                available = [min(evaluated, key=lambda row: metrics[row["key"]]["idle"]["calibration"]["wall_ns"])]
            else:
                available = evaluated
            plans, excluded = [], []
            for row, node in product(available, ("edge", "origin")):
                profile = scenario.edge if node == "edge" else scenario.origin
                measurement = metrics[row["key"]][profile]
                calibration = plan_cost(row, measurement, scenario, node, "calibration", calibration_bytes)
                if calibration is not None:
                    plans.append((calibration, row, measurement))
                else:
                    excluded.append({"key": row["key"], "node": node, "limits": exceeds_edge_budget(row, measurement, scenario)})
            selected, row, measurement = min(plans, key=lambda item: (item[0]["total_ns"], item[0]["key"]))
            actual = plan_cost(row, measurement, scenario, selected["node"], "validation", validation_bytes)
            search = sum(item["generation_ns"] + item["admission_ns"]
                         + sum(metrics[item["key"]][profile]["calibration"]["timed_wall_ns"]
                               for profile in dict.fromkeys(("idle", scenario.edge, scenario.origin)))
                         for item in evaluated)
            options[label] = {"queried": [asdict(item) for item in order], "evaluated": [item["key"] for item in evaluated],
                              "feasible": [item[0] for item in plans], "excluded": excluded, "selected_calibration": selected,
                              "held_out": actual, "search_ns": search,
                              "held_out_plus_search_ns": actual["total_ns"] + search}
        results[scenario.name] = options
    return results
