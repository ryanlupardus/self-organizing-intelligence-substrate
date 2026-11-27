"""Independent proof, custody and local-process transport experiments for SOIS-009."""

import argparse
from pathlib import Path
from random import Random
from time import perf_counter_ns, process_time_ns, sleep

import exp002
import exp003
import exp006
import exp007
import exp008
from exp009 import ROOT
from substrate.computation import require, verify_program
from substrate.lifecycle import Certificates, Cost, verify_with_certificates
from substrate.machine import canonical_json, digest
from substrate.measurement_host import affinity, contention, host_info, memory, set_affinity
from substrate.mobility import Admission, BATCH, Link, Work, activate
from substrate.mobility_study import BUDGET, contract_for, sample
from substrate.representation import Contract
from substrate.representation_study import expected, fingerprint
from substrate.synthesis import Library, discover

INPUT_HEADER, OUTPUT_HEADER, TRANSFER_HEADER = 24, 16, 40
REQUEST, RESPONSE = 12, 12
PAYLOAD = 24


def pack_job(trace, start, width, symbols):
    usable = bytearray(width)
    usable[0:2] = start.to_bytes(2, "big")
    usable[2] = len(trace)
    for i, symbol in enumerate(trace):
        usable[3 + i // 2] |= symbols.index(symbol) << (4 * (i % 2))
    return bytes(usable)


def decode_job(data, symbols):
    length = data[2]
    trace = tuple(symbols[(data[3 + i // 2] >> (4 * (i % 2))) & 15] for i in range(length))
    return trace, int.from_bytes(data[:2], "big")


def server(pipe, contract_data, key, wire, catalog, minimum_wire):
    with pipe:
        contract = Contract.deserialize(contract_data)
        blob, _, _ = Admission(0).prove(contract, wire, key, "layout")
        run = activate(contract, blob, "layout")
        pipe.send_bytes(canonical_json(memory()))
        synth_cache = {}
        while True:
            data = pipe.recv_bytes(262_200)
            if data == b"q":
                return
            command, bandwidth, half = data[0], int.from_bytes(data[1:5], "big"), int.from_bytes(data[5:9], "big")
            if command == ord("r"):
                n, request, reply = data[9], int.from_bytes(data[10:12], "big"), int.from_bytes(data[12:14], "big")
                out = bytearray(OUTPUT_HEADER)
                for offset in range(INPUT_HEADER, INPUT_HEADER + n * request, request):
                    result, final = run(*decode_job(data[offset + REQUEST:offset + request], contract.machine.inputs))
                    out += bytes(RESPONSE) + pack_job(result, final, reply - RESPONSE, contract.machine.outputs)
                sleep(half / 1e9 + len(out) / bandwidth)
                pipe.send_bytes(out)
            elif command == ord("t"):
                artifact = data[TRANSFER_HEADER:TRANSFER_HEADER + 32].hex()
                payload = catalog[artifact]
                require(payload[:32].hex() == artifact, "Wrong transfer requested")
                sleep(half / 1e9 + (TRANSFER_HEADER + len(payload)) / bandwidth)
                pipe.send_bytes(bytes(TRANSFER_HEADER) + payload)
            elif command == ord("s"):
                profile = "compact" if bandwidth <= 250_000 else "compute"
                clock = Cost()
                cached = profile in synth_cache
                keep = False
                queries = 0
                data_quote = data[9]
                if cached:
                    payload = synth_cache[profile]
                else:
                    program, data = clock.measure("synthesis", discover, contract, Library(), profile, BUDGET, False)
                    queries = sum(field["queries"] for field in data["fields"])
                    encoded = clock.measure("encoding", program.serialize)
                    payload = clock.measure("encoding", exp007._wire, encoded)
                    clock.measure("source_proof", Admission(0).prove, contract, payload, digest(encoded), "ir")
                    if data_quote * (minimum_wire - len(payload)) >= 64:
                        clock.measure("retention", synth_cache.__setitem__, profile, payload)
                        keep = True
                sleep(half / 1e9 + (TRANSFER_HEADER + len(payload)) / bandwidth)
                pipe.send_bytes(bytes(TRANSFER_HEADER) + payload)
                pipe.send_bytes(canonical_json({"discovery_wall": clock.wall, "discovery_cpu": clock.cpu,
                                                "source_reused": cached, "kept": keep, "queries": queries,
                                                "profile": profile}))
            else:
                raise ValueError("Unexpected transport request")


def header(kind, link, length):
    return (bytes((ord(kind),)) + link.bandwidth.to_bytes(4, "big")
            + (link.rtt_ns // 2).to_bytes(4, "big")).ljust(length, b"\0")


def transport(study):
    import multiprocessing as mp
    rows = exp006.read(study / "portfolios.json.gz")
    row = next(item for item in rows if item["task"][1] == "relay-grid")
    contract = contract_for(tuple(row["task"]))
    artifacts = {k: (v["artifact"], exp007._wire(exp008.read_object(study, v["artifact"]["key"])))
                 for k, v in row["candidates"].items() if k in ("indexed", "compact-control", "compact")}
    index, origin_wire = artifacts["indexed"]
    ctx = mp.get_context("spawn")
    parent, child = ctx.Pipe()
    catalog = {artifact["key"]: wire for artifact, wire in artifacts.values()}
    worker = ctx.Process(target=server, args=(child, contract.serialize(), index["key"], origin_wire,
                                              catalog, min(map(len, catalog.values()))))
    worker.start()
    child.close()

    rng = Random(90931)
    tasks = [(tuple(rng.choices(contract.machine.inputs, k=rng.randrange(0, 40))),
              rng.randrange(len(contract.machine.rows))) for _ in range(35)]
    truth = expected(contract, tasks)
    measurements = []
    try:
        require(parent.poll(15), "Local origin did not start")
        remote_memory = parent.recv_bytes()
        for link in (Link(4_000_000, 2_000_000, 0, 0), Link(80_000, 9_000_000, 0, 0)):
            for pad in (0, 256):
                mode = Work(len(tasks), PAYLOAD + pad, PAYLOAD + pad, 1)
                net = mode.batches * link.rtt_ns + link.serialize(mode.rpc_bytes)
                times, samples = [], []
                for _ in range(4):
                    measured, cpu = perf_counter_ns(), process_time_ns()
                    got, sent, received = [], 0, 0
                    for offset in range(0, len(tasks), BATCH):
                        batch = tasks[offset:offset + BATCH]
                        lead = bytearray(header("r", link, INPUT_HEADER))
                        lead[9] = len(batch)
                        req, rep = mode.input_bytes + REQUEST, mode.output_bytes + RESPONSE
                        lead[10:12], lead[12:14] = req.to_bytes(2, "big"), rep.to_bytes(2, "big")
                        data = bytes(lead) + b"".join(bytes(REQUEST) + pack_job(trace, start, mode.input_bytes,
                                                    contract.machine.inputs) for trace, start in batch)
                        sleep(link.rtt_ns / 2e9 + len(data) / link.bandwidth)
                        parent.send_bytes(data)
                        require(parent.poll(15), "RPC timed out")
                        reply = parent.recv_bytes()
                        got.extend(decode_job(reply[off + RESPONSE:off + rep], contract.machine.outputs)
                                   for off in range(OUTPUT_HEADER, len(reply), rep))
                        sent += len(data)
                        received += len(reply)
                    times.append(perf_counter_ns() - measured)
                    samples.append(process_time_ns() - cpu)
                    require(got == truth and sent + received == mode.rpc_bytes, "RPC behavior or bytes differ")
                measurements.append({"strategy": "remote", "bandwidth": link.bandwidth, "rtt_ns": link.rtt_ns,
                                     "bytes": mode.rpc_bytes, "modeled_network_ns": net, "wall_ns": times,
                                     "client_cpu_ns": samples, "verified_requests": len(truth) * len(times)})
            for label in ("compact-control", "compact"):
                artifact, wire = artifacts[label]
                count = len(wire) + 2 * TRANSFER_HEADER + 32
                net = link.rtt_ns + link.serialize(count)
                times, checks = [], []
                for _ in range(4):
                    start = perf_counter_ns()
                    request = header("t", link, TRANSFER_HEADER) + bytes.fromhex(artifact["key"])
                    sleep(link.rtt_ns / 2e9 + len(request) / link.bandwidth)
                    parent.send_bytes(request)
                    require(parent.poll(15), "Transfer timed out")
                    payload = parent.recv_bytes()[TRANSFER_HEADER:]
                    times.append(perf_counter_ns() - start)
                    start = perf_counter_ns()
                    blob, _, _ = Admission(0).prove(contract, payload, artifact["key"], artifact["kind"])
                    run = activate(contract, blob, artifact["kind"])
                    checks.append(perf_counter_ns() - start)
                    require([run(*task) for task in tasks] == truth, "IPC deployment behavior differs")
                measurements.append({"strategy": label, "bandwidth": link.bandwidth, "rtt_ns": link.rtt_ns,
                                     "bytes": count, "modeled_network_ns": net,
                                     "wall_ns": times, "proof_and_activation_ns": checks,
                                     "verified_requests": len(truth) * len(times)})
        parent.send_bytes(b"q")
    finally:
        parent.close()
        worker.join(4)
        if worker.is_alive():
            worker.terminate()
            worker.join(4)
    require(worker.exitcode == 0, "IPC fixture failed")
    import json
    return {"rows": measurements, "process": {"client": memory(), "origin": json.loads(remote_memory)},
            "contract": contract.key, "portfolio": {k: a["key"] for k, (a, _) in artifacts.items()}}


def live_synthesis(study):
    import json
    import multiprocessing as mp
    ctx = mp.get_context("spawn")
    row = next(r for r in exp006.read(study / "portfolios.json.gz") if r["task"][1] == "reserve")
    task = row["task"]
    contract = contract_for(tuple(task))
    known = [data["artifact"] for label, data in row["candidates"].items()
             if label in ("indexed", "projected", "compact-control")]
    index = row["candidates"]["indexed"]["artifact"]
    source = exp007._wire(exp008.read_object(study, index["key"]))
    parent, child = ctx.Pipe()
    worker = ctx.Process(target=server, args=(child, contract.serialize(), index["key"], source,
                                               {}, min(a["wire"] for a in known)))
    worker.start()
    child.close()
    link = Link(80_000, 4_000_000, 0, 0)
    trace = sample(contract, 99231, "holdout")
    truth = expected(contract, trace)
    samples = []
    try:
        require(parent.poll(15), "Live origin did not start")
        parent.recv_bytes()
        for attempt in range(2):
            request = bytearray(header("s", link, TRANSFER_HEADER))
            request[9] = 3  # advertised future copies
            now = perf_counter_ns()
            sleep(link.rtt_ns / 2e9 + len(request) / link.bandwidth)
            parent.send_bytes(request)
            require(parent.poll(15), "Live synthesis timed out")
            frame = parent.recv_bytes()
            elapsed = perf_counter_ns() - now
            require(parent.poll(15), "Live synthesis accounting timed out")
            meta = json.loads(parent.recv_bytes())
            wire = frame[TRANSFER_HEADER:]
            key = wire[:32].hex()
            phase = Cost()
            run_args = (contract, wire, key, "ir")
            blob, proof, hit = phase.measure("admission", Admission(0).prove, *run_args)
            run = phase.measure("activation", activate, contract, blob, "ir")
            require(not hit and [run(*job) for job in trace] == truth, "Live destination did not verify")
            require(key == row["candidates"]["compact"]["artifact"]["key"] and
                    key not in {a["key"] for a in known}, "Live capture differed from the exact synthesized artifact")
            require(meta["source_reused"] == bool(attempt) and meta["kept"] == (not attempt),
                    "Live source reuse did not follow its advertised conditions")
            samples.append({"key": key, "proof": proof, "wire": len(wire), "transfer_bytes": len(frame) + len(request),
                            "endpoint_wall_ns": elapsed, "destination_wall": phase.wall, "destination_cpu": phase.cpu,
                            "source": meta, "verified_requests": len(trace), "trace": fingerprint(truth)})
        parent.send_bytes(b"q")
    finally:
        parent.close()
        worker.join(4)
        if worker.is_alive():
            worker.terminate()
            worker.join(4)
    require(worker.exitcode == 0, "Live synthesis fixture failed")
    return {"task": task, "rows": samples}



def witnesses():
    origin = ROOT / "exp008-evidence/held-out-002"
    env = exp006.read(origin / "environment.json")
    for seed in env["seeds"]:
        block = exp006.read(origin / f"{seed}-thin.json.gz")
        truth = {item["blob"]: item["truth"] for row in block["episodes"] for data in row["arms"].values()
                 for item in data["added"]}
        for key, info in list(block["verification"].items())[:3]:
            yield seed, key, info["contract"], {dep: truth[dep] for dep in info["links"]}


def prove(seed, key, contract_key, links, times=True):
    origin = ROOT / "exp008-evidence/held-out-002"
    contract = Contract.deserialize(exp008.read_object(origin, contract_key))
    blob = exp008.read_object(origin, key)
    closure = {dep: (exp008.read_object(origin, dep), exp008.read_object(origin, truth)) for dep, truth in links.items()}
    authority, clock = Certificates(), Cost()
    for payload, truth in closure.values():
        clock.measure("enrollment", authority.admit, payload, truth)
    full = lambda: verify_program(contract, blob, closure.__getitem__)
    cached = lambda: verify_with_certificates(contract, blob, closure.__getitem__, authority)
    reference = full()
    match = {name: value for name, value in reference.items() if name != "dependency_points"}
    match["dependency_points"] = 0
    require(match == cached(), "Certificate weakened root semantics")
    if times:
        order = [("full", full), ("certificate", cached)] * 7
        Random(f"009/proofs/{seed}/{key}").shuffle(order)
        for label, fn in order:
            clock.measure(label, fn)
    for dep in closure:
        authority.revoke(dep)
    try:
        cached()
    except ValueError:
        pass
    else:
        raise ValueError("Revoked dependency remained trusted")
    return {"reference": reference, "certificate": match, "wall": clock.wall, "cpu": clock.cpu}


def runtime_fixtures(study):
    rows = exp006.read(study / "portfolios.json.gz")
    for family in ("relay-grid", "shuffle-stack", "reserve"):
        row = next(r for r in rows if r["task"][1] == family)
        contract = contract_for(tuple(row["task"]))
        jobs = sample(contract, 99131 + len(contract.machine.rows), "holdout")
        truth = expected(contract, jobs)
        selected = ("indexed", "compact-control", "compact" if family == "reserve" else "projected")
        for label in selected:
            artifact = row["candidates"][label]["artifact"]
            key = artifact["key"]
            blob = exp008.read_object(study, key)
            run = activate(contract, blob, artifact["kind"])
            require([run(*job) for job in jobs] == truth, "Runtime fixture differs")
            yield (family, label, key), run, jobs, truth


def cpu_samples(study):
    fixtures = list(runtime_fixtures(study))
    samples, loads = [], {}
    profiles = ["idle", "heavy"]
    Random(90996).shuffle(profiles)
    for profile in profiles:
        load = loads[profile] = []
        order = list(fixtures)
        Random(f"009/cpu/{profile}").shuffle(order)
        with contention(ROOT / "exp005.py", affinity()[0], profile, load):
            for identity, run, jobs, truth in order:
                def measure():
                    start, cpu = perf_counter_ns(), process_time_ns()
                    groups, used = 0, 0
                    while used < 46_875_000:
                        require(groups < 4096, "Physical CPU sample exceeded the budget")
                        for _ in range(32):
                            require([run(*job) for job in jobs] == truth, "Physical execution differs")
                        groups += 32
                        used = process_time_ns() - cpu
                    return {"wall": perf_counter_ns() - start, "cpu": used, "requests": groups * len(jobs)}
                active = [measure() for _ in range(3)]
                samples.append({"case": identity, "profile": profile, "samples": active,
                                "result": fingerprint(truth), "process": memory()})
    return {"measurements": samples, "contention": loads}



def custody():
    return {name: {case: result for case, result in experiment.fault_cases()}
            for name, experiment in (("exp002", exp002), ("exp003", exp003))}


def run(root, study):
    root.mkdir()
    this = Path(__file__)
    exp006.write(root / "environment.json", {"host": host_info(), "source": digest(this.read_bytes()),
                                           "study_manifest": digest((study / "manifest.json").read_bytes())})
    set_affinity([affinity()[-1]])
    exp006.write(root / "proofs.json", [{"case": (seed, key, contract, links), **prove(seed, key, contract, links)}
                                      for seed, key, contract, links in witnesses()])
    exp006.write(root / "custody.json.gz", custody())
    exp006.write(root / "ipc.json", transport(study))
    exp006.write(root / "live-synthesis.json", live_synthesis(study))
    exp006.write(root / "cpu.json", cpu_samples(study))
    exp006.write(root / "manifest.json", exp006.directory_manifest(root))


def audit(root, study):
    require(exp006.directory_manifest(root) == exp006.read(root / "manifest.json"), "Supplement differs")
    env = exp006.read(root / "environment.json")
    require(env["source"] == digest(Path(__file__).read_bytes()) and
            env["study_manifest"] == digest((study / "manifest.json").read_bytes()), "Supplement source differs")
    data = exp006.read(root / "proofs.json")
    require([row["case"] for row in data] == [list(row) for row in witnesses()], "Proof witness set differs")
    for row in data:
        proof = prove(*row["case"], times=False)
        require(all(row[key] == proof[key] for key in ("reference", "certificate")), "Historical proof differs")
    require(canonical_json(custody()) == canonical_json(exp006.read(root / "custody.json.gz")), "Custody replay differs")
    ipc = exp006.read(root / "ipc.json")
    fresh = transport(study)
    fields = ("strategy", "bandwidth", "rtt_ns", "bytes", "modeled_network_ns", "verified_requests")
    require(ipc["contract"] == fresh["contract"] and ipc["portfolio"] == fresh["portfolio"] and
            [[row[k] for k in fields] for row in ipc["rows"]] == [[row[k] for k in fields] for row in fresh["rows"]],
            "Fresh IPC result or frame sizes differ")
    for row in ipc["rows"]:
        batch = 2 if row["strategy"] == "remote" else 1
        require(row["modeled_network_ns"] == batch * row["rtt_ns"] + row["bytes"] * 10**9 // row["bandwidth"],
                "Independent network accounting differs")
    live = exp006.read(root / "live-synthesis.json")
    current = live_synthesis(study)
    stable = ("key", "proof", "wire", "transfer_bytes", "trace", "verified_requests")
    require(live["task"] == current["task"] and
            [[r[k] for k in stable] for r in live["rows"]] == [[r[k] for k in stable] for r in current["rows"]],
            "Live synthesis replay differs")
    fixtures = {identity: (len(jobs), fingerprint(truth)) for identity, _, jobs, truth in runtime_fixtures(study)}
    cpus = exp006.read(root / "cpu.json")["measurements"]
    require({(tuple(row["case"]), row["profile"]) for row in cpus} ==
            {(identity, profile) for identity in fixtures for profile in ("idle", "heavy")},
            "Physical rate fixtures differ")
    for row in cpus:
        count, expected_hash = fixtures[tuple(row["case"])]
        require(row["result"] == expected_hash and all(sample["requests"] % count == 0 and sample["cpu"] > 0
                for sample in row["samples"]), "Physical batch evidence differs")
    print(f"Audited {len(data)} compositional proofs, 24 custody controls, {len(ipc['rows'])} IPC cells and "
          f"{len(cpus)} physical CPU cases.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=("run", "verify"))
    p.add_argument("root", type=Path)
    p.add_argument("study", type=Path)
    args = p.parse_args()
    (run if args.command == "run" else audit)(args.root, args.study)
