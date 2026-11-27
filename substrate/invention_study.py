"""Predeclared task splits and resource profiles for the compositional study."""

from dataclasses import dataclass
from random import Random

from .machine import Machine
from .representation import Contract, Descriptor


SEEDS = (701, 709, 719, 727, 733, 739, 743, 751)
DEVELOPMENT = 587
VALIDATION = 593
TRAINING = ("clock",)
VALIDATION_FAMILIES = ("gate", "shuffle")
HELD_OUT = ("counter", "relay", "branch", "checksum", "noise")
ARMS = ("reset", "solutions", "ordering", "components", "joint-reset", "joint-components")
CONVENTIONAL = {
    "indexed": Descriptor("dense"),
    "packed": Descriptor("packed", codec="deflate"),
    "compressed-table": Descriptor("reference", codec="deflate"),
    "compressed-columns": Descriptor("columns", codec="deflate"),
    "compressed-state-map": Descriptor("map", codec="deflate"),
    "compressed-rows": Descriptor("rows", codec="deflate"),
    "compressed-sparse": Descriptor("sparse", codec="deflate"),
    "compressed-dense": Descriptor("dense", codec="deflate"),
}


@dataclass(frozen=True)
class Environment:
    name: str
    storage_bytes: int
    memory_bytes: int
    bandwidth_Bps: int
    latency_ns: int
    requests: int
    starts: int
    edge: str

    @property
    def profile(self):
        transfer_ms = self.starts * self.storage_bytes / self.bandwidth_Bps * 1000
        return "compact" if self.storage_bytes < 2048 or transfer_ms > 10 else "compute"


ENVIRONMENTS = (
    Environment("thin", 1150, 70 * 2**20, 125_000, 250_000, 2048, 2, "cpu"),
    Environment("compute", 32768, 60 * 2**20, 12_000_000, 12_000, 3072, 1, "idle"),
    Environment("short", 32768, 70 * 2**20, 12_000_000, 12_000, 12, 1, "cpu"),
)
SIZES = {"clock": 16, "gate": 32, "shuffle": 64, "counter": 48, "relay": 256,
         "branch": 16, "checksum": 128, "noise": 32}


def task(family, seed):
    """Reference generators are separate from synthesis and supply no decomposition."""
    states = SIZES[family]
    rng = Random((seed << 8) + list(SIZES).index(family))
    initial = rng.randrange(states)
    mask = rng.choice((1, 3, 7, 8, 15))
    inputs = tuple(f"i{i:02d}" for i in range(16))
    outputs = tuple(f"o{i:02d}" for i in range(16))

    def f(left, right):
        return ((left ^ right) + right) % 16

    def rot(n):
        return (2 * n) % 16 + n // 8

    def transition(state, x):
        a, h = state % 16, state // 16
        b = f(a, x)
        if family == "clock":
            return b, ((a + x) & mask)
        if family == "gate":
            return (b ^ h) + 16 * (x & 1), a | x
        if family == "shuffle":
            return rot(b) + 16 * (b & 3), (a + h) % 16
        if family == "counter":
            return (b ^ (h & mask)) + 16 * h, (b + h) % 16
        if family == "relay":
            return ((b + mask) % 16) + 16 * (f(h, a) ^ x), f(b, h)
        if family == "branch":
            return (b ^ mask), (x if a == mask else rot(b))
        if family == "checksum":
            return ((b ^ mask) + 16 * ((b ^ h) & 7)), f(x, a) ^ h
        return rng.randrange(states), rng.randrange(16)

    rows = []
    for state in range(states):
        row = []
        for x in range(16):
            next_state, out = transition(state, x)
            row.append((next_state, outputs[out]))
        rows.append(row)
    return Contract(Machine(inputs, outputs, rows, initial))


def jobs(contract, seed, calibration):
    rng = Random(seed * 1031 + (947 if calibration else 613))
    alphabet = contract.machine.inputs
    result = []
    for i in range(48 if calibration else 64):
        lengths = (0, 1, 5, 12, 28)
        length = lengths[i % len(lengths)] if i < len(lengths) else rng.randrange(5, 40)
        source = alphabet if not i % 3 else alphabet[:6]
        start = None if i % 2 else rng.randrange(len(contract.machine.rows))
        result.append((tuple(rng.choice(source) for _ in range(length)), start))
    return result
