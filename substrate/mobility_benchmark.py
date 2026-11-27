"""Matched mobility decisions and execution ledger replay."""

from collections import Counter
from dataclasses import replace
from random import Random
from statistics import median
from time import perf_counter_ns, process_time_ns

from .computation import require
from .mobility import (
    Artifact, CONTROL_BYTES, DemandHistory, Destination, EXISTING as TRANSFER, Link, NEW, Plan,
    REMOTE, RUNTIME_BYTES, Resources, TIMEOUT, Work, congestion, coordinate, local_cost,
    offer_cost, ranked, remote_cost, reserve_link, total,
)
from .mobility_study import HORIZONS, plan_profile, stream

POLICIES = ("always-remote", "always-transfer", "always-synthesize", "static", "reactive",
            "conventional", "forecast", "learned", "decentralized-stale", "centralized")
CONTROL = ("always-remote", "always-transfer", "always-synthesize", "static", "conventional", "forecast")
SHADOW = "hindsight"
KNOWN = ("indexed", "compact-control", "projected")
MAX_SOURCE_BYTES = 8192
MAX_SOURCE_ENTRIES = 6


class Catalog:
    """Bounded in-process cache of previously verified executable source records."""

    def __init__(self):
        self.source = {}

    def keep(self, identity, artifact):
        if artifact.wire > MAX_SOURCE_BYTES:
            return False
        self.source.pop(identity, None)
        self.source[identity] = artifact
        while len(self.source) > MAX_SOURCE_ENTRIES or self.occupancy > MAX_SOURCE_BYTES:
            del self.source[next(iter(self.source))]
        return True

    @property
    def occupancy(self):
        return sum(entry.wire for entry in self.source.values())


def startup(key, portfolios):
    return Artifact(**portfolios[key]["candidates"]["indexed"]["artifact"])


def prediction(profile, known, indexed, priors):
    best_wire = min(known, key=lambda item: item.wire)
    gauges = priors[profile]["projected" if best_wire.key == known[2].key else "layout"]
    return Artifact(f"proposal/{profile}", "ir",
                    max(100, round(best_wire.wire * gauges["size_ratio"])),
                    max(200, round(best_wire.expanded * gauges["expanded_ratio"])),
                    round(best_wire.admission * gauges["admission_ratio"]), round(best_wire.activation * 0.4),
                    round(indexed.request * gauges["runtime_ratio"]), indexed.cpu,
                    gauges["acquisition_ns"])


def prior_calibration(portfolios):
    out = {}
    for profile in ("compact", "compute"):
        groups = {"projected": [], "layout": []}
        for row in portfolios.values():
            if row["task"][1] == "reserve":
                continue
            a = Artifact(**row["candidates"][profile]["artifact"])
            known = [Artifact(**row["candidates"][label]["artifact"]) for label in KNOWN]
            best = min(known, key=lambda item: item.wire)
            groups["projected" if best.key == known[2].key else "layout"].append((a, best, known[0]))
        out[profile] = {}
        for group, rows in groups.items():
            # Optimistic size estimate for an economic probe, with an uncertainty
            # margin and a second comparison after the measured acquisition.
            out[profile][group] = {
                "size_ratio": min(a.wire / best.wire for a, best, _ in rows) + 0.08,
                "expanded_ratio": median(a.expanded / best.expanded for a, best, _ in rows),
                "admission_ratio": median(a.admission / max(1, best.admission) for a, best, _ in rows),
                "runtime_ratio": median(a.request / max(1, indexed.request) for a, _, indexed in rows),
                "acquisition_ns": int(median(a.discovery for a, _, _ in rows))}
    return out


def timed(function, override):
    if override is not None:
        return function(), override
    wall, cpu = perf_counter_ns(), process_time_ns()
    result = function()
    return result, [perf_counter_ns() - wall, process_time_ns() - cpu]


class Client:
    def __init__(self, reserve=()):
        self.cache = Destination(reserve)
        self.history = DemandHistory()
        self.catalog = Catalog()
        self.last_link = None
        self.local_tasks = {}

    def choices(self, case, known, link, prior, policy, node):
        mode = policy if policy in ("static", "reactive", "learned") else "forecast"
        hint, uncertainty = self.history.forecast(case.hint, case.context, mode)
        index = known[0]
        proposals = []
        remote = Plan(REMOTE, index, reserve=not link.up and case.task[1] == "reserve" and node == 1)
        if policy == "always-remote":
            self.last_link = case.public
            return [remote], case.hint, 0
        if link.up or remote.reserve:
            proposals.append(remote)
        known = self.available(case.task, known)
        for artifact in {a.key: a for a in known}.values():
            resident = self.cache.resident(artifact)
            if resident or (link.up and self.cache.can_fit(artifact, case.resources)):
                proposals.append(Plan(TRANSFER, artifact, resident))

        profile = plan_profile(replace(case, public=link))
        existing = self.catalog.source.get((case.task, profile))
        resident_synth = next((a for a in known if self.local_tasks.get(a.key) == (case.task, profile)), None)
        existing = existing or resident_synth
        if policy not in ("conventional", "always-transfer") and existing is None:
            placeholder = prediction(profile, known, index, prior)
            fresh = Plan(NEW, placeholder, profile=profile)
            if policy == "always-synthesize" or (link.up and self.cache.can_fit(placeholder, case.resources)):
                proposals.append(fresh)
        if not proposals:
            proposals = [remote]

        if policy == "always-transfer":
            choices = [p for p in proposals if p.strategy == TRANSFER] or [remote]
        elif policy == "always-synthesize":
            chosen = [p for p in proposals if p.strategy == NEW or (existing and p.artifact.key == existing.key
                                                                   and p.strategy == TRANSFER)]
            choices = chosen or [p for p in proposals if p.strategy != NEW] or [remote]
        else:
            choices = ranked(proposals, hint, link, case.resources, uncertainty)
        self.last_link = case.public
        return choices, hint, uncertainty

    def available(self, task, known):
        return [*known, *(artifact for (key, _), artifact in self.catalog.source.items() if key == task),
                *(self.cache.slots[key] for key, (owner, _) in self.local_tasks.items()
                  if owner == task and key in self.cache.slots)]

    def prune(self, resources):
        self.cache.shrink(resources)
        self.local_tasks = {key: identity for key, identity in self.local_tasks.items() if key in self.cache.slots}

    def retain(self, case, actual, baseline, projected_work, known_link, profile):
        # Rank relative to the conventional decision-time alternative. No future demand is visible here.
        if case.tenure < 2:
            return False
        fresh = Plan(TRANSFER, actual)
        best = min(offer_cost(candidate, projected_work, known_link, case.resources) for candidate in baseline)
        economics = best - offer_cost(fresh, projected_work, known_link, case.resources)
        return economics > 0 and self.catalog.keep((case.task, profile), actual)


def fallback(client, case, known, projection):
    usable = [Plan(TRANSFER, a, True) for a in known if client.cache.resident(a)]
    if not case.link.up and case.task[1] == "reserve" and not usable:
        return Plan(REMOTE, known[0], reserve=True)
    if usable:
        return min(usable, key=lambda p: offer_cost(p, projection, case.link, case.resources))
    return Plan(REMOTE, known[0])


def execute(client, case, picked, assets, known, projection, link, arm):
    ledger = Counter()
    plan = picked
    retain = False
    if plan.strategy == NEW:
        candidate = assets[plan.profile]
        artifact = Artifact(**candidate["artifact"])
        ledger["discovery"] += artifact.discovery
        ledger["discovery_cpu"] += sum(candidate["discovery_cpu"].values())
        ledger["origin_proof"] += candidate["discovery_wall"]["origin_verification"]
        ledger["evaluations"] += sum(field["queries"] for field in candidate["attempt"]["fields"])
        plan = Plan(NEW, artifact, client.cache.resident(artifact), profile=picked.profile)
        known_plans = [Plan(REMOTE, known[0]), *(Plan(TRANSFER, item, client.cache.resident(item))
                       for item in known if client.cache.can_fit(item, case.resources) and
                       (link.up or client.cache.resident(item)))]
        incumbent = min(known_plans, key=lambda p: offer_cost(p, projection, link, case.resources))
        if not plan.cached and not client.cache.can_fit(artifact, case.resources):
            ledger["infeasible"] += 1
            plan = incumbent
        elif (arm != "always-synthesize" and
              offer_cost(replace(plan, strategy=TRANSFER), projection, link, case.resources) >=
              offer_cost(incumbent, projection, link, case.resources)):
            ledger["synthesis_declined"] += 1
            plan = incumbent
        else:
            retain = client.retain(case, artifact, known_plans, projection, link, picked.profile)
    if not case.link.up and not plan.cached and not plan.reserve:
        ledger["interruption"] += TIMEOUT if link.up else 0
        ledger["bytes"] += 60 if link.up else 0
        plan = fallback(client, case, client.available(case.task, known), projection)

    active = case.link
    if plan.reserve:
        active = reserve_link()
        ledger["reserve_uses"] += 1
    elif not active.up and not plan.cached:
        ledger["interruption"] += active.repair_ns
        ledger["deferred"] += case.actual.requests
        active = replace(active, up=True)

    if plan.strategy == REMOTE:
        ledger.update(remote_cost(case.actual, active, plan.artifact))
    else:
        # Charge one semantic proof for each first destination installation, including reinstallation.
        ledger.update(local_cost(case.actual, active, case.resources, replace(plan, strategy=TRANSFER)))
        require(client.cache.install(plan.artifact, case.resources), "Capacity or custody violation")
        require(client.cache.occupancy <= case.resources.storage, "Storage overrun")
        ledger["reuse" if plan.cached else "installs"] += 1
        if plan.strategy == NEW:
            client.local_tasks[plan.artifact.key] = (case.task, picked.profile)
    return plan, dict(ledger), retain


def ideal(case, known, assets):
    """Independent per-episode lower bound, allowing free feasible residency and an up link."""
    clean = replace(case.link, queue_ns=0)
    costs = [offer_cost(Plan(REMOTE, known[0]), case.actual, clean, case.resources)]
    if case.task[1] == "reserve":
        costs.append(offer_cost(Plan(REMOTE, known[0], reserve=True), case.actual, clean, case.resources))
    for item in assets.values():
        artifact = Artifact(**item["artifact"])
        if (artifact.wire <= case.resources.storage and
                RUNTIME_BYTES + artifact.working <= case.resources.memory):
            costs.append(offer_cost(Plan(TRANSFER, artifact, True), case.actual, clean, case.resources))
    return min(costs)


def run_block(seed, regime, length, held, portfolios, prior, sealed=None):
    root = startup((seed, "reserve", 0), portfolios)
    states = {arm: [Client((root,)), Client()] for arm in (*POLICIES, SHADOW)}
    block = []
    rng = Random(f"009/policy-order/{seed}/{regime}")
    for i, cases in enumerate(stream(seed, regime, length, held)):
        offers = [portfolios[case.task]["candidates"] for case in cases]
        known_sets = [[Artifact(**items[label]["artifact"]) for label in KNOWN] for items in offers]
        lower = [ideal(case, known, assets) for case, known, assets in zip(cases, known_sets, offers, strict=True)]
        row = {"work": sum(case.actual.requests for case in cases), "context": cases[0].context,
               "oracle_lower_ns": sum(lower), "arms": {}}
        order = list(POLICIES)
        rng.shuffle(order)
        order.append(SHADOW)
        for arm in order:
            clients = states[arm]
            prior_rows = sealed[i]["arms"][arm] if sealed is not None else [None, None]
            links = [case.link if arm == SHADOW else
                     client.last_link if arm == "decentralized-stale" and client.last_link else case.public
                     for client, case in zip(clients, cases, strict=True)]
            choices, forecasts, uncertainty, setup_times = [], [], [], []

            for node, (client, case, known, link, prev) in enumerate(zip(clients, cases, known_sets, links, prior_rows, strict=True)):
                def decide():
                    client.prune(case.resources)
                    if arm == SHADOW:
                        options, _, _ = client.choices(case, known, link, prior, "conventional", node)
                        if link.up:
                            for profile in ("compact", "compute"):
                                artifact = Artifact(**offers[node][profile]["artifact"])
                                if client.cache.can_fit(artifact, case.resources):
                                    options.append(Plan(NEW, artifact, client.cache.resident(artifact), profile=profile))
                        return options, case.actual, 0
                    return client.choices(case, known, link, prior, arm, node)
                (options, forecast, risk), timing = timed(decide, prev["timing"][0] if prev else [0, 0] if arm == SHADOW else None)
                choices.append(options)
                forecasts.append(forecast)
                uncertainty.append(risk)
                setup_times.append(timing)
            exchange = arm == "centralized" and all(link.up for link in links)
            centralized = exchange and all(case.link.up for case in cases)
            resources = [case.resources for case in cases]
            def select():
                if centralized or (arm == SHADOW and all(link.up for link in links)):
                    return coordinate(choices, forecasts, links, resources)
                return [min(options, key=lambda plan: offer_cost(plan, work, link, res))
                        for options, work, link, res in zip(choices, forecasts, links, resources, strict=True)]
            picked, selection = timed(select, prior_rows[0]["selection"] if prior_rows[0] else [0, 0] if arm == SHADOW else None)
            output, operational = [], []
            for node, (client, case, selected, assets, known, forecast, link, prev) in enumerate(zip(
                    clients, cases, picked, offers, known_sets, forecasts, links, prior_rows, strict=True)):
                def complete():
                    result = execute(client, case, selected, assets, known, forecast, link, arm)
                    client.history.observe(case.hint, case.context, case.actual, arm)
                    return result
                (served, cost, kept), bookkeeping = timed(complete, prev["timing"][1] if prev else [0, 0] if arm == SHADOW else None)
                operational.append(served)
                cost["decision"] = setup_times[node][0] + selection[0] // 2
                cost["decision_cpu"] = setup_times[node][1] + selection[1] // 2
                cost["management"], cost["management_cpu"] = bookkeeping
                if exchange:
                    sent = CONTROL_BYTES if centralized else 60
                    cost["coordination_bytes"] = sent
                    cost["coordination_network"] = case.link.serialize(sent) + (case.link.rtt_ns if centralized else TIMEOUT)
                    cost["network"] = cost.get("network", 0) + cost["coordination_network"]
                    cost["bytes"] = cost.get("bytes", 0) + sent
                output.append({"picked": selected.strategy, "served": served.strategy, "key": served.artifact.key,
                               "profile": selected.profile, "cached": served.cached, "cost": cost,
                               "kept": kept, "requests": case.actual.requests, "task": list(case.task),
                               "forecast": forecast.requests, "uncertainty": uncertainty[node],
                               "context": case.context,
                               "timing": [setup_times[node], bookkeeping], "selection": selection,
                               "storage": client.cache.occupancy, "source_storage": client.catalog.occupancy,
                               "reserve": sorted(client.cache.protected), "observed_bandwidth": link.bandwidth,
                               "link_bandwidth": case.link.bandwidth, "observed_up": link.up, "up": case.link.up})
            waits = congestion(operational, [case.actual for case in cases], [case.link for case in cases])
            for entry, wait in zip(output, waits, strict=True):
                entry["cost"]["contention"] = wait
                entry["cost"]["queue"] = entry["cost"].get("queue", 0) + wait
                entry["total_ns"] = total(entry["cost"])
            require(all(entry["total_ns"] >= lower[j] for j, entry in enumerate(output)), "Oracle bound violated")
            require(set(clients[0].cache.protected) == {root.key} and not clients[1].cache.protected,
                    "Protected reserve moved")
            row["arms"][arm] = output
        block.append(row)
    return block


def report(blocks, paired):
    def rows(block, arm, horizon):
        return [entry for step in block[:horizon] for entry in step["arms"][arm]]

    report = {"horizons": {}, "policies": {}}
    length = len(blocks[0])
    for horizon in sorted({length, *(n for n in HORIZONS if n <= length)}):
        totals = {arm: [sum(line["total_ns"] for line in rows(block, arm, horizon)) for block in blocks] for arm in (*POLICIES, SHADOW)}
        report["horizons"][str(horizon)] = {
            arm: {baseline: paired(values, totals[baseline]) for baseline in CONTROL if arm != baseline}
            for arm, values in totals.items()}
    for arm in (*POLICIES, SHADOW):
        data = [line for block in blocks for line in rows(block, arm, length)]
        ledgers = Counter()
        for line in data:
            ledgers.update(line["cost"])
        count = Counter(line["served"] for line in data)
        attempted = Counter(line["picked"] for line in data)
        oracle = sum(step["oracle_lower_ns"] for block in blocks for step in block)
        report["policies"][arm] = {
            "verified_equivalent_requests": sum(row["requests"] for row in data), "path_count": dict(count),
            "attempted": dict(attempted), "cost": dict(ledgers), "total_ns": total(ledgers),
            "oracle_lower_ns": oracle, "gap_ns": total(ledgers) - oracle,
            "max_storage": max(r["storage"] for r in data), "max_source_storage": max(r["source_storage"] for r in data),
            "request_forecast_mae": sum(abs(r["forecast"] - r["requests"]) for r in data) / len(data),
            "abstentions_high_uncertainty": sum(r["uncertainty"] >= 0.30 and r["picked"] != NEW for r in data),
            "source_retained": sum(r["kept"] for r in data)}
    return report


def sensitivity(portfolios):
    from itertools import product
    rows = []
    for bw, rtt, pad, n, extra_start, cpu, mem, disk, proof, down in product(
            (4000, 175_000, 4_000_000), (220_000, 9_000_000), (48, 768), (4, 96, 768),
            (1, 6), (70, 420), (44_000, 512_000), (1200, 6500), (1, 3), (False, True)):
        link = Link(bw, rtt, 100_000, 0, not down, 150_000_000 if down else 0)
        resources = Resources(disk, RUNTIME_BYTES + mem, cpu)
        work = Work(n, pad // 2, pad - pad // 2, extra_start)
        winners = Counter()
        for row in portfolios:
            items = {label: Artifact(**info["artifact"]) for label, info in row["candidates"].items()}
            remote = offer_cost(Plan(REMOTE, items["indexed"]), work, link, resources)
            candidates = [(remote, REMOTE)]
            if not down:
                for label, artifact in items.items():
                    if artifact.wire <= disk and artifact.working <= mem:
                        plan = Plan(TRANSFER if label in KNOWN else NEW, replace(artifact, admission=artifact.admission * proof))
                        candidates.append((offer_cost(plan, work, link, resources), plan.strategy))
            winners[min(candidates)[1]] += 1
        rows.append({"bandwidth": bw, "rtt": rtt, "payload": pad, "requests": n, "starts": extra_start,
                     "cpu_factor": cpu, "available_artifact_memory": mem, "storage": disk,
                     "proof_factor": proof, "origin_down": down, "cold_winners_after_repair" if down else "winners": dict(winners)})
    return rows

