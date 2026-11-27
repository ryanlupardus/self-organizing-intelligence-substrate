"""Prospective family-held-out lifecycle check using the unchanged policy suite."""

from collections import defaultdict
from pathlib import Path
from random import Random
import sys
from unittest.mock import patch

import exp006
import exp008
from substrate.lifecycle_study import problem, workload
from substrate.machine import Machine, canonical_json, digest
from substrate.measurement_host import affinity, set_affinity
from substrate.representation import Contract


SEEDS = (853, 857, 859, 863)
REGIMES = ("thin", "thin-flex")
FAMILIES = ("fanout", "rotor", "selector", "scramble")
LENGTH = 14


def new_problem(family, seed, variant):
    if family == "teach":
        return problem(family, seed, variant)
    states = {"fanout": 96, "rotor": 192, "selector": 112, "scramble": 80}[family]
    rng = Random(f"008/independent/{seed}/{family}/{variant}")
    mask = rng.randrange(1, 16)
    x_symbols = tuple(f"a{i:02d}" for i in range(16))
    y_symbols = tuple(f"b{i:02d}" for i in range(16))

    def f(a, b):
        return ((a ^ b) + b) % 16

    def edge(state, symbol):
        h, a = divmod(state, 16)
        if family == "fanout":
            low, shared = f(symbol, a), f(a, symbol)
            high = (h + (shared & 1)) % 6
            return 16 * high + low, shared ^ h
        if family == "rotor":
            low = f(a, symbol ^ mask)
            high = (h ^ (low & 7)) % 12
            return 16 * high + low, (f(symbol, h) + a) % 16
        if family == "selector":
            low = (a + (symbol if h < 3 else mask)) % 16
            return 16 * ((h + symbol) % 7) + low, (a | mask) ^ symbol
        return rng.randrange(states), rng.randrange(16)

    rows = [[(target, y_symbols[out]) for target, out in (edge(state, x) for x in range(16))]
            for state in range(states)]
    return Contract(Machine(x_symbols, y_symbols, rows, rng.randrange(states)))


def new_schedule(seed, regime, length):
    rng = Random(f"008/independent-order/{seed}")
    rows = [(family, variant) for family in FAMILIES for variant in (0, 1, 2)]
    rng.shuffle(rows)
    return [("teach", 0), *(rows + [("selector", 0)])[:length - 1]]


def run(root):
    root.mkdir()
    (root / "objects").mkdir()
    set_affinity([affinity()[-1]])
    results = []
    with patch.multiple(exp008, problem=new_problem, schedule=new_schedule):
        for seed in SEEDS:
            shared = {}
            for regime in REGIMES:
                block = exp008.run_block(root, seed, regime, LENGTH, shared)
                exp006.write(root / f"{seed}-{regime}.json.gz", block)
                results.append(block)
                print(f"Independent families {seed}/{regime}", flush=True)
    exp006.write(root / "summary.json", exp008.summarize(results))
    exp006.write(root / "component-ledger.json.gz", exp008.component_ledger(results))
    exp006.write(root / "environment.json", {"seeds": SEEDS, "families": FAMILIES, "regimes": REGIMES,
                                           "length": LENGTH, "source": digest(Path(__file__).read_bytes()),
                                           "benchmark_source": {name: digest((exp008.ROOT / name).read_bytes())
                                                                for name in exp008.SOURCES}})
    exp006.write(root / "manifest.json", exp006.directory_manifest(root))


def audit(root):
    expect = exp006.read(root / "manifest.json")
    assert exp006.directory_manifest(root) == expect
    env = exp006.read(root / "environment.json")
    assert env["source"] == digest(Path(__file__).read_bytes())
    assert all(digest((exp008.ROOT / name).read_bytes()) == value for name, value in env["benchmark_source"].items())
    results = []
    with patch.multiple(exp008, problem=new_problem, schedule=new_schedule):
        for seed in SEEDS:
            for regime in REGIMES:
                block = exp006.read(root / f"{seed}-{regime}.json.gz")
                results.append(block)
                print(f"Independent-family proof checks {seed}/{regime} {exp008.audit_episode(root, block)}", flush=True)
    assert exp008.summarize(results) == exp006.read(root / "summary.json")
    assert exp008.component_ledger(results) == exp006.read(root / "component-ledger.json.gz")
    print(f"Verified {len(expect)} independent-family evidence files", flush=True)


if __name__ == "__main__":
    action = run if sys.argv[1] == "run" else audit
    action(Path(sys.argv[2]))

