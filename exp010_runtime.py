"""Paired physical timing for linked and conventional SOIS-010 executables."""

import argparse
from pathlib import Path
from random import Random
from time import perf_counter_ns, process_time_ns

import exp006
import exp008
from substrate import bounded_ir as ir
from substrate.bounded_contracts import Contract, unpack_leaf
from substrate.bounded_native import conventional
from substrate.bounded_search import Problem
from substrate.bounded_study import SEEDS, activate, admit
from substrate.computation import require
from substrate.machine import canonical_json, digest
from substrate.measurement_host import affinity, host_info, memory, set_affinity
from exp007 import _wire

ARMS = ("linked", "inline", "native", "indexed")
TRACE_LENGTH = 2048


def fixtures(study):
    roots, leaves = {}, {}
    for s in SEEDS:
        for row in exp006.read(study / f"episodes-{s}.json.gz"):
            structural = row["arms"]["structural"]
            if not structural["dependencies"] or structural["solution"] in roots:
                continue
            contract = Contract(*row["case"]["task"])
            key = structural["solution"]
            deps = tuple(structural["dependencies"])
            require(len(deps) == 1, "Unexpected matched dependency dimensions")
            if deps[0] not in leaves:
                leaf_round_trip = [p for p in (study / "objects").iterdir()
                                   if p.stat().st_size <= 512 and _has_leaf(p, deps[0])]
                require(len(leaf_round_trip) == 1, "No unique sealed leaf artifact")
                leaves[deps[0]] = unpack_leaf(leaf_round_trip[0].read_bytes())
            dep = {deps[0]: leaves[deps[0]]}
            body = ir.read(leaves[deps[0]].blob)["body"]
            problem = Problem(contract.key, contract.family, contract.layout, ())
            archives = {"linked": exp008.read_object(study, key),
                        "inline": problem.root(body), **conventional(contract)}
            roots[key] = contract, archives, dep
    require(len(roots) == 12, "Expected twelve distinct linked held-out roots")
    return [roots[key] for key in sorted(roots)]


def _has_leaf(path, key):
    try:
        return digest(unpack_leaf(path.read_bytes()).blob) == key
    except ValueError:
        return False


def trials(root, seed, timing=True):
    rng = Random(seed ^ 0x606A2)
    tasks = list(root)
    rng.shuffle(tasks)
    result = []
    for contract, records, deps in tasks:
        trace = rng.choices(list(contract.points()), k=TRACE_LENGTH)
        truth = tuple(contract.reference(*p) for p in trace)
        order = list(ARMS)
        rng.shuffle(order)
        samples = {}
        for mode in order:
            dependencies = deps if mode == "linked" else {}
            blob = records[mode]
            execute = activate(contract, blob, dependencies)
            if timing:
                start, cpu = perf_counter_ns(), process_time_ns()
            outputs = tuple(execute(*p) for p in trace)
            if timing:
                clocks = {"wall_ns": perf_counter_ns() - start, "cpu_ns": process_time_ns() - cpu}
            else:
                clocks = {}
            require(outputs == truth, "Matched physical service failed")
            samples[mode] = {"artifact": digest(blob), "service": digest(canonical_json(outputs)),
                             **clocks}
        result.append({"task": contract.identifier, "order": order, "requests": TRACE_LENGTH,
                       "trace": digest(canonical_json(trace)), "variants": samples})
    return result


def summarize(blocks):
    output = {}
    for family in ("record", "stream", "both"):
        group = [[r for r in block if family == "both" or r["task"][0] == family] for block in blocks]
        totals = {arm: {metric: [sum(r["variants"][arm][metric] for r in rows) for rows in group]
                        for metric in ("wall_ns", "cpu_ns")} for arm in ARMS}
        requests = len(group[0]) * TRACE_LENGTH
        output[family] = {"requests_per_arm": requests * len(group),
                          "timings_ns_per_request": {arm: {k: [v / requests for v in values] for k, values in row.items()}
                                                     for arm, row in totals.items()},
                          "paired": {arm: {metric: exp006.paired([v / requests for v in values],
                                                                 [v / requests for v in totals[arm][metric]])
                                           for metric, values in totals["linked"].items()} for arm in ARMS[1:]}}
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run", "verify"))
    parser.add_argument("root", type=Path)
    parser.add_argument("study", type=Path)
    args = parser.parse_args()
    root, study = args.root, args.study
    catalog = fixtures(study)
    source = digest(Path(__file__).read_bytes())
    upstream = digest((study / "manifest.json").read_bytes())
    if args.command == "run":
        root.mkdir()
        host = host_info()
        set_affinity([affinity()[0]])
        blocks = [trials(catalog, seed) for seed in SEEDS]
        exp006.write(root / "blocks.json.gz", blocks)
        exp006.write(root / "summary.json", summarize(blocks))
        exp006.write(root / "environment.json", {"host": host, "memory": memory(),
                                                  "source": source, "upstream": upstream})
        exp006.write(root / "manifest.json", exp006.directory_manifest(root))
    else:
        require(exp006.directory_manifest(root) == exp006.read(root / "manifest.json"), "Runtime archive changed")
        env = exp006.read(root / "environment.json")
        require(source == env["source"] and upstream == env["upstream"], "Runtime source or upstream changed")
        for contract, records, leaves in catalog:
            for mode, blob in records.items():
                admit(contract, blob, leaves if mode == "linked" else {}, _wire)
        blocks = exp006.read(root / "blocks.json.gz")
        for seed, block in zip(SEEDS, blocks, strict=True):
            for row in block:
                require(all(min(v["wall_ns"], v["cpu_ns"]) >= 0 for v in row["variants"].values()),
                        "Invalid CPU or wall time")
            untimed = [{**r, "variants": {arm: {k: v for k, v in a.items() if not k.endswith("_ns")}
                                          for arm, a in r["variants"].items()}} for r in block]
            require(canonical_json(trials(catalog, seed, False)) == canonical_json(untimed), "Matched trace changed")
        require(summarize(blocks) == exp006.read(root / "summary.json"), "Runtime aggregate changed")
        print("Replayed matched physical timings and exact bounded admissions.")


if __name__ == "__main__":
    main()
