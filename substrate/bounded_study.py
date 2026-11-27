"""Matched workloads, independent physical calibration, and priced placement."""

from collections import OrderedDict
from dataclasses import asdict, dataclass
from functools import lru_cache
from itertools import product
from random import Random
from statistics import median
from time import perf_counter_ns, process_time_ns

from . import bounded_ir as ir
from .bounded_contracts import Authority, Contract, Mismatch, SCALAR_NAMES, behavioral_digest
from .bounded_native import conventional, portable
from .bounded_search import BUDGET, Enumerator, Problem, census, search
from .computation import require
from .lifecycle import Cost
from .machine import canonical_json, digest
from .mobility import (EXISTING, REMOTE, RUNTIME_BYTES, Artifact, Link, Plan, Resources, Work,
                       local_cost, remote_cost, total)


SEEDS = (1009, 1013, 1019, 1021, 1031, 1033, 1039, 1049)
DEVELOPMENT = (991,)
HORIZONS = (12, 36, 72, 120)
ARMS = ("conventional", "fixed", "transform", "fresh", "complete", "history", "structural", "combined", "selective")
TRAINING = (("numeric", 0, "clip"), ("numeric", 0, "distance"))
PILOT = (("numeric", 0, "wrap"), ("numeric", 0, "product"))
FRAME = {"numeric": (2, 1), "stream": (3, 1), "record": (3, 1), "graph": (3, 1)}
SOURCES_LIMIT = 16


@dataclass(frozen=True)
class Episode:
    task: tuple
    examples: int
    work: Work
    link: Link
    resources: Resources
    context: str
    reboot: bool


def tasks(pilot=False):
    rule_set = ("wrap", "product", "xor") if pilot else SCALAR_NAMES
    layouts = (3,) if pilot else (0, 1, 2)
    # The saturation/distance curricula never expose a stream, record or graph solution.
    return (*(PILOT if pilot else TRAINING),
            *((f, i, r) for f, i, r in product(("stream", "record"), layouts, rule_set)),
            *(("graph", i, "reach") for i in ((0,) if pilot else (1, 2, 3))))


def split():
    development = {behavioral_digest(Contract(*row)) for row in tasks(True)}
    final = {behavioral_digest(Contract(*row)) for row in tasks()}
    require(len(development) == len(tasks(True)) and len(final) == len(tasks()) and not development & final,
            "Behavioral overlap in the train or held-out split")
    return {"pilot": sorted(development), "held": sorted(final), "numeric_training": list(TRAINING)}


def stream(seed, length, pilot=False):
    rng = Random(seed)
    catalog = tasks(pilot)
    streams = [t for t in catalog if t[0] == "stream"]
    records = [t for t in catalog if t[0] == "record"]
    graphs = [t for t in catalog if t[0] == "graph"]
    hot = {}
    for i in range(length):
        phase = (3 * i // length) % 3
        family = rng.choices(("stream", "record", "graph"), ((6, 3, 1), (3, 6, 2), (4, 4, 3))[phase])[0]
        inventory = {"stream": streams, "record": records, "graph": graphs}[family]
        if i < 2:
            task = (PILOT if pilot else TRAINING)[i]
        else:
            # A change in locality and episode sizes is independent of operator semantics.
            if family not in hot or rng.random() < (0.60, 0.35, 0.75)[phase]:
                hot[family] = rng.choice(inventory)
            task = hot[family]
        bandwidth, rtt, queue, storage, memory, cpu = (
            (6_000, 1_200_000, 300_000, 1250, 50_000, 100),
            (20_000_000, 8_000, 0, 4096, 28_000, 155),
            (260_000, 450_000, 150_000, 1900, 14_000, 70),
        )[phase]
        samples = ((4, 16, 96), (1, 2, 6), (24, 96, 384))[phase]
        requests = rng.choice(samples) if i >= 2 else 16
        src, dst = FRAME[task[0]]
        link = Link(bandwidth, rtt, queue, 0)
        resources = Resources(storage, RUNTIME_BYTES + memory, cpu)
        yield Episode(task, rng.randrange(1, 2**32), Work(requests, src, dst, 1), link, resources,
                      ("thin", "fast", "bulk")[phase], i > 1 and (i % 17 == 0 or phase != 3 * (i - 1) // length % 3))


@dataclass(frozen=True)
class Profile:
    blob: str
    dependencies: tuple
    root_wire: int
    package_wire: int
    expanded: int
    proof: dict
    times: dict
    cpu: dict
    checked_requests: int
    cpu_service_requests: int
    trace: str

    def artifact(self):
        return Artifact(self.blob, "bounded", self.package_wire, self.expanded, self.times["admission"],
                        self.times["activation"], self.times["request"], self.cpu["request"],
                        admission_cpu=self.cpu["admission"], activation_cpu=self.cpu["activation"])

    @property
    def scratch(self):
        # Simulated budget envelope. Host process memory is measured independently.
        return 768 + 9 * self.expanded


def observed_trace(contract, key):
    points = list(contract.points())
    rng = Random(int(key[:12], 16) ^ 0x2B0138)
    trace = tuple(rng.choices(points, k=96))
    correct = tuple(contract.reference(*point) for point in trace)
    return trace, correct


def admit(contract, blob, dependencies, wire_encode):
    return Authority(0).admit(contract, wire_encode(blob), digest(blob), dependencies.__getitem__, portable)


def activate(contract, blob, dependencies):
    return ir.load(blob, contract.key, *contract.signature, lambda key: dependencies[key].blob, portable)


def _timed_run(evaluate, trace, check):
    wall, cpu = perf_counter_ns(), process_time_ns()
    observed = tuple(evaluate(*p) for p in trace)
    timing = (perf_counter_ns() - wall, process_time_ns() - cpu)
    require(observed == check, "Physical benchmark produced an incorrect result")
    return timing


def physical_profile(contract, blob, deps, wire_encode, proof=None):
    phase = Cost()
    wire = phase.measure("encoding", wire_encode, blob)
    require(proof is None or proof["artifact"] == digest(blob), "Profile mismatched discovery proof")
    proof = phase.measure("admission", Authority(0).admit, contract, wire, digest(blob), deps.__getitem__, portable)
    benchmark = []
    for _ in range(7):
        timer = Cost()
        evaluate = timer.measure("activation", activate, contract, blob, deps)
        benchmark.append((timer.wall["activation"], timer.cpu["activation"]))
    key = digest(blob)
    trace, check = observed_trace(contract, key)
    # Repeat long enough to cross the Windows process CPU clock tick, with an explicit cap.
    elapsed_cpu = requests = 0
    warm_wall = []
    wall, cpu = _timed_run(evaluate, trace, check)
    cold_wall = wall
    while (elapsed_cpu < 31_250_000 or len(warm_wall) < 5) and len(warm_wall) < 512:
        wall, cpu = _timed_run(evaluate, trace, check)
        warm_wall.append(wall)
        elapsed_cpu += cpu
        requests += len(trace)
    packaged = len(wire) + sum(len(wire_encode(deps[key].serialize())) for key in sorted(deps))
    expanded = len(blob) + sum(len(leaf.serialize()) for leaf in deps.values())
    return Profile(key, tuple(sorted(deps)), len(wire), packaged, expanded, proof,
                   {**phase.wall, "activation": int(median(p[0] for p in benchmark)),
                    "request": int(median(warm_wall) / len(trace)), "first_batch": cold_wall},
                   {**phase.cpu, "activation": int(sum(p[1] for p in benchmark) / len(benchmark)),
                    "request": elapsed_cpu // requests}, requests + len(trace), requests,
                   digest(canonical_json((trace, check))))


class Portfolio:
    """A calibration cache for the experiment. Every charged path has its own ledger."""

    def __init__(self, wire_encode, store, measurements=None, read=None):
        self.wire_encode, self.store, self.read = wire_encode, store, read
        self.measured = {} if measurements is None else measurements
        self.audit = measurements is not None
        self.checked = set()
        self.control = {}

    def profile(self, contract, blob, deps):
        key = digest(blob)
        if key not in self.measured:
            require(not self.audit, "Replay reached an unmeasured executable")
            require(self.store(blob) == key, "Artifact store returned a mismatched key")
            for leaf in deps.values():
                self.store(leaf.serialize())
            profile = physical_profile(contract, blob, deps, self.wire_encode)
            self.measured[key] = asdict(profile)
        row = Profile(**self.measured[key])
        require(set(row.dependencies) == set(deps), "Profile dependency mismatch")
        if self.audit and key not in self.checked:
            require(self.read(key) == blob and admit(contract, blob, deps, self.wire_encode) == row.proof,
                    "Artifact or exact proof changed")
            require(all(self.read(digest(leaf.serialize())) == leaf.serialize() for leaf in deps.values()),
                    "Sealed dependency evidence changed")
            trace, truth = observed_trace(contract, key)
            evaluate = activate(contract, blob, deps)
            require(len(trace) <= row.checked_requests and
                    tuple(evaluate(*p) for p in trace) == truth and
                    digest(canonical_json((trace, truth))) == row.trace, "Calibrated service replay differed")
            require(row.root_wire == len(self.wire_encode(blob)) and row.expanded ==
                    len(blob) + sum(len(leaf.serialize()) for leaf in deps.values()) and row.package_wire ==
                    row.root_wire + sum(len(self.wire_encode(leaf.serialize())) for leaf in deps.values()),
                    "Transport byte counts differ")
            self.checked.add(key)
        return row

    def known(self, contract):
        if contract.key not in self.control:
            self.control[contract.key] = {kind: self.profile(contract, blob, {})
                                          for kind, blob in conventional(contract).items()}
        return self.control[contract.key]


def plan_routes(case, known, available, cache):
    """Exp009 conventional selector over admitted native and indexed payloads."""
    fastest = min(known.values(), key=lambda p: p.times["request"])
    yield Plan(REMOTE, fastest.artifact()), remote_cost(case.work, case.link, fastest.artifact())
    for row in (*known.values(), *available):
        if row.expanded > case.resources.storage or row.scratch + RUNTIME_BYTES > case.resources.memory:
            continue
        plan = Plan(EXISTING, row.artifact(), row.blob in cache)
        ledger = local_cost(case.work, case.link, case.resources, plan)
        yield plan, ledger


def choose(case, known, available, cache):
    return min(plan_routes(case, known, available, cache), key=lambda r: total(r[1]))


def spend(timer, recorded, phase, operation, *args):
    if recorded is None:
        return timer.measure(phase, operation, *args)
    return operation(*args)


def exact(contract, matches, source, wire_encode, authority=None, keep=1):
    admitted, rejected = [], []
    for body, blob in matches:
        keys = ir.wire_dependencies(ir.read(blob)["body"])
        deps = {key: source[key] for key in keys}
        try:
            proof = ((authority or Authority(0)).admit(
                contract, wire_encode(blob), digest(blob), deps.__getitem__, portable))
        except Mismatch as err:
            rejected.append({"artifact": digest(blob), "body": body,
                             "counterexample": (err.point, err.expected, err.actual)})
            continue
        admitted.append((body, blob, deps, proof))
        if len(admitted) == keep:
            break
    return admitted, rejected


class Learner:
    def __init__(self, name):
        self.name = name
        self.roots = OrderedDict()
        self.fragments = {}
        self.history = {}
        self.cache = OrderedDict()
        self.authority = Authority(4 if name in ("structural", "combined") else 0)

    def trim(self, case):
        while self.cache and (sum(p.expanded for p in self.cache.values()) > case.resources.storage or
                              sum(p.scratch for p in self.cache.values()) > case.resources.memory - RUNTIME_BYTES):
            self.cache.popitem(last=False)

    def maintenance(self, case):
        if case.reboot:
            self.cache.clear()
        self.trim(case)

    def acquired(self, case, problem, body, profile):
        novel = None
        if self.name in ("structural", "combined") and case.task[0] == "numeric" and body[0] != "ref":
            truth = bytes(value for _, value in problem.examples)
            leaf, proof, novelty = census(body, truth)
            if not novelty["structural_library_match"] and not novelty["semantic_library_match"]:
                key = digest(leaf.blob)
                self.fragments[key] = leaf
                novel = {"key": key, "bytes": len(leaf.serialize()), "proof": proof, "novelty": novelty,
                         "structure": body, "origin": case.task}
        if self.name in ("complete", "combined"):
            self.roots[problem.key] = profile
            if len(self.roots) > SOURCES_LIMIT:
                self.roots.popitem(last=False)
        if self.name in ("history", "combined") and body[0] not in ("ref", "graph"):
            self.history[case.task[0]] = body[0]
        return novel

    def lookup(self, key, family):
        saved = self.roots.get(key)
        if saved:
            self.roots.move_to_end(key)
        return saved, self.history.get(family), self.fragments

    def commit(self, case, plan, known, fresh):
        if plan.strategy == EXISTING:
            profile = next(p for p in (*known.values(), *fresh) if p.blob == plan.artifact.key)
            self.cache[profile.blob] = profile
            self.cache.move_to_end(profile.blob)
            self.trim(case)

    def step(self, case, portfolio, recorded=None):
        timer = Cost()
        measure = lambda phase, fn, *args: spend(timer, recorded, phase, fn, *args)
        contract = Contract(*case.task)
        known = portfolio.known(contract)
        measure("maintenance", self.maintenance, case)
        saved, prior, leaves = measure("lookup", self.lookup, contract.key, contract.family)
        acquired, rejected, novelty = None, [], None
        stats = {"attempts": 0, "unique": 0, "matches": 0, "refutations": []}
        permitted = self.name != "conventional"
        if self.name == "selective":
            _, bounds = measure("decision", choose, case, known, (), self.cache)
            # Current declared work and conventional offers only. A 15 ms search
            # hurdle was fixed before held-out analysis.
            permitted = total(bounds) > 15_000_000
        if permitted and saved is None:
            problem = Problem(contract.key, contract.family, contract.layout,
                              measure("observations", contract.examples, case.examples))
            policy = ("structural" if self.name in ("combined", "structural") else
                      self.name if self.name in ("transform", "fixed") else "fresh")
            queue = measure("generation", Enumerator, problem, policy, leaves, prior)
            match = measure("generation", queue.following)
            while match is not None:
                result, failed = measure("source_proof", exact, contract, [match], leaves,
                                         portfolio.wire_encode, self.authority)
                rejected.extend(failed)
                if result:
                    body, blob, deps, proof = result[0]
                    acquired = portfolio.profile(contract, blob, deps)
                    require(proof == acquired.proof, "Source proof differs from destination proof")
                    novelty = measure("retention", self.acquired, case, problem, body, acquired)
                    break
                match = measure("generation", queue.following)
            stats = queue.stats
        available = tuple(p for p in (saved or acquired,) if p is not None)
        plan, costs = measure("decision", choose, case, known, available, self.cache)
        measure("maintenance", self.commit, case, plan, known, available)
        phases = {"wall": timer.wall, "cpu": timer.cpu} if recorded is None else recorded["phases"]
        return {"plan": (plan.strategy, plan.artifact.key, plan.cached), "phases": phases, "route_cost": costs,
                "total_ns": total(costs) + sum(phases["wall"].values()), "requests": case.work.requests,
                "search": stats, "rejections": rejected, "retained": novelty,
                "solution": (saved or acquired).blob if saved or acquired else None,
                "dependencies": list((saved or acquired).dependencies) if saved or acquired else [],
                "root_reuse": saved is not None, "synthesized": permitted and saved is None,
                "source_bytes": sum(p.expanded for p in self.roots.values()) +
                sum(len(leaf.serialize()) for leaf in self.fragments.values()),
                "destination_bytes": sum(p.expanded for p in self.cache.values())}


def run_block(seed, length, pilot, portfolio, recorded=None):
    learners = {arm: Learner(arm) for arm in ARMS}
    rng = Random(seed ^ 0x637A)
    episodes = []
    for i, case in enumerate(stream(seed, length, pilot)):
        order = list(ARMS)
        rng.shuffle(order)
        arms = {arm: learners[arm].step(case, portfolio, recorded[i]["arms"][arm] if recorded else None)
                for arm in order}
        episodes.append({"case": asdict(case), "order": order, "arms": arms})
    return episodes


PLACEMENT = ("conventional", "generic-then-place", "aware-then-place", "joint-same-pool", "joint-guided-pool")


def placement_cases(seed, pilot):
    rng = Random(seed ^ 4527)
    catalog = tasks(pilot)
    for family in ("stream", "record", "graph"):
        entries = [task for task in catalog if task[0] == family]
        for task in rng.sample(entries, min(len(entries), 3)):
            sample = rng.randrange(1, 2**32)
            for n, bw, latency, limit, scratch, cpu in (
                (3, 20_000_000, 10_000, 3400, 44_000, 80),
                (128, 6000, 900_000, 350, 18_000, 120),
                (768, 180_000, 500_000, 4000, 25_000, 180),
            ):
                yield Episode(task, sample, Work(n, *FRAME[family], 1), Link(bw, latency, 10_000, 0),
                              Resources(limit, RUNTIME_BYTES + scratch, cpu), "placement", True)


def rewrite_scalar(problem, expression):
    evaluate = ir.scalar(ir.component(expression))
    outcome = "".join(str(evaluate((a, b))) for a, b in product(range(4), repeat=2))
    expression = ("table2", outcome)
    return expression, problem.root(expression)


def placement_pool(case, problem, portfolio, contract, guided, record):
    timer = Cost()
    measure = lambda phase, fn, *args: spend(timer, record, phase, fn, *args)
    use_rewrite = guided and case.resources.cpu >= 175 and contract.family != "graph"
    ordering = ("generic" if not guided else
                "compact" if case.resources.storage < 512 else "throughput")
    queue = measure("generation", Enumerator, problem, "fresh", {}, None, ordering, BUDGET - int(use_rewrite))
    members, rejected = [], []
    while len(members) < 2:
        proposal = measure("generation", queue.following)
        if proposal is None:
            break
        found, failed = measure("proof", exact, contract, [proposal], {}, portfolio.wire_encode)
        rejected.extend(failed)
        members.extend(found)
        if members and use_rewrite:
            alternate = measure("generation", rewrite_scalar, problem, members[0][0])
            require(alternate[1] != members[0][1], "Rewrite did not change the structure")
            found, failed = measure("proof", exact, contract, [alternate], {}, portfolio.wire_encode)
            rejected.extend(failed)
            members.extend(found)
            break
    profiles = [portfolio.profile(contract, blob, deps) for _, blob, deps, _ in members]
    return profiles, {"attempts": queue.stats["attempts"] + int(use_rewrite and bool(members)),
                      "strategy": ordering, "rewrite": use_rewrite and bool(members),
                      "search": queue.stats, "rejections": rejected, "pool": [p.blob for p in profiles],
                      "phases": {"wall": timer.wall, "cpu": timer.cpu} if record is None else record["phases"]}


def placement_block(seed, pilot, portfolio, recorded=None):
    rows = []
    for i, case in enumerate(placement_cases(seed, pilot)):
        contract = Contract(*case.task)
        known = portfolio.known(contract)
        timer = Cost()
        old = None if recorded is None else recorded[i]
        examples = spend(timer, old, "observations", contract.examples, case.examples)
        problem = Problem(contract.key, contract.family, contract.layout, examples)
        observation_cost = timer.wall.get("observations", 0) if old is None else old["observation_ns"]
        order = ("generic", "guided") if (seed + i) % 2 else ("guided", "generic")
        pools = {name: placement_pool(case, problem, portfolio, contract, name == "guided",
                                      None if old is None else old["pools"][name]) for name in order}
        generic, guided = (pools[n][0] for n in ("generic", "guided"))

        def first(items):
            # An unconstrained speed criterion commits to only one discovery.
            return [min(items, key=lambda p: p.times["request"])] if items else []

        offers = ((), first(generic), first(guided), generic, guided)
        routes = {}
        for arm, candidates in zip(PLACEMENT, offers, strict=True):
            phase = Cost()
            plan, cost = spend(phase, old, "selection", choose, case, known, candidates, {})
            selection = phase.wall["selection"] if old is None else old["arms"][arm]["selection_ns"]
            trace = {"route": (plan.strategy, plan.artifact.key), "cost": cost,
                     "selection_ns": selection, "runtime_ns": total(cost)}
            pool = "guided" if arm in ("aware-then-place", "joint-guided-pool") else "generic"
            trace["total_ns"] = (total(cost) + selection if arm == "conventional" else
                                 total(cost) + observation_cost + selection +
                                 sum(pools[pool][1]["phases"]["wall"].values()))
            routes[arm] = trace
        rows.append({"case": asdict(case), "observation_ns": observation_cost,
                     "pools": {name: data for name, (_, data) in pools.items()}, "arms": routes})
    return rows
