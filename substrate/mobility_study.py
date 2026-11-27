"""Prospective workloads and timed executable portfolios for SOIS-009."""

from dataclasses import asdict, dataclass, replace
from random import Random
from statistics import median
from time import perf_counter_ns, process_time_ns

from .computation import require
from .invention_study import CONVENTIONAL, jobs
from .lifecycle import Cost
from .machine import Machine
from .measurement_host import memory
from .mobility import Admission, Artifact, Link, Resources, RUNTIME_BYTES, Work, activate, decode_wire
from .representation import Contract, encode
from .representation_study import expected, fingerprint
from .synthesis import Library, discover, factored

SEEDS = (907, 911, 919, 929, 937, 947)
DEV = (883,)
REGIMES = ("rpc", "bulk", "shift")
HORIZONS = (12, 36, 72, 144)
FAMILIES = ("relay-grid", "branch-counter", "shuffle-stack", "feedback-ring")
DEVELOPMENT = ("pilot-mux", "pilot-random")
PROFILES = ("compact", "compute")
BUDGET = 420
PAD = ((0, 0), (64, 48), (256, 256), (1024, 384))


@dataclass(frozen=True)
class Case:
    task: tuple
    hint: Work
    actual: Work
    public: Link
    link: Link
    resources: Resources
    context: str
    pad: int
    tenure: int


def contract_for(key):
    seed, family, variant = key
    rng = Random(f"009/source/{seed}/{family}/{variant}")
    states = {"relay-grid": 128, "branch-counter": 80, "shuffle-stack": 112, "feedback-ring": 192,
              "pilot-mux": 96, "pilot-random": 48, "reserve": 16}[family]
    high_states = states // 16
    salt = rng.randrange(16)
    inputs, outputs = tuple(f"u{i:x}" for i in range(16)), tuple(f"v{i:x}" for i in range(16))

    def edge(state, x):
        hi, lo = divmod(state, 16)
        if family == "relay-grid":
            a = ((lo ^ x) + x) & 15
            return 16 * ((hi ^ (x & 7)) & 7) + a, a ^ salt
        if family == "branch-counter":
            return 16 * ((hi + (x == lo)) % 5) + ((lo + x + salt) & 15), x if hi & 1 else (lo ^ salt)
        if family in ("shuffle-stack", "pilot-random"):
            return rng.randrange(states), rng.randrange(16)
        if family == "feedback-ring":
            a = (lo + (hi ^ x)) & 15
            return 16 * ((hi + ((a ^ x) & 3)) % high_states) + a, (a ^ x ^ salt)
        if family == "pilot-mux":
            return 16 * ((hi + x) % high_states) + ((lo ^ x) | (salt & 7)), (x if hi >= 3 else salt)
        return ((lo + x) & 15), (lo ^ salt)

    rows = [[(target, outputs[output]) for target, output in (edge(state, x) for x in range(16))]
            for state in range(states)]
    return Contract(Machine(inputs, outputs, rows, rng.randrange(states)))


def task_keys(seed, held):
    families = FAMILIES if held else DEVELOPMENT
    return [(seed, family, v) for family in families for v in range(3)] + [(seed, "reserve", 0)]


def stream(seed, regime, length, held):
    family_pool = FAMILIES if held else DEVELOPMENT
    rng = Random(f"009/events/{seed}/{regime}")
    for i in range(length):
        stage = i // 24
        mode = regime if regime != "shift" else ("rpc", "bulk", "queue", "rpc", "bulk", "queue")[stage % 6]
        up = not (regime == "shift" and i % 24 in (7, 8, 16)) and not (regime != "shift" and i % 48 == 22)
        hidden = not up and i % 2 == 0
        turn = []
        phase = stage % len(family_pool)
        for node in range(2):
            family = family_pool[(phase + node + (rng.randrange(3) == 0)) % len(family_pool)]
            if regime == "bulk" and i % 24 < 12 and i % 5 != 0 and held:
                family = "relay-grid"
            if i % 24 in (7, 21):
                family = "reserve"
            variant = 0 if family == "reserve" else ((i // 5 + node + phase) % 3 if rng.randrange(4) else rng.randrange(3))
            if mode == "rpc":
                bw, rtt, queue, contention = (4_000_000, 220_000, 100_000, 350_000)
                requests, padding = rng.choice((4, 12, 24, 96)), rng.choice((0, 0, 1))
                hint = 16 if i % 3 else 64
            elif mode == "bulk":
                bw, rtt, queue, contention = (4_000, 9_000_000, 2_600_000, 12_000_000)
                requests, padding = rng.choice((48, 96, 256, 768)), rng.choice((1, 2, 3))
                hint = 128 if i % 3 else 384
            else:
                bw, rtt, queue, contention = (175_000, 4_500_000, 3_500_000, 50_000_000)
                requests, padding = rng.choice((32, 64, 128, 384)), rng.choice((0, 1, 2))
                hint = 96 if i % 3 else 288
            # Node-specific observations under the same shared origin contention domain.
            if node:
                bw = bw * 3 // 4
                rtt = rtt * 5 // 4
            repair = 70_000_000 + rng.randrange(8) * 25_000_000 if not up else 0
            link = Link(bw, rtt, queue, contention, up, repair)
            bandwidth_error = i % 24 in (0, 1, 2) and regime == "shift"
            public = replace(link, bandwidth=bw * 3 if bandwidth_error else bw, up=up or hidden, repair_ns=0)
            pad_in, pad_out = PAD[padding]
            starts = rng.choice((1, 1, 2, 3, 5))
            resources = Resources((50_000, 6500, 2500, 1200)[(i // 8 + node + phase) % 4],
                                  RUNTIME_BYTES + (512_000, 160_000, 84_000, 44_000)[(i // 12 + node) % 4],
                                  (70, 100, 230, 420)[(i // 12 + node + phase) % 4])
            errors = (1, 1, 1, 2, 0.5)[rng.randrange(5)]
            # The hint describes payload size, including explicit application envelope padding.
            work, quote = Work(requests, 24 + pad_in, 24 + pad_out, starts), Work(
                max(1, int(hint * errors)), 24 + pad_in, 24 + pad_out, 2)
            tenure = 3 if i % 4 != 0 else 1
            turn.append(Case((seed, family, variant), quote, work, public, link, resources, mode, padding, tenure))
        yield turn


def sample(contract, seed, phase):
    return jobs(contract, seed, phase == "calibration")


def measure_runtime(contract, blob, kind, seed):
    trace = sample(contract, seed, "calibration")
    truth = expected(contract, trace)
    cold = Cost()
    compiled = None
    for _ in range(4):
        compiled = cold.measure("load", activate, contract, blob, kind)
    require([compiled(*item) for item in trace] == truth, "Calibration counterexample")
    batches = []
    for _ in range(3):
        start, cpu = perf_counter_ns(), process_time_ns()
        for _ in range(8):
            require([compiled(*item) for item in trace] == truth, "Service counterexample")
        batches.append(((perf_counter_ns() - start) // (len(trace) * 8),
                        (process_time_ns() - cpu) // (len(trace) * 8)))
    validation = sample(contract, seed + 40_009, "holdout")
    valid = expected(contract, validation)
    require([compiled(*item) for item in validation] == valid, "Held-out execution counterexample")
    return {"activation": cold.wall["load"] // 4, "activation_cpu": cold.cpu["load"] // 4,
            "rate_samples": batches, "calibration_requests": 24 * len(trace),
            "heldout_requests": len(validation), "trace": fingerprint(valid)}


def install_measurement(contract, blob, wire, key, kind):
    gate, clock = Admission(), Cost()
    proof = None
    for _ in range(3):
        decoded, proof, hit = clock.measure("exact", gate.prove, contract, wire, key, kind, False)
        require(decoded == blob and not hit, "Fresh destination checks differed")
    for _ in range(8):
        decoded, cached, hit = clock.measure("cache", gate.prove, contract, wire, key, kind)
        require(hit and proof == cached and decoded == blob, "Local trust-cache mismatch")
    gate.invalidate()
    _, _, hit = gate.prove(contract, wire, key, kind)
    require(not hit, "Invalidated proof reused")
    return {"proof": proof, "exact": clock.wall["exact"] // 3, "exact_cpu": clock.cpu["exact"] // 3,
            "cache": clock.wall["cache"] // 8, "cache_cpu": clock.cpu["cache"] // 8}


def plan_profile(case):
    return "compact" if case.public.bandwidth <= 250_000 else "compute"


def generate_candidates(contract, wire_encode):
    layouts = [(name, encode(contract, kind)) for name, kind in CONVENTIONAL.items()]
    candidates = {"indexed": ("layout", layouts[0][1]),
                  "compact-control": ("layout", min(layouts, key=lambda p: (len(wire_encode(p[1])), p[0]))[1]),
                  "projected": ("ir", factored(contract).serialize())}
    return candidates


def build_portfolio(task, wire_encode, store):
    seed = task[0] + task[2] * 13
    contract = contract_for(task)
    contract_key = store(contract.serialize())
    source, disposables = {}, {}
    conventional = generate_candidates(contract, wire_encode)
    for label, (kind, blob) in conventional.items():
        wire = wire_encode(blob)
        key = store(blob)
        _, proof, _ = Admission(0).prove(contract, wire, key, kind)
        disposables[label] = (key, blob, wire, kind)
        source[label] = {"proof": proof}
    for profile in PROFILES:
        clock = Cost()
        program, attempt = clock.measure("enumeration", discover, contract, Library(), profile, BUDGET, False)
        blob = clock.measure("encoding", program.serialize)
        wire = clock.measure("encoding", wire_encode, blob)
        key = store(blob)
        _, proof, _ = clock.measure("origin_verification", Admission(0).prove, contract, wire, key, "ir")
        disposables[profile] = (key, blob, wire, "ir")
        attempt.pop("elapsed_ns")
        source[profile] = {"proof": proof, "discovery_wall": clock.wall, "discovery_cpu": clock.cpu,
                           "attempt": attempt}
    order = list(disposables)
    Random(f"009/timing/{task}").shuffle(order)
    timings = {}
    for label in order:
        key, blob, wire, kind = disposables[label]
        if key not in timings:
            timings[key] = [install_measurement(contract, blob, wire, key, kind),
                            measure_runtime(contract, blob, kind, seed)]
        verification, runtime = timings[key]
        elapsed = sum(source[label].get("discovery_wall", {}).values())
        artifact = Artifact(key, kind, len(wire), len(blob), verification["exact"], runtime["activation"],
                            int(median(p[0] for p in runtime["rate_samples"])),
                            int(median(p[1] for p in runtime["rate_samples"])), elapsed,
                            verification["exact_cpu"], runtime["activation_cpu"])
        source[label].update({"artifact": asdict(artifact), "destination": verification, "runtime": runtime})
    return {"task": task, "contract": contract_key, "order": order, "candidates": source, "process": memory()}


def check_portfolio(task, row, read, wire_encode):
    contract = contract_for(task)
    require(read(row["contract"]) == contract.serialize() and contract.key == row["contract"], "Contract differs")
    conventional = generate_candidates(contract, wire_encode)
    seed = task[0] + task[2] * 13
    validation = sample(contract, seed + 40_009, "holdout")
    truth = expected(contract, validation)
    count = 0
    for label, data in row["candidates"].items():
        a = Artifact(**data["artifact"])
        blob = read(a.key)
        if label in conventional:
            require(conventional[label] == (a.kind, blob), "Conventional representation differs")
        else:
            program, metrics = discover(contract, Library(), label, BUDGET, False)
            metrics.pop("elapsed_ns")
            require(program.serialize() == blob and metrics == data["attempt"], "Synthesis replay differs")
        wire = wire_encode(blob)
        require((len(wire), len(blob)) == (a.wire, a.expanded), "Resource sizes differ")
        _, proof, _ = Admission(0).prove(contract, wire, a.key, a.kind)
        require(proof == data["proof"] == data["destination"]["proof"], "Exact proof differs")
        run = activate(contract, decode_wire(wire, a.key), a.kind)
        require([run(*job) for job in validation] == truth and fingerprint(truth) == data["runtime"]["trace"],
                "Held-out trace differs")
        count += 1
    return count
