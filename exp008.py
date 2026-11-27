"""Run and replay the offline Experiment 008 lifecycle study."""

import argparse
from collections import Counter
from functools import lru_cache
from dataclasses import asdict
from pathlib import Path
from random import Random
from statistics import mean, median
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time_ns

import exp006
import exp007
import exp008_profile
from substrate.computation import Component, Program, dependencies, load_program, require, runner, verify_component, verify_program
from substrate.invention_study import CONVENTIONAL, jobs
from substrate.lifecycle import Cost, Inventory, accounted, break_even, complexity, retained_score
from substrate.lifecycle import synthesis_action, verify_with_certificates
from substrate.lifecycle_study import ARMS, BUDGET, DEVELOPMENT, HORIZONS, REGIMES, SEEDS, expand_root
from substrate.lifecycle_study import problem, schedule, synthesize, verified_candidates, workload
from substrate.machine import canonical_json, digest
from substrate.measurement_host import affinity, host_info, memory, set_affinity
from substrate.representation import Contract, encode, load, verify
from substrate.representation_study import expected, fingerprint
from substrate.synthesis import factored


ROOT = Path(__file__).resolve().parent
PAST = "f679872de165d19f9167119460e8973df68c849a995db58d34a963c4dab4b02f"
SOURCES = ("exp008.py", "exp008_profile.py", "substrate/lifecycle.py", "substrate/lifecycle_study.py",
           "tests/test_lifecycle.py", "EXP008_RESEARCH_DESIGN.md")


def unavailable(key):
    raise KeyError(key)


def store(root, blob):
    key = digest(blob)
    path = root / "objects" / key
    if not path.exists():
        path.write_bytes(blob)
    return key


def read_object(root, key):
    blob = (root / "objects" / key).read_bytes()
    require(digest(blob) == key, "Bad evidence object address")
    return blob


def layout_loader(contract, blob):
    return load(blob, None).run


def program_loader(contract, blob):
    return runner(contract, load_program(blob, unavailable)[1])


def model_shape(program):
    weights = {"arg": 0, "lit": 0, "table": 3}
    from substrate.computation import children
    terms = set()
    def visit(expr):
        terms.add(expr)
        for child in children(expr):
            visit(child)
    for field in program.fields:
        visit(field)
    return 4_800 + 4_500 * sum(weights.get(term[0], 2) for term in terms)


class TaskAssets:
    """One measured portfolio per contract. Operational timing is isolated from the policy."""

    def __init__(self, contract, seed, root):
        self.contract, self.seed, self.root = contract, seed, root
        self.key = store(root, contract.serialize())
        self.options = {}
        self.measured = {}
        self.source_cost = Cost()
        self.controls = self.source_cost.measure("conventional_generation_and_proof", self._controls)

    def register(self, blob, kind, predict, proof):
        key = store(self.root, blob)
        self.options.setdefault(key, {"key": key, "kind": kind, "wire": len(exp007._wire(blob)),
                                      "size": len(blob), "predicted_ns": predict, "proof": proof})
        return key

    def _controls(self):
        layouts = [(name, encode(self.contract, desc)) for name, desc in CONVENTIONAL.items()]
        compact = min(layouts, key=lambda item: (len(exp007._wire(item[1])), item[0]))
        indexed = next(item for item in layouts if item[0] == "indexed")
        controls = []
        for name, blob in (indexed, compact):
            artifact = load(blob, None)
            proof = verify(self.contract, artifact)
            proof.pop("verification_ns", None)
            controls.append(self.register(blob, "layout", 5_800 if name == "indexed" else 22_000, proof))
        program = factored(self.contract)
        blob = program.serialize()
        controls.append(self.register(blob, "ir", model_shape(program), verify_program(self.contract, blob, unavailable)))
        return list(dict.fromkeys(controls))

    def known(self, key, demand):
        item = self.options[key]
        fit = item["wire"] <= demand.storage and item["size"] + 32 * 2**20 <= demand.memory
        return fit, accounted(0, item["wire"], 450_000 + item["size"] * 95, item["predicted_ns"], demand)["total_ns"]

    def choose(self, options, demand, flexible):
        ranked = [(self.known(key, demand), key) for key in dict.fromkeys(options)]
        feasible = [(cost, key, False) for (ok, cost), key in ranked if ok]
        if flexible or not feasible:
            index = self.controls[0]
            local = (450_000 if demand.requests else 0) + demand.requests * (
                self.options[index]["predicted_ns"] + 2 * demand.latency_ns + 128 * 1e9 / demand.bandwidth)
            feasible.append((local, index, True))
        _, key, local = min(feasible)
        return key, local

    def synth_record(self, program, inventory, cost):
        blob = cost.measure("canonicalization", program.serialize)
        if dependencies(program.fields):
            proof = cost.measure("linked_proof", verify_with_certificates, self.contract, blob,
                                 inventory.fetch, inventory.authority)
            linked = store(self.root, blob)
            links = list(proof["dependencies"])
            program = cost.measure("dependency_expansion", expand_root, program, inventory)
            blob = cost.measure("canonicalization", program.serialize)
        else:
            linked, links = None, []
        proof = cost.measure("root_equivalence", verify_with_certificates, self.contract, blob,
                             inventory.fetch, inventory.authority)
        key = cost.measure("wire_and_artifact", self.register, blob, "ir", model_shape(program), proof)
        return key, linked, links

    def feedback_probe(self, key):
        blob = read_object(self.root, key)
        loader = layout_loader if self.options[key]["kind"] == "layout" else program_loader
        started = perf_counter_ns()
        request = loader(self.contract, blob)
        activation = perf_counter_ns() - started
        batch = jobs(self.contract, self.seed + 151, True)
        truth = expected(self.contract, batch)
        started = perf_counter_ns()
        require([request(*job) for job in batch] == truth, "Feedback counterexample")
        return {"activation_ns": activation, "warm_ns": (perf_counter_ns() - started) / len(batch)}

    def measure(self, options):
        calibration = jobs(self.contract, self.seed, False)
        correct = expected(self.contract, calibration)
        order = sorted(set(options))
        Random(f"008-bench/{self.seed}/{self.key}").shuffle(order)
        for key in order:
            item = self.options[key]
            blob = read_object(self.root, key)
            loader = layout_loader if item["kind"] == "layout" else program_loader
            activation = []
            for _ in range(5):
                now = perf_counter_ns()
                request = loader(self.contract, blob)
                activation.append(perf_counter_ns() - now)
            require([request(*job) for job in calibration] == correct, "Warm-up returned a counterexample")
            wall, cpu, repeats = perf_counter_ns(), process_time_ns(), 0
            while repeats < 1024:
                require([request(*job) for job in calibration] == correct, "Service counterexample")
                repeats += 1
                if repeats % 8 == 0 and process_time_ns() - cpu >= 31_250_000:
                    break
            cpu_ns, wall_ns = process_time_ns() - cpu, perf_counter_ns() - wall
            self.measured[key] = {"activation_ns": median(activation), "warm_wall_ns": wall_ns / (64 * repeats),
                                  "warm_cpu_ns": cpu_ns / (64 * repeats), "cpu_batch_ns": cpu_ns,
                                  "requests": 64 * repeats, "result": fingerprint(correct),
                                  "process": memory()}
        return order


class Learner:
    def __init__(self, arm, path):
        self.arm, self.path = arm, path
        self.inventory = Inventory(capacity=8, byte_cap=4096)
        self.whole = {}
        self.previous = {}
        self.history = Counter()

    def save(self, entry, root):
        record = {"blob": store(root, entry.blob), "truth": store(root, entry.truth), "source": entry.source,
                  "proof": entry.proof, "epoch": entry.epoch, "protected": entry.protected,
                  "dependencies": entry.dependencies, "parameters": entry.component.arity,
                  "provenance": entry.provenance, "limitations": "exact one- or two-parameter U4 leaf"}
        (self.path / entry.key).write_bytes(canonical_json(record) + entry.blob + entry.truth)
        return record

    def maintain(self, i, before):
        if self.arm.startswith("forecast"):
            self.inventory.expire(i, 24)
        for key in set(before) - set(self.inventory.entries):
            (self.path / key).unlink(missing_ok=True)

    def decide(self, assets, forecast, i, setup_ns, flexible):
        arm = self.arm
        policy = "forecast" if arm.startswith("forecast") else arm
        cost = Cost()
        conventional, fallback = cost.measure("prior_selection", assets.choose, assets.controls, forecast, flexible)
        options = list(assets.controls)
        linked, links, added, raw = None, [], [], None
        stats = {"queries": 0, "fit_probes": 0, "fits": 0}
        before = tuple(self.inventory.entries)
        evicted_before = len(self.inventory.evicted)
        cost.measure("maintenance", self.maintain, i, before)
        fallback_search = False
        previous = cost.measure("library_lookup", self.whole.get, assets.key)
        action = "conventional"
        program = None
        if previous is not None:
            options.append(previous)
            payload = cost.measure("library_lookup", (self.path / previous).read_bytes)
            require(digest(payload) == previous and previous in assets.options, "Unverified complete reuse")
            raw = previous
            action = "whole-program-reuse"
        elif cost.measure("invention_policy", synthesis_action, policy, forecast, 12_000_000,
                          0.40 * assets.options[conventional]["wire"] if not fallback else min(
                              0.40 * assets.options[conventional]["wire"],
                              0.4 * forecast.requests * (128 + 2 * forecast.latency_ns * forecast.bandwidth / 1e9) /
                              max(1, forecast.copies)), 25_000):
            action = "search"
            program, stats = cost.measure("enumeration_and_fitting", synthesize, assets.contract, self.inventory,
                                          arm == "forecast", BUDGET)
        elif policy == "forecast" and self.inventory.entries and forecast.copies * 150 * 1e9 / forecast.bandwidth > 4e6:
            action = "stop-after-fit"
            program, stats = cost.measure("enumeration_and_fitting", synthesize, assets.contract, self.inventory,
                                          arm == "forecast", BUDGET // 4, True)
        if program:
            try:
                raw, linked, links = assets.synth_record(program, self.inventory, cost)
            except ValueError as error:
                if "exceeds budget" not in str(error) and "budget exceeded" not in str(error):
                    raise
                fallback_search = True
            if raw is not None:
                options.append(raw)
                if arm == "complete":
                    self.whole[assets.key] = raw
                    cost.measure("artifact_retention", (self.path / raw).write_bytes, read_object(assets.root, raw))
                    if len(self.whole) > 12:
                        old = self.whole.pop(next(iter(self.whole)))
                        cost.measure("maintenance", (self.path / old).unlink, True)
                if policy in ("all", "threshold", "past", "forecast"):
                    proposals, rejected = cost.measure("extraction", verified_candidates, program,
                                                       self.inventory, assets.contract)
                    stats["unobserved_boundaries"] = rejected
                    for item, truth in proposals:
                        gain = self.previous.get(item.key, 0)
                        # Discount the marginal bytes at stake for future copies, with a rolling observed demand prior.
                        anticipated = self.history["thin"] / max(1, i)
                        predicted = ((0.75 + 2 * anticipated) *
                                     min(500, assets.options[conventional]["wire"] // 2) *
                                     forecast.copies * 1e9 / forecast.bandwidth - 8e6)
                        if cost.measure("retention_policy", retained_score, policy, complexity(item.expression),
                                        gain, predicted):
                            started = perf_counter_ns()
                            entry = self.inventory.insert(item, truth, assets.key, i, cost)
                            if entry:
                                row = cost.measure("artifact_retention", self.save, entry, assets.root)
                                entry.acquisition_ns = perf_counter_ns() - started
                                added.append({**row, "own_acquisition_ns": entry.acquisition_ns, "bytes": entry.size})
        chosen, remote_fallback = cost.measure("placement_selection", assets.choose, options, forecast, flexible)
        if links:
            action = "compose" if len(links) > 1 or stats["fits"] else "reuse-during-search"
            for key in links:
                if key in self.inventory.entries:
                    self.inventory.entries[key].hits += 1
        cost.measure("maintenance", self.maintain, i, before)
        disk_bytes = cost.measure("storage_accounting", lambda: sum(p.stat().st_size for p in self.path.iterdir()))
        if setup_ns:
            cost.wall["library_setup"] = setup_ns
        self._raw, self._chosen, self._conventional = raw, chosen, conventional
        return {"action": action, "chosen": chosen, "conventional": conventional, "portfolio": options,
                "candidate": raw, "linked": linked, "dependencies": links, "fallback": remote_fallback,
                "conventional_fallback": fallback, "search_exhausted_runtime_bound": fallback_search,
                "stats": stats, "added": added, "evicted": self.inventory.evicted[evicted_before:],
                "live": {key: entry.size for key, entry in self.inventory.entries.items()},
                "rejected_capacity": self.inventory.failures, "whole_size": len(self.whole),
                "whole_bytes": sum(assets.options[key]["size"] if key in assets.options else (self.path / key).stat().st_size
                                   for key in self.whole.values()),
                "retained_disk_bytes": disk_bytes,
                "acquisition_wall": cost.wall, "acquisition_cpu": cost.cpu}

    def observe(self, row, assets, demand):
        """Only completed episodes update the retrospective benefit proxy."""
        self.history["thin"] += demand.bandwidth <= 4000
        key = row["candidate"]
        if key and self.arm == "past" and assets.known(key, demand)[0]:
            def full_cost(option, local=False):
                sample = row["feedback"][option]
                if local:
                    return sample["activation_ns"] + demand.requests * (
                        sample["warm_ns"] + 2 * demand.latency_ns + 128 * 1e9 / demand.bandwidth
                    )
                return accounted(0, assets.options[option]["wire"], sample["activation_ns"],
                                 sample["warm_ns"], demand)["total_ns"]
            credit = (full_cost(row["conventional"], row["conventional_fallback"]) - full_cost(key)
                      - sum(row["acquisition_wall"].values()))
            row["observed_origin_credit_ns"] = credit
            if credit > 0:
                program = Program.load(read_object(assets.root, key), {})
                components, _ = verified_candidates(program, self.inventory, assets.contract)
                for item, _ in components:
                    self.previous[item.key] = credit


def operation(assets, key, actual, acquisition, fallback=False):
    sample = assets.measured[key]
    demand = actual if not fallback else type(actual)(actual.requests, bool(actual.requests), 0, actual.bandwidth,
                                                      0, actual.storage, actual.memory)
    row = accounted(acquisition, assets.options[key]["wire"], sample["activation_ns"], sample["warm_wall_ns"], demand)
    row["execution_cpu_ns"] = sample["warm_cpu_ns"] * demand.requests
    if fallback:
        # Local service is remote consumption over a modeled RPC edge. Charge round trips and minimum trace bytes.
        rpc_bytes = 128 * actual.requests
        overhead = actual.requests * 2 * actual.latency_ns + rpc_bytes * 1e9 / actual.bandwidth
        row["network_ns"] += overhead
        row["total_ns"] += overhead
        row["transfer_bytes"] += rpc_bytes
    return row


def verification_study(root, block, seed):
    """Time independently verified linked and unlinked roots and certificate enrollment."""
    from substrate.lifecycle import Certificates
    cases = {}
    for row in block:
        for data in row["arms"].values():
            if data["linked"]:
                cases.setdefault(data["linked"], (row["contract"], data["dependencies"]))
            if len(cases) >= 8:
                break
        if len(cases) >= 8:
            break
    results = {}
    for key, (contract_key, links) in cases.items():
        contract = Contract.deserialize(read_object(root, contract_key))
        blob = read_object(root, key)
        truth_paths = {item["blob"]: item["truth"] for row in block for data in row["arms"].values()
                       for item in data["added"]}
        closure = {dep: (read_object(root, dep), read_object(root, truth_paths[dep])) for dep in links}
        authority = Certificates()
        cost = Cost()
        for pair in closure.values():
            cost.measure("authority_enrollment", authority.admit, *pair)
        calls = [("full", verify_program, (contract, blob, closure.__getitem__)),
                 ("certificate", verify_with_certificates, (contract, blob, closure.__getitem__, authority))]
        Random(f"008/verify/{seed}/{key}").shuffle(calls)
        proofs = {}
        for label, call, args in calls:
            for _ in range(3):
                proofs[label] = cost.measure(label, call, *args)
        require(all(proofs["full"][field] == proofs["certificate"][field]
                    for field in ("logical_edges", "product_edges", "dependencies")), "Exact proofs disagree")
        results[key] = {"contract": contract_key, "links": links, "proofs": proofs, "wall": cost.wall, "cpu": cost.cpu}
    return results


def run_block(root, seed, regime, length, shared):
    from substrate.lifecycle import Demand

    block, assets_by_key, cases = [], shared, []
    with TemporaryDirectory(prefix="exp008-cache-", dir=ROOT) as temp:
        learners, setup = {}, {}
        for arm in ARMS:
            path = Path(temp) / arm
            path.mkdir()
            started = perf_counter_ns()
            learners[arm] = Learner(arm, path)
            setup[arm] = perf_counter_ns() - started if arm not in ("never", "reset", "complete") else 0
        seen = set()
        for i, (family, variant) in enumerate(schedule(seed, regime, length)):
            index = (family, variant)
            if index not in assets_by_key:
                assets_by_key[index] = TaskAssets(problem(family, seed, variant), seed + variant, root)
            assets = assets_by_key[index]
            forecast, actual = workload(seed, regime, i)
            arms = list(ARMS)
            Random(f"008/arm/{seed}/{regime}/{i}").shuffle(arms)
            rows = {}
            for arm in arms:
                rows[arm] = learners[arm].decide(assets, forecast, i, setup[arm] if i == 0 else 0, regime != "thin")
            block.append({"episode": i, "family": family, "variant": variant, "repeat": assets.key in seen,
                          "setup_ns": 0 if assets.key in seen else sum(assets.source_cost.wall.values()),
                          "contract": assets.key, "forecast": asdict(forecast), "actual": asdict(actual),
                          "arms": rows, "memory": memory()})
            seen.add(assets.key)
            cases.append(assets)
            observed = rows["past"]
            audited_options = (observed["candidate"], observed["conventional"])
            if audited_options[0]:
                probe = Cost()
                observed["feedback"] = {key: probe.measure("benefit_monitoring", assets.feedback_probe, key)
                                        for key in dict.fromkeys(audited_options)}
                observed["acquisition_wall"].update(probe.wall)
                observed["acquisition_cpu"].update(probe.cpu)
            for arm in arms:
                observer_cost = Cost()
                observer_cost.measure("benefit_feedback", learners[arm].observe, rows[arm], assets, actual)
                rows[arm]["acquisition_wall"].update(observer_cost.wall)
                rows[arm]["acquisition_cpu"].update(observer_cost.cpu)
        measurements = {}
        for assets in dict.fromkeys(cases):
            relevant = {key for row, asset in zip(block, cases) if asset is assets for data in row["arms"].values()
                        for key in data["portfolio"]}
            missing = relevant.difference(assets.measured)
            order = assets.measure(missing)
            measurements[assets.key] = {"controls": assets.controls, "options": assets.options, "order": order,
                                         "samples": assets.measured, "conventional_acquisition": assets.source_cost.wall,
                                         "conventional_acquisition_cpu": assets.source_cost.cpu,
                                         "job_seed": assets.seed}
        for row, assets in zip(block, cases):
            actual = Demand(**row["actual"])
            totals = []
            for data in row["arms"].values():
                key = data["chosen"]
                fallback = data["fallback"] or not assets.known(key, actual)[0]
                if fallback:
                    key = assets.controls[0]
                local = row["setup_ns"] + sum(data["acquisition_wall"].values())
                data["served"] = key
                data["cost"] = operation(assets, key, actual, local, fallback)
                control_key = data["conventional"]
                control_fallback = data["conventional_fallback"] or not assets.known(control_key, actual)[0]
                if control_fallback:
                    control_key = assets.controls[0]
                data["conventional_operation"] = operation(assets, control_key, actual, 0, control_fallback)
                for item in data["portfolio"]:
                    if assets.known(item, actual)[0]:
                        totals.append((operation(assets, item, actual, 0)["total_ns"], item))
            local = (operation(assets, assets.controls[0], actual, 0, True)["total_ns"], assets.controls[0])
            local_options = [local] if regime != "thin" or not totals else []
            row["oracle"] = min([*totals, *local_options])
            control_options = [(operation(assets, key, actual, 0)["total_ns"], key)
                               for key in assets.controls if assets.known(key, actual)[0]]
            row["conventional_hindsight"] = min(
                [*control_options, *([local] if regime != "thin" or not control_options else [])]
            )

    return {"seed": seed, "regime": regime, "episodes": block, "measurements": measurements,
            "verification": verification_study(root, block, seed)}


def component_ledger(blocks):
    history = {}
    for block in blocks:
        for arm in ARMS:
            current = {}
            for row in block["episodes"]:
                decision = row["arms"][arm]
                for dep in decision["dependencies"]:
                    entry = current[dep]
                    entry["search_reuses"] += 1
                    entry["first_contract_reuses"] += not row["repeat"]
                    entry["cross_family_reuses"] += entry["origin_family"] != row["family"] and not row["repeat"]
                    if decision["served"] != decision["candidate"]:
                        continue
                    entry["selected_reuses"] += 1
                    actual, conventional = decision["cost"], decision["conventional_operation"]
                    for metric in ("activation_ns", "execution_ns", "execution_cpu_ns", "network_ns", "transfer_bytes"):
                        entry["associated_operation_savings"][metric] += (
                            conventional[metric] - actual[metric]
                        ) / len(decision["dependencies"])
                for key in decision["evicted"]:
                    if key in current:
                        current.pop(key)["evicted_episode"] = row["episode"]
                for admitted in decision["added"]:
                    key = admitted["blob"]
                    entry = {**admitted, "seed": block["seed"], "regime": block["regime"],
                             "policy": arm, "origin_family": row["family"], "search_reuses": 0,
                             "selected_reuses": 0, "first_contract_reuses": 0,
                             "cross_family_reuses": 0, "evicted_episode": None, "byte_episodes": 0,
                             "associated_operation_savings": dict.fromkeys(
                                 ("activation_ns", "execution_ns", "execution_cpu_ns", "network_ns", "transfer_bytes"), 0)}
                    current[key] = entry
                    history[f"{block['seed']}/{block['regime']}/{arm}/{row['episode']}/{key}"] = entry
                for key, size in decision["live"].items():
                    current[key]["byte_episodes"] += size
    return history


def _comparison(blocks, policy, control, horizon, component="total_ns"):
    def cost(block, arm):
        return sum(row["arms"][arm]["cost"][component] for row in block["episodes"][:horizon])
    return exp006.paired([cost(b, policy) for b in blocks], [cost(b, control) for b in blocks])


@lru_cache(maxsize=16)
def draws(count):
    rng = Random(84101)
    return tuple(tuple(rng.choices(range(count), k=count)) for _ in range(4000))


def crossover(blocks, policy, control, horizon):
    first = None
    for stop in range(horizon, 0, -1):
        def cumulative(block, arm):
            return sum(row["arms"][arm]["cost"]["total_ns"] for row in block["episodes"][:stop])
        effects = [cumulative(b, policy) / cumulative(b, control) - 1 for b in blocks]
        if sorted(sum(effects[i] for i in indices) for indices in draws(len(effects)))[3899] >= 0:
            break
        first = stop
    return first


def summarize(blocks):
    out = {}
    for regime in REGIMES:
        matched = [block for block in blocks if block["regime"] == regime]
        if not matched:
            continue
        horizon = min(len(block["episodes"]) for block in matched)
        output = {"horizons": {}, "policies": {}, "verification": {}}
        for stop in sorted({horizon, *(n for n in HORIZONS if n <= horizon)}):
            output["horizons"][str(stop)] = {
                arm: {control: _comparison(matched, arm, control, stop) for control in ("never", "reset")}
                for arm in ARMS}
        for arm in ARMS:
            rows = [(row, row["arms"][arm]) for b in matched for row in b["episodes"]]
            phases = Counter()
            for _, data in rows:
                phases.update(data["acquisition_wall"])
            output["policies"][arm] = {
                "actions": dict(Counter(data["action"] for _, data in rows)),
                "queries": sum(data["stats"]["queries"] for _, data in rows),
                "fit_probes": sum(data["stats"]["fit_probes"] for _, data in rows),
                "field_fits": sum(data["stats"]["fits"] for _, data in rows),
                "first_contract_reuse": sum(bool(data["dependencies"]) and not row["repeat"] and row["family"] != "teach"
                                             for row, data in rows),
                "deployed_first_contract_reuse": sum(bool(data["dependencies"]) and not row["repeat"] and
                                                     row["family"] != "teach" and data["served"] == data["candidate"]
                                                     for row, data in rows),
                "bandwidth_prediction_errors": sum(row["actual"]["bandwidth"] != row["forecast"]["bandwidth"] for row, _ in rows),
                "demand_prediction_errors": sum(row["actual"] != row["forecast"] for row, _ in rows),
                "local_routes": sum(data["fallback"] for _, data in rows),
                "retained_disk_byte_episodes": sum(data["retained_disk_bytes"] for _, data in rows),
                "peak_disk_bytes": max(data["retained_disk_bytes"] for _, data in rows),
                "forecast_operation_misses": sum(data["served"] != row["oracle"][1] for row, data in rows),
                "library_peak": max(len(data["live"]) for _, data in rows),
                "library_byte_episodes": sum(sum(data["live"].values()) + data["whole_bytes"] for _, data in rows),
                "peak_accounted_library_bytes": max(sum(data["live"].values()) + data["whole_bytes"] for _, data in rows),
                "evictions": sum(len(data["evicted"]) for _, data in rows),
                "admissions": sum(len(data["added"]) for _, data in rows),
                "cost_components_ns": {key: sum(data["cost"][key] for _, data in rows)
                                       for key in ("acquisition_ns", "activation_ns", "execution_ns", "network_ns",
                                                   "execution_cpu_ns", "total_ns")},
                "transfer_bytes": sum(data["cost"]["transfer_bytes"] for _, data in rows),
                "acquisition_phases_ns": dict(phases),
                "relative_parameterized": _comparison(matched, "forecast", arm, horizon) if arm == "forecast-exact" else None,
                "sustained_crossover_episode": {
                    control: crossover(matched, arm, control, horizon)
                    if arm != control else None for control in ("never", "reset")},
            }
        full = [sum(row["wall"]["full"] for row in b["verification"].values()) for b in matched]
        cert = [sum(row["wall"]["certificate"] for row in b["verification"].values()) for b in matched]
        enrollment = [sum(row["wall"]["authority_enrollment"] for row in b["verification"].values()) for b in matched]
        if all(full):
            output["verification"] = {"steady": exp006.paired(cert, full),
                                      "including_enrollment": exp006.paired([a + e for a, e in zip(cert, enrollment)], full),
                                      "linked_roots": sum(len(b["verification"]) for b in matched)}
        output["conventional_hindsight_cost_ns"] = sum(r["conventional_hindsight"][0] for b in matched for r in b["episodes"])
        output["oracle_cost_ns"] = sum(r["oracle"][0] for b in matched for r in b["episodes"])
        output["useful_requests"] = sum(r["actual"]["requests"] for b in matched for r in b["episodes"])
        output["total_episodes"] = sum(len(b["episodes"]) for b in matched)
        out[regime] = output
    return out


def reference_tradeoffs():
    primary = ROOT / "exp007-evidence" / "held-out-001"
    cpu = ROOT / "exp007-evidence" / "cpu-001"
    data = []
    for seed in exp007.SEEDS:
        trial = next(t for t in exp006.read(primary / f"episodes-{seed}.json.gz")["trials"] if t["family"] == "relay")
        cpu_row = exp006.read(cpu / f"cpu-{seed}.json.gz")["profiles"]["idle"]["relay"]
        retained = exp007._compact_winner(trial, "components")
        conventional = exp007._strong_control(trial)
        variants = {}
        for key, label in ((retained, "retained"), (conventional, "compact"), (trial["controls"]["indexed"], "indexed")):
            artifact = trial["artifacts"][key]
            sample = trial["measurements"][key]["idle"]
            variants[label] = {"wire": artifact["wire_bytes"], "activation_ns": sample["cold_ns"],
                               "cpu_ns": median(r["cpu_ns"] / r["requests"] for r in cpu_row["samples"][key]),
                               "warm_wall_ns": median(r["wall_ns"] / r["requests"] for r in cpu_row["samples"][key]),
                               "process": sample["activated"]}
        data.append({"seed": seed, "extra_ns": trial["arms"]["components"]["elapsed_ns"], "variants": variants})
    sweep = []
    from itertools import product
    from substrate.lifecycle import Demand
    controls = ("compact", "indexed")
    for bandwidth, requests, starts, copies, latency, storage, ram in product(
        (4000, 125_000, 2_000_000), (16, 256, 4096), (1, 8), (1, 8, 24), (0, 9_000_000),
        (750, 32768), (24, 72)
    ):
        demand = Demand(requests, starts, copies, bandwidth, latency, storage, ram * 2**20)
        seeds = []
        for row in data:
            variants = row["variants"]
            selected = variants["retained"]
            feasible = {name: item for name, item in variants.items() if item["wire"] <= storage and
                        item["process"].get("private_commit", item["process"]["rss"]) <= ram * 2**20}
            available = [(accounted(0, item["wire"], item["activation_ns"], item["warm_wall_ns"], demand)["total_ns"], name)
                         for name in controls if (item := feasible.get(name))]
            if "retained" not in feasible or not available:
                seeds.append({"paired": False})
                continue
            baseline, name = min(available)
            control = variants[name]
            estimate = accounted(row["extra_ns"], selected["wire"], selected["activation_ns"],
                                 selected["warm_wall_ns"], demand)["total_ns"]
            floor = break_even(row["extra_ns"], (control["wire"] - selected["wire"]) * 1e9 / bandwidth,
                               selected["warm_wall_ns"] - control["warm_wall_ns"], requests,
                               control["activation_ns"] - selected["activation_ns"], starts)
            seeds.append({"paired": True, "control": name, "delta_ns": estimate - baseline, "min_copies": floor})
        sweep.append({"demand": asdict(demand), "seeds": seeds})
    return {"reference": data, "sweep": sweep}


def audit_episode(root, block):
    from substrate.lifecycle import Demand

    verified = set()
    samples = block["measurements"]
    seed, regime = block["seed"], block["regime"]
    prior = {arm: {} for arm in ARMS}
    synthesis_replayed = set()
    seen_contracts = set()
    family_schedule = schedule(seed, regime, len(block["episodes"]))
    for row, (family, variant) in zip(block["episodes"], family_schedule, strict=True):
        i = row["episode"]
        contract = problem(family, seed, variant)
        require(contract.key == row["contract"] and contract.serialize() == read_object(root, contract.key),
                "Task generator or contract mismatch")
        forecast, actual = workload(seed, regime, i)
        require(asdict(forecast) == row["forecast"] and asdict(actual) == row["actual"], "Demand replay mismatch")
        require(row["family"] == family and row["variant"] == variant
                and row["repeat"] == (contract.key in seen_contracts), "Task split or repetition differs")
        seen_contracts.add(contract.key)
        data = samples[contract.key]
        for key, sample in data["samples"].items():
            marker = (contract.key, key)
            if marker in verified:
                continue
            artifact = data["options"][key]
            blob = read_object(root, key)
            require(len(blob) == artifact["size"] and len(exp007._wire(blob)) == artifact["wire"], "Transferred bytes differ")
            if artifact["kind"] == "layout":
                loaded = load(blob, None)
                verify(contract, loaded)
                request = loaded.run
            else:
                proof = verify_program(contract, blob, unavailable)
                reported = artifact["proof"]
                require(all(proof[n] == reported[n] for n in ("dependencies", "logical_edges", "product_edges")),
                        "Root proof differs")
                request = program_loader(contract, blob)
            batch = jobs(contract, data["job_seed"], False)
            result = [request(*job) for job in batch]
            require(result == expected(contract, batch) and fingerprint(result) == sample["result"], "Service trace differs")
            verified.add(marker)
        for arm, action in row["arms"].items():
            old = prior[arm]
            links = action["dependencies"]
            assets = object.__new__(TaskAssets)
            assets.controls, assets.options, assets.measured = data["controls"], data["options"], data["samples"]
            if action["action"] in ("search", "compose", "reuse-during-search", "stop-after-fit"):
                inv = Inventory(8, 4096)
                for key, entry in old.items():
                    if arm.startswith("forecast") and i - entry["epoch"] >= 24 and not entry["protected"]:
                        continue
                    blob, truth = read_object(root, key), read_object(root, entry["truth"])
                    inv.insert(Component.load(blob), truth, entry["source"], entry["epoch"], Cost(), entry["protected"])
                limited = action["stats"].get("limited", False)
                replay_label = (contract.key, tuple(inv.entries), arm == "forecast", limited)
                if replay_label not in synthesis_replayed:
                    proposed, stats = synthesize(contract, inv, arm == "forecast", BUDGET // 4 if limited else BUDGET, limited)
                    require(all(value == action["stats"].get(k) for k, value in stats.items()), "Search replay differs")
                    if proposed is not None and not action["search_exhausted_runtime_bound"]:
                        require(digest(proposed.serialize()) == (action["linked"] or action["candidate"]),
                                "Synthesized structure does not replay")
                    synthesis_replayed.add(replay_label)
            if action["linked"]:
                require(all(key in old for key in links), "Future, absent or evicted dependency")
                closure = {key: (read_object(root, key), read_object(root, old[key]["truth"])) for key in links}
                marker = (contract.key, action["linked"])
                if marker not in verified:
                    verify_program(contract, read_object(root, action["linked"]), closure.__getitem__)
                    verified.add(marker)
            for key in action["evicted"]:
                if key in old:
                    require(not old[key]["protected"], "Protected eviction")
                    old.pop(key)
            for entry in action["added"]:
                key = entry["blob"]
                proof = verify_component(read_object(root, key), read_object(root, entry["truth"]))
                require(proof == entry["proof"] and entry["source"] == contract.key and entry["epoch"] == i,
                        "Retained proof or provenance differs")
                if key in action["live"]:
                    old[key] = entry
            require(set(action["live"]) == set(old) and sum(action["live"].values()) <= 4096 and len(old) <= 8,
                    "Inventory or occupancy differs")
            require(assets.choose(action["portfolio"], forecast, regime != "thin") ==
                    (action["chosen"], action["fallback"]), "Forecast selection differs")
            key = action["chosen"]
            fallback = action["fallback"] or not assets.known(key, actual)[0]
            if fallback:
                key = assets.controls[0]
            cost = operation(assets, key, actual, row["setup_ns"] + sum(action["acquisition_wall"].values()), fallback)
            require(key == action["served"] and cost == action["cost"], "Lifecycle arithmetic differs")
    return len(verified)


def run(root, split, length, shard):
    root.mkdir()
    (root / "objects").mkdir()
    history = exp008_profile.history()
    require(history["exp007_snapshot"] == PAST, "Historical Experiment 007 changed")
    host = host_info()
    cpus = affinity()
    cpus = cpus[::2] if len(cpus) >= 8 else cpus
    set_affinity([cpus[shard[0] % len(cpus)]])
    seeds = (SEEDS if split == "held-out" else DEVELOPMENT)[shard[0]::shard[1]]
    exp006.write(root / "environment.json", {"history": history, "host": host, "split": split, "seeds": seeds,
                                           "length": length, "shard": shard, "selected_cpu": affinity()[0], "resource_budget": BUDGET, "energy": None,
                                           "source": {path: digest((ROOT / path).read_bytes()) for path in SOURCES}})
    blocks = []
    for seed in seeds:
        shared = {}
        for regime in REGIMES:
            block = run_block(root, seed, regime, length, shared)
            exp006.write(root / f"{seed}-{regime}.json.gz", block)
            blocks.append(block)
            print(f"Completed {seed}/{regime}", flush=True)
    exp006.write(root / "summary.json", summarize(blocks))
    exp006.write(root / "component-ledger.json.gz", component_ledger(blocks))
    exp006.write(root / "reference-tradeoffs.json.gz", reference_tradeoffs())
    exp006.write(root / "manifest.json", exp006.directory_manifest(root))


def audit(root):
    expect = exp006.read(root / "manifest.json")
    require(exp006.directory_manifest(root) == expect, "Evidence manifest mismatch")
    env = exp006.read(root / "environment.json")
    require(exp008_profile.history() == env["history"] and env["history"]["exp007_snapshot"] == PAST,
            "Historical evidence differs")
    require(all(digest((ROOT / path).read_bytes()) == key for path, key in env["source"].items()),
            "Executable study source differs")
    blocks = []
    for seed in env["seeds"]:
        for regime in REGIMES:
            block = exp006.read(root / f"{seed}-{regime}.json.gz")
            blocks.append(block)
            print(f"Audited {seed}/{regime}, {audit_episode(root, block)} exact artifact checks", flush=True)
    require(summarize(blocks) == exp006.read(root / "summary.json"), "Paired summary replay mismatch")
    require(component_ledger(blocks) == exp006.read(root / "component-ledger.json.gz"), "Component ledger differs")
    require(reference_tradeoffs() == exp006.read(root / "reference-tradeoffs.json.gz"), "Reference sweep differs")
    print(f"Verified {len(expect)} evidence files", flush=True)


def join(root, shards):
    from shutil import copyfile
    manifests = [exp006.read(folder / "manifest.json") for folder in shards]
    require(all(exp006.directory_manifest(folder) == manifest for folder, manifest in zip(shards, manifests)),
            "Shard manifest mismatch")
    environments = [exp006.read(folder / "environment.json") for folder in shards]
    env = environments[0]
    for other in environments[1:]:
        require(all(env[key] == other[key] for key in ("source", "history", "length", "split")), "Shard design differs")
    seeds = sorted(seed for row in environments for seed in row["seeds"])
    require(seeds == list(SEEDS if env["split"] == "held-out" else DEVELOPMENT), "Incomplete or overlapping shards")
    root.mkdir()
    (root / "objects").mkdir()
    for folder in shards:
        for path in (folder / "objects").iterdir():
            target = root / "objects" / path.name
            if not target.exists():
                copyfile(path, target)
            require(digest(target.read_bytes()) == path.name, "Joined object address differs")
        for path in folder.glob("*.json.gz"):
            if path.name[0].isdigit():
                copyfile(path, root / path.name)
    blocks = [exp006.read(root / f"{seed}-{regime}.json.gz") for seed in seeds for regime in REGIMES]
    env.update({"seeds": seeds, "shard": None, "selected_cpu": None,
                "shard_manifests": {folder.name: digest((folder / "manifest.json").read_bytes()) for folder in shards},
                "shard_cpus": [row["selected_cpu"] for row in environments]})
    exp006.write(root / "environment.json", env)
    exp006.write(root / "summary.json", summarize(blocks))
    exp006.write(root / "component-ledger.json.gz", component_ledger(blocks))
    exp006.write(root / "reference-tradeoffs.json.gz", reference_tradeoffs())
    exp006.write(root / "manifest.json", exp006.directory_manifest(root))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("run", "verify", "join"))
    parser.add_argument("root", type=Path)
    parser.add_argument("--split", choices=("validation", "held-out"), default="held-out")
    parser.add_argument("--length", type=int, choices=(12, 36, 72), default=72)
    parser.add_argument("--shard", default="0/1")
    parser.add_argument("--parts", type=Path, nargs="*")
    args = parser.parse_args()
    if args.command == "run":
        index, total = map(int, args.shard.split("/"))
        require(0 <= index < total <= 8, "Invalid shard")
        run(args.root, args.split, args.length, (index, total))
    elif args.command == "join":
        join(args.root, args.parts)
    else:
        audit(args.root)


if __name__ == "__main__":
    main()


