"""Independent SOIS-010 crossover analysis and local-process admission fixture."""

import argparse
from collections import Counter
from itertools import product
import multiprocessing as mp
from pathlib import Path
from statistics import median
from time import perf_counter_ns

import exp006
import exp007
from substrate import bounded_ir as ir
from substrate.bounded_contracts import Authority, Contract, Leaf, Mismatch, unpack_leaf
from substrate.bounded_native import portable
from substrate.bounded_search import Problem, census, search
from substrate.bounded_study import SEEDS, activate, observed_trace
from substrate.computation import require
from substrate.lifecycle import Cost, break_even
from substrate.machine import canonical_json, digest
from substrate.measurement_host import memory
from substrate.mobility import decode_wire


def cumulative(rows, first, second):
    growth = []
    delta = 0
    for row in rows:
        delta += row["arms"][first]["total_ns"] - row["arms"][second]["total_ns"]
        growth.append(delta)
    start = next((i + 1 for i, value in enumerate(growth) if value < 0), None)
    final_start = next((i + 2 for i in range(len(growth) - 1, -1, -1) if growth[i] >= 0), 1)
    return {"first_lower": start, "last_uninterrupted_lower": final_start if final_start <= len(growth) else None,
            "ending_delta_ns": growth[-1], "delta_per_episode_ns": growth}


def analysis(study):
    profiles = exp006.read(study / "profiles.json.gz")
    blocks = [exp006.read(study / f"episodes-{seed}.json.gz") for seed in SEEDS]
    placed = [exp006.read(study / f"placement-{seed}.json.gz") for seed in SEEDS]
    crossed = {}
    transfer, comparisons, templates = {}, {}, {}
    cold = {}
    for seed, rows in zip(SEEDS, blocks, strict=True):
        crossed[str(seed)] = {f"{a}/{b}": cumulative(rows, a, b)
                              for a in ("structural", "combined")
                              for b in ("fresh", "complete", "conventional")}
        transfer[str(seed)] = {}
        cold[str(seed)] = {}
        for family in ("stream", "record", "graph"):
            pairings = Counter()
            matched = [(row["arms"]["structural"], row["arms"]["fresh"])
                       for row in rows if row["case"]["task"][0] == family]
            for linked, base in matched:
                if not linked["dependencies"]:
                    continue
                pairings.update(episodes=1, proposals=linked["search"]["attempts"],
                                fresh_proposals=base["search"]["attempts"],
                                exact_points=profiles[linked["solution"]]["proof"]["points"])
                for phase in ("generation", "source_proof", "retention", "lookup"):
                    pairings[f"retained_{phase}_ns"] += linked["phases"]["wall"].get(phase, 0)
                    pairings[f"fresh_{phase}_ns"] += base["phases"]["wall"].get(phase, 0)
                if base["solution"]:
                    l, r = (profiles[key] for key in (linked["solution"], base["solution"]))
                    if l["proof"]["truth"] != r["proof"]["truth"]:
                        raise ValueError("Transfer comparison had unequal semantics")
                    templates[linked["solution"]] = (l, r, family)
            transfer[str(seed)][family] = dict(pairings)
        for episode in rows:
            r = episode["arms"]["structural"]
            if not r["retained"]:
                continue
            s = r["retained"]
            cold[str(seed)][s["key"]] = s | {"numeric_origin_generation_ns": r["phases"]["wall"]["generation"],
                                            "retention_ns": r["phases"]["wall"]["retention"]}
    for family in ("stream", "record"):
        chosen = [(a, b) for a, b, name in templates.values() if family == name]
        comparisons[family] = {"distinct_linked_roots": len(chosen)}
        for key in ("root_wire", "package_wire", "expanded"):
            comparisons[family][key] = [median(a[key] for a, _ in chosen), median(b[key] for _, b in chosen)]
        for key in ("activation", "request", "admission"):
            comparisons[family][key] = [median(a["times"][key] for a, _ in chosen),
                                        median(b["times"][key] for _, b in chosen)]
        comparisons[family]["cpu/request"] = [median(a["cpu"]["request"] for a, _ in chosen),
                                               median(b["cpu"]["request"] for _, b in chosen)]
    for family in ("stream", "record"):
        chosen = [(a, b) for a, b, name in templates.values() if family == name]
        # Best case: a peer already holds and has independently verified the matching leaf.
        # Then only the root bytes travel. Report None where no positive copy term exists.
        comparisons[family]["modeled_copies_to_recover_1ms"] = {
            str(bandwidth): [
                break_even(1_000_000, (b["root_wire"] - a["root_wire"]) * 1e9 / bandwidth, 0, 0)
                for a, b in chosen] for bandwidth in (6000, 260_000, 20_000_000)}
    per_resource = {}
    for name, bound in (("fast", 20_000_000), ("tight", 6000), ("cpu", 180_000)):
        group = [[r for r in rows if r["case"]["link"]["bandwidth"] == bound] for rows in placed]
        per_resource[name] = {
            "cases": sum(map(len, group)),
            "pool_change": sum(set(r["pools"]["generic"]["pool"]) != set(r["pools"]["guided"]["pool"])
                               for rows in group for r in rows),
            "route_change": sum(r["arms"]["joint-same-pool"]["route"] != r["arms"]["joint-guided-pool"]["route"]
                                for rows in group for r in rows),
            "guided_vs_same_pool": {metric: exp006.paired(
                [sum(r["arms"]["joint-guided-pool"][metric] for r in rows) for rows in group],
                [sum(r["arms"]["joint-same-pool"][metric] for r in rows) for rows in group])
                for metric in ("total_ns", "runtime_ns")},
        }
    return {"crossovers": crossed, "cross_family_costs": transfer, "cold_discoveries": cold,
            "linked_vs_inline": comparisons, "profiles_by_resource": per_resource}


def local_destination(pipe):
    """Receiver with fixed contracts and independent local admission authority."""
    authority = Authority(4)
    leaves = {}
    for contract in (Contract("stream", 3, "clip"), Contract("record", 3, "clip"),
                     Contract("record", 3, "distance")):
        root = pipe.recv_bytes(ir.MAX_BYTES)
        dependency = pipe.recv_bytes(ir.MAX_BYTES)
        if dependency:
            key = dependency[:32].hex()
            leaf = unpack_leaf(decode_wire(dependency, key))
            leaves[digest(leaf.blob)] = leaf
        key = root[:32].hex()
        phase = Cost()
        before = len(authority.leaves)
        try:
            proof = phase.measure("admission", authority.admit, contract, root, key, leaves.__getitem__, portable)
        except Mismatch as err:
            pipe.send_bytes(canonical_json({"rejected": (err.point, err.expected, err.actual)}))
            continue
        blob = decode_wire(root, key)
        run = phase.measure("activation", activate, contract, blob, leaves)
        trace, correct = observed_trace(contract, key)
        output = tuple(run(*point) for point in trace)
        require(output == correct, "Separate process produced a wrong result")
        pipe.send_bytes(canonical_json({"proof": proof, "wire": len(root) + len(dependency),
                                        "leaf_already_enrolled": before == len(authority.leaves),
                                        "requests": len(output), "result": digest(canonical_json(output)),
                                        "wall": phase.wall, "cpu": phase.cpu, "memory": memory()}))
    pipe.close()


def local_inputs():
    source = Contract("numeric", 0, "clip")
    problem = Problem(source.key, source.family, 0, source.examples(101))
    matches, metrics = search(problem, "fresh", {})
    leaf, source_proof, novelty = census(matches[0][0], bytes(val for _, val in problem.examples))
    key = digest(leaf.blob)
    target = []
    for contract in (Contract("stream", 3, "clip"), Contract("record", 3, "clip"),
                     Contract("record", 3, "distance")):
        sketch = Problem(contract.key, contract.family, contract.layout, ())
        target.append((contract, sketch.root(("ref", key))))
    return leaf, {"proof": source_proof, "novelty": novelty, "search": metrics}, target


def validate_local(artifact):
    leaf, source, target = local_inputs()
    require(canonical_json(artifact["source"]) == canonical_json(source), "IPC source induction differed")
    key = digest(leaf.blob)
    authority = Authority(4)
    for i, ((contract, root), row) in enumerate(zip(target, artifact["rows"], strict=True)):
        if i == 2:
            point, expected, actual = row["rejected"]
            point = tuple(tuple(v) if type(v) is list else v for v in point)
            execute = activate(contract, root, {key: leaf})
            require(execute(*point) == actual and contract.reference(*point) == expected and expected != actual,
                    "IPC negative evidence did not replay")
            continue
        proof = authority.admit(contract, exp007._wire(root), digest(root), {key: leaf}.__getitem__, portable)
        _, outputs = observed_trace(contract, digest(root))
        require(proof == row["proof"] and row["leaf_already_enrolled"] == bool(i) and
                row["requests"] == len(outputs) and row["result"] == digest(canonical_json(outputs)) and
                row["wire"] == len(exp007._wire(root)) + (0 if i else len(exp007._wire(leaf.serialize()))),
                "IPC admission replay differed")


def ipc():
    import json
    leaf, source, target = local_inputs()
    context = mp.get_context("spawn")
    parent, child = context.Pipe()
    worker = context.Process(target=local_destination, args=(child,))
    worker.start()
    child.close()
    records = []
    try:
        for i, (_, root) in enumerate(target):
            mark = perf_counter_ns()
            parent.send_bytes(exp007._wire(root))
            parent.send_bytes(exp007._wire(leaf.serialize()) if i == 0 else b"")
            require(parent.poll(10), "IPC destination timed out")
            data = json.loads(parent.recv_bytes())
            data["endpoint_wall"] = perf_counter_ns() - mark
            records.append(data)
    finally:
        parent.close()
        worker.join(3)
        if worker.is_alive():
            worker.terminate()
            worker.join(3)
    require(worker.exitcode == 0, "Independent destination exited incorrectly")
    result = {"source": source, "rows": records}
    validate_local(result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run", "verify"))
    parser.add_argument("root", type=Path)
    parser.add_argument("study", type=Path)
    args = parser.parse_args()
    root, study = args.root, args.study
    upstream = digest((study / "manifest.json").read_bytes())
    identity = digest(Path(__file__).read_bytes())
    if args.command == "run":
        root.mkdir()
        exp006.write(root / "derived.json.gz", {"upstream": upstream, "source": identity, "results": analysis(study)})
        exp006.write(root / "local-ipc.json", ipc())
        exp006.write(root / "manifest.json", exp006.directory_manifest(root))
    else:
        require(exp006.directory_manifest(root) == exp006.read(root / "manifest.json"), "Analysis archive changed")
        require(canonical_json(exp006.read(root / "derived.json.gz")) ==
                canonical_json({"upstream": upstream, "source": identity, "results": analysis(study)}),
                "Derived comparisons differed")
        validate_local(exp006.read(root / "local-ipc.json"))
        print("Derived analyses and independent local admissions replayed.")


if __name__ == "__main__":
    main()
