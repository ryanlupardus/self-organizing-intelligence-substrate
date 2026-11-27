"""Bounded offline tasks and synthesis entry points for Experiment 008."""

from dataclasses import replace
from itertools import permutations
from random import Random

from .computation import Program, dependencies, expand, node
from .invention_study import task
from .lifecycle import Demand
from .machine import Machine, digest
from .representation import Contract
from .synthesis import Library, discover, observations, projected_table, truth_body


SEEDS = (801, 809, 811, 821, 823, 827, 829, 839)
DEVELOPMENT = (773, 787)
REGIMES = ("mixed", "thin", "thin-flex", "shift")
HORIZONS = (12, 36, 72)
ARMS = ("never", "reset", "all", "complete", "threshold", "past", "forecast-exact", "forecast")
BUDGET = 850
FAMILIES = ("cascade", "masked", "latch", "scatter", "delta", "rare")


def problem(family, seed, variant):
    """Independent table recipes. Only cascade and masked consistently share the clock function."""
    if family == "teach":
        return task("clock", seed)
    rng = Random(f"008/reference/{seed}/{family}/{variant}")
    states = {"cascade": 128, "masked": 256, "latch": 64, "scatter": 48, "delta": 64, "rare": 16}[family]
    tag = rng.choice((1, 3, 7, 8, 15))
    mask = rng.choice((1, 3, 7, 8, 15))
    alphabet = tuple(f"x{i:02d}" for i in range(16))
    outputs = tuple(f"y{i:02d}" for i in range(16))
    initial = rng.randrange(states)

    def f(a, b):
        return (a ^ b) + b & 15

    rows = []
    for state in range(states):
        lo, hi = state & 15, state >> 4
        line = []
        for x in range(16):
            if family == "cascade":
                a = f(lo, x)
                target, out = a + 16 * ((x ^ f(hi, lo)) & 7), (a + tag + hi) & 15
            elif family == "masked":
                a = f(lo, x ^ mask)
                target, out = a + 16 * ((a + hi) & 15), (lo ^ hi ^ tag)
            elif family == "latch":
                target = ((lo + x) & 15) + 16 * ((hi ^ (x & 3)) & 3)
                out = (x if lo == tag else hi ^ lo)
            elif family == "delta":
                a = ((lo + x) & 15) ^ x
                target, out = a + 16 * (((lo ^ tag) + hi) & 3), (lo + (x ^ mask)) & 15
            elif family == "rare":
                target, out = f(x, lo) ^ tag, (lo | x) ^ mask
            else:
                target, out = rng.randrange(states), rng.randrange(16)
            line.append((target, outputs[out]))
        rows.append(line)
    return Contract(Machine(alphabet, outputs, rows, initial))


def schedule(seed, regime, length=72):
    regime = "thin" if regime == "thin-flex" else regime
    rng = Random(f"008/order/{seed}/{regime}")
    result = []
    for i in range(length):
        if i == 0:
            result.append(("teach", 0))
            continue
        if i in (10, 63):
            family = "rare"
        else:
            if i < 24 or i >= 54:
                populations = ("cascade", "masked", "latch", "scatter", "cascade", "masked")
            elif regime == "shift":
                populations = ("delta", "delta", "scatter", "latch", "masked")
            else:
                populations = ("delta", "latch", "cascade", "masked", "scatter")
            family = rng.choice(populations)
        # Exact repetition is intentional and tracked. Variants 4–6 arrive after the shift.
        active = (0, 1, 2, 3) if i < 36 else (0, 2, 4, 5, 6)
        variant = rng.choice(active) if family in ("masked", "cascade") else rng.choice(active[:3])
        result.append((family, variant))
    return result


def workload(seed, regime, i):
    regime = "thin" if regime == "thin-flex" else regime
    rng = Random(f"008/realized/{seed}/{regime}/{i}")
    thin = regime == "thin" or (regime == "shift" and (i < 20 or i >= 61))
    if thin:
        actual = Demand(rng.choice((4, 12, 32)), rng.choice((4, 8, 12)), rng.choice((8, 16, 24)), 4_000,
                        9_000_000, rng.choice((1600, 32768)), rng.choice((48, 72)) * 2**20)
        nominal = Demand(16, 8, 16, 4000, 9_000_000, actual.storage, actual.memory)
    else:
        actual = Demand(rng.choice((48, 256, 2048)), rng.choice((1, 2, 4)), rng.choice((1, 2, 4)), 2_000_000,
                        350_000, 32768, 72 * 2**20)
        nominal = Demand(256, 2, 2, 2_000_000, 350_000, actual.storage, actual.memory)
    # Some forecasts underestimate or overestimate demand, with a persistent lag at the change point.
    if rng.randrange(5) == 0:
        nominal = replace(nominal, copies=max(1, nominal.copies // 4), requests=nominal.requests * 8)
    if regime == "shift" and 20 <= i < 26:
        nominal = replace(nominal, copies=16, requests=16, bandwidth=4000)
    if regime == "shift" and 61 <= i < 66:
        nominal = replace(nominal, copies=2, requests=256, bandwidth=2_000_000)
    return nominal, actual


def expand_root(program, inventory):
    available = {key: value.component for key, value in inventory.entries.items()}
    return Program(program.contract_key, tuple(expand(field, available) for field in program.fields))


def _fitted(points, targets, inventory, parametric):
    """Test exact component instances against observable fields only, with a fixed bounded cap."""
    out = []
    probes = 0
    for target in targets:
        hint = None
        support = projected_table(points, target)[1]
        if len(support) == 2:
            first = {}
            for point, value in zip(points, target):
                first.setdefault(tuple(point[i] for i in support), value)
            if len(first) == 256:
                samples = tuple(first.items())
                for key, value in list(inventory.entries.items())[:6]:
                    if value.component.arity != 2:
                        continue
                    masks = (0, *range(1, 16)) if parametric else (0,)
                    for reverse, mask in ((r, k) for k in masks for r in (False, True)):
                        probes += 1
                        order = support[::-1] if reverse else support
                        if all(value.truth[(b if reverse else a) * 16 + ((a if reverse else b) ^ mask)] == y
                               for (a, b), y in samples):
                            right = ("arg", order[1])
                            if mask:
                                right = node("xor", right, ("lit", mask))
                            hint = ("call", key, ("arg", order[0]), right)
                            break
                    if hint:
                        break
        out.append(hint)
    return tuple(out), probes


def synthesize(contract, inventory, parametric, budget, fit_only=False):
    # All engines receive complete logical observations and use the same enumeration cap.
    lib = Library()
    lib.entries = {key: {"component": entry.component} for key, entry in inventory.entries.items()}
    points, targets = observations(contract)
    hints, probes = _fitted(points, targets, inventory, parametric) if lib.entries else ((None,) * 3, 0)
    if fit_only and not any(hints):
        return None, {"queries": 0, "fit_probes": probes, "fits": 0, "limited": True}
    program, data = discover(contract, lib, budget=budget, use_macros=True)
    fields = tuple(hint or field for hint, field in zip(hints, program.fields))
    return Program(contract.key, fields), {"queries": sum(f["queries"] for f in data["fields"]),
                                           "fit_probes": probes, "fits": sum(h is not None for h in hints),
                                           "limited": fit_only,
                                           "dependencies": list(dependencies(fields))}


def verified_candidates(program, inventory, contract):
    from .synthesis import extraction

    points, _ = observations(contract)
    lib = Library()
    lib.entries = {key: {"component": entry.component} for key, entry in inventory.entries.items()}
    candidates, rejected = extraction(points, program, lib)
    return [(item, truth_body(item.expression, item.arity)) for item in candidates[:4]], rejected


