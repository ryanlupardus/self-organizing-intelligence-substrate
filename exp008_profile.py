"""Read-only Experiment 007 baseline reproduction and exclusive-time profile."""

from collections import Counter
import cProfile
import inspect
from pathlib import Path
import pstats
from random import Random
import tempfile
from time import perf_counter_ns

import exp006
import exp007
import exp007_cpu
from substrate.invention_study import HELD_OUT, SEEDS, task
from substrate.machine import canonical_json, digest
from substrate.synthesis import Library, Lanes, solve_field


def history():
    paths = (*exp007.ROOT.glob("EXP007_*.md"), *(exp007.ROOT / p for p in exp007.SOURCES),
             exp007.ROOT / "exp007_cpu.py", *(exp007.ROOT / "exp007-evidence").rglob("*"))
    entries = {p.relative_to(exp007.ROOT).as_posix(): digest(p.read_bytes()) for p in paths if p.is_file()}
    return {**exp007.history(), "exp007_files": len(entries), "exp007_snapshot": digest(canonical_json(entries))}


def baseline():
    root = exp007.ROOT / "exp007-evidence"
    primary, cpu = root / "held-out-001", root / "cpu-001"
    _, blocks = exp007_cpu._inputs(primary)
    archive = exp006.read(primary / "summary.json")
    relay = []
    for block in blocks:
        t = next(t for t in block["trials"] if t["family"] == "relay")
        a, b = exp007._compact_winner(t, "components"), exp007._strong_control(t)
        relay.append([(t["artifacts"][key]["wire_bytes"], t["measurements"][key]["idle"]["cold_ns"])
                      for key in (a, b)])
    out = {"history": history(), "archive": archive, "cpu": exp006.read(cpu / "summary.json"),
           "relay_recomputed": {metric: exp006.paired([a[i] for a, _ in relay], [b[i] for _, b in relay])
                                for i, metric in enumerate(("wire", "activation"))},
           "discovery_recomputed": {}}
    for metric, function in (("evaluations", lambda row: exp007._search_count(row, "queries")),
                             ("elapsed", lambda row: row["elapsed_ns"]),
                             ("verification", lambda row: row["verification_ns"]),
                             ("retention", lambda row: row["retention_ns"])):
        pair = [[sum(function(t["arms"][arm]) for t in b["trials"] if t["family"] in HELD_OUT)
                 for b in blocks] for arm in ("components", "reset")]
        out["discovery_recomputed"][metric] = {"totals": list(map(sum, pair)), "paired": exp006.paired(*pair)
                                                if all(pair[1]) else None}
    return out


def _category(stack, name):
    if any(n in stack for n in ("_object", "_wire")):
        return "artifact persistence and wire encoding"
    if "novelty" in stack:
        return "novelty scan"
    if "fetch" in stack or name in ("dependencies", "expand", "substitute", "inline_program"):
        return "dependency lookup and expansion"
    if any(n in stack for n in ("canonical_json", "serialize", "digest", "_decode", "dumps", "loads")):
        return "canonicalization and hashing"
    if "verify_component" in stack:
        return "equivalence of components"
    if "verify_program" in stack:
        return "equivalence of roots and preparation"
    if "admit" in stack:
        return "library indexing and semantic deduplication"
    if "extraction" in stack or "_measure_component" in stack or "truth_body" in stack:
        return "extraction, truth preparation and retained component measurement"
    if "projected_table" in stack or "observations" in stack:
        return "observation and projection"
    if "solve_field" in stack:
        if any(n in stack for n in ("apply", "calculate", "pack", "literal")) or name == "add":
            return "candidate evaluation"
        if any(n in stack for n in ("_proposals", "_offer_macro", "<genexpr>", "node")):
            return "candidate generation"
        return "evaluation bookkeeping and search loop"
    return "orchestration and other"


def _exclusive(profile):
    def walk(entry, parents):
        name = entry.code if isinstance(entry.code, str) else entry.code.co_name
        stack = (*parents, name)
        totals[_category(stack, name)] += entry.inlinetime
        for child in entry.calls or ():
            found = entries.get(child.code)
            if found and child.code not in active and found.totaltime:
                active.add(child.code)
                before = totals.copy()
                walk(found, stack)
                scale = child.totaltime / found.totaltime
                for k in totals:
                    totals[k] = before[k] + (totals[k] - before[k]) * scale
                active.remove(child.code)
    # Caller aggregates are mixed when the same function has multiple calling contexts.
    entries = {e.code: e for e in profile.getstats()}
    totals, active = Counter(), set()
    entry = next(e for c, e in entries.items() if getattr(c, "co_name", "") == "next_search")
    walk(entry, ())
    return dict(totals)


def profile():
    cases = []
    seeds = SEEDS[::2]
    with tempfile.TemporaryDirectory(prefix="exp008-profile-", dir=exp007.ROOT) as tmp:
        for seed in seeds:
            for family in HELD_OUT:
                order = ["components", "reset"]
                Random(f"profile/{seed}/{family}").shuffle(order)
                contract = task(family, seed)
                for arm in order:
                    root = Path(tmp) / f"{seed}-{family}-{arm}"
                    root.mkdir()
                    (root / "objects").mkdir()
                    state = Library()
                    exp007.next_search(root, task("clock", seed), state, arm, "generic", 3200)
                    # The original cumulative library sees the same previous task families.
                    for previous in HELD_OUT[:HELD_OUT.index(family)]:
                        exp007.next_search(root, task(previous, seed), state, arm, "generic", 3200)
                    p = cProfile.Profile()
                    row, _ = p.runcall(exp007.next_search, root, contract, state, arm, "generic", 3200)
                    stats = pstats.Stats(p).stats
                    top = [{"call": f"{Path(k[0]).name}:{k[1]}:{k[2]}", "calls": v[1],
                            "exclusive_s": v[2], "inclusive_s": v[3]}
                           for k, v in sorted(stats.items(), key=lambda pair: -pair[1][2])[:24]]
                    cases.append({"seed": seed, "family": family, "arm": arm, "top": top,
                                  "categories_profiled_s": _exclusive(p), "elapsed_ns": row["elapsed_ns"],
                                  "lookup_ns": row["lookup_ns"], "library_count": row["library_count"]})
    return cases


if __name__ == "__main__":
    import sys
    data = profile() if sys.argv[1] == "profile" else baseline()
    exp006.write(Path(sys.argv[2]), data)

