"""Local acquisition accounting, certificate authority and bounded retention."""

from collections import deque
from dataclasses import dataclass, field
from time import perf_counter_ns, process_time_ns

from .computation import (
    Component, Program, address, children, compile_fields, dependencies, require, verify_component,
)
from .machine import canonical_json, digest
from .synthesis import equivalence_key, initial_library, truth_body


@dataclass
class Cost:
    wall: dict = field(default_factory=dict)
    cpu: dict = field(default_factory=dict)

    def measure(self, phase, call, *args):
        wall, cpu = perf_counter_ns(), process_time_ns()
        try:
            return call(*args)
        finally:
            self.cpu[phase] = self.cpu.get(phase, 0) + process_time_ns() - cpu
            self.wall[phase] = self.wall.get(phase, 0) + perf_counter_ns() - wall


@dataclass(frozen=True)
class Demand:
    requests: int
    starts: int
    copies: int
    bandwidth: int
    latency_ns: int
    storage: int
    memory: int

    def __post_init__(self):
        require(min(self.requests, self.starts, self.copies, self.latency_ns, self.storage, self.memory) >= 0
                and self.bandwidth > 0, "Invalid resource workload")


def accounted(acquisition, wire, cold, warm, demand):
    """Serial completion time. Resource occupancy and measured CPU are separate."""
    activation = cold * demand.starts
    execution = warm * demand.requests
    transfer = demand.copies * (demand.latency_ns + wire * 1e9 / demand.bandwidth)
    return {"acquisition_ns": acquisition, "activation_ns": activation, "execution_ns": execution,
            "network_ns": transfer, "total_ns": acquisition + activation + execution + transfer,
            "transfer_bytes": wire * demand.copies}


def break_even(extra, saved_copy, extra_request, requests, saved_start=0, starts=0):
    """Minimum copies for a serial-time tie, with the other quantities fixed."""
    numerator = extra + requests * extra_request - starts * saved_start
    if numerator <= 0:
        return 0
    if saved_copy <= 0:
        return None
    import math
    return math.ceil(numerator / saved_copy)


class Certificates:
    """Process-local exact proof authority. Serialized claims cannot seed it."""

    def __init__(self, capacity=48):
        self._proved = {}
        self.capacity = capacity

    def admit(self, blob, truth):
        proof = verify_component(blob, truth)
        component = Component.load(blob)
        key = digest(blob)
        require(key in self._proved or len(self._proved) < self.capacity, "Certificate capacity reached")
        fingerprint = proof["truth_sha256"]
        require(key not in self._proved or self._proved[key][0] == fingerprint, "Conflicting truth proof")
        self._proved[key] = (fingerprint, component)
        return proof

    def resolve(self, key, blob, truth):
        require(address(key) and digest(blob) == key, "Certificate content mismatch")
        fingerprint, component = self._proved.get(key, (None, None))
        require(type(truth) is bytes and fingerprint == digest(truth), "No authoritative matching proof")
        return component

    def revoke(self, key):
        self._proved.pop(key, None)


def verify_with_certificates(contract, blob, fetch, authority):
    """Exact actual compiled transitions. Identical checked rows imply reachable equivalence."""
    import json
    from .computation import MAX_BYTES, MAX_DEPS, MAX_DEPTH

    require(type(blob) is bytes and len(blob) <= MAX_BYTES, "Invalid root size")
    try:
        raw = json.loads(blob)
    except (ValueError, RecursionError) as error:
        raise ValueError("Invalid root JSON") from error
    require(type(raw) is dict and type(raw.get("fields")) is list, "Missing fields")
    pending = [(raw["fields"], 0)]
    declared, seen = set(), 0
    while pending:
        item, depth = pending.pop()
        seen += 1
        require(seen <= 1024 and depth <= MAX_DEPTH + 2, "Root traversal budget exceeded")
        if type(item) is list and item:
            if item[0] == "call":
                require(len(item) >= 2 and address(item[1]), "Bad dependency address")
                declared.add(item[1])
                require(len(declared) <= MAX_DEPS, "Too many dependencies")
            pending.extend((arg, depth + 1) for arg in item)
    components = {key: authority.resolve(key, *fetch(key)) for key in sorted(declared)}
    program = Program.load(blob, components)
    machine = contract.machine
    require(program.contract_key == contract.key, "Program contract mismatch")
    require(len(machine.rows) <= 256 and len(machine.inputs) <= 16 and len(machine.outputs) <= 16,
            "Contract outside expression runtime domain")
    run = compile_fields(program.fields, components)
    outputs = {value: i for i, value in enumerate(machine.outputs)}
    for state, row in enumerate(machine.rows):
        for symbol, (target, output) in enumerate(row):
            observed = run(state & 15, symbol, state >> 4)
            require(observed == (target & 15, target >> 4, outputs[output]),
                    f"Logical transition counterexample at {state}, {symbol}")
    reachable = {machine.initial}
    pending = deque(reachable)
    while pending:
        for target, _ in machine.rows[pending.popleft()]:
            if target not in reachable:
                reachable.add(target)
                pending.append(target)
    return {"logical_edges": len(machine.rows) * len(machine.inputs),
            "product_edges": len(reachable) * len(machine.inputs),
            "dependency_points": 0, "dependencies": list(components)}


def initial_index():
    return frozenset(equivalence_key(item.arity, truth_body(item.expression, item.arity))
                     for item in initial_library())


@dataclass
class Entry:
    component: Component
    truth: bytes
    blob: bytes
    proof: dict
    source: str
    epoch: int
    protected: bool = False
    dependencies: tuple = ()
    hits: int = 0
    acquisition_ns: int = 0
    provenance: str = "verified full-domain subtree"

    @property
    def key(self):
        return digest(self.blob)

    @property
    def size(self):
        return len(self.blob) + len(self.truth) + len(canonical_json(self.proof))


class Inventory:
    """Prunable research cache. The protected closure is held independently of demand."""

    def __init__(self, capacity=12, byte_cap=12_288):
        self.entries = {}
        self.semantic = {}
        self.authority = Certificates(capacity + 1)
        self.baseline = initial_index()
        self.capacity, self.byte_cap = capacity, byte_cap
        self.occupancy = 0
        self.evicted = []
        self.failures = 0

    def fetch(self, key):
        item = self.entries[key]
        return item.blob, item.truth

    def evict(self, key):
        entry = self.entries[key]
        if entry.protected or any(key in other.dependencies for other in self.entries.values()):
            return False
        self.semantic.pop(equivalence_key(entry.component.arity, entry.truth))
        self.authority.revoke(key)
        self.occupancy -= entry.size
        del self.entries[key]
        self.evicted.append(key)
        return True

    def insert(self, component, truth, source, epoch, cost, protected=False, dependencies=()):
        blob = cost.measure("canonicalization", component.serialize)
        semantic = cost.measure("novelty_index", equivalence_key, component.arity, truth)
        if semantic in self.baseline or semantic in self.semantic:
            return None
        require(all(key in self.entries for key in dependencies), "Missing retained prerequisite")
        # A proof is created before changing cache occupancy or evicting another entry.
        proof = cost.measure("component_proof", self.authority.admit, blob, truth)
        entry = Entry(component, truth, blob, proof, source, epoch, protected, tuple(dependencies))
        def place():
            needed = entry.size
            if needed > self.byte_cap or self.capacity < 1:
                return False
            victims = []
            keys, size = len(self.entries), self.occupancy
            pinned = set(dependencies) | {dep for old in self.entries.values() for dep in old.dependencies}
            for old in sorted(self.entries.values(), key=lambda value: (value.hits, value.epoch, value.key)):
                if keys < self.capacity and size + needed <= self.byte_cap:
                    break
                if not old.protected and old.key not in pinned:
                    victims.append(old.key)
                    keys -= 1
                    size -= old.size
            if keys >= self.capacity or size + needed > self.byte_cap:
                return False
            for key in victims:
                require(self.evict(key), "Eviction would break custody")
            self.entries[entry.key] = entry
            self.semantic[semantic] = entry.key
            self.occupancy += needed
            return True
        if not cost.measure("index_and_eviction", place):
            self.authority.revoke(entry.key)
            self.failures += 1
            return None
        return entry

    def expire(self, episode, tenure):
        for key, entry in tuple(self.entries.items()):
            if episode - entry.epoch >= tenure:
                self.evict(key)


def complexity(expression):
    return 1 + sum(complexity(child) for child in children(expression))


def retained_score(policy, nodes, previous, predicted):
    if policy == "all":
        return True
    if policy == "threshold":
        return 5 <= nodes <= 7
    if policy == "past":
        return previous > 0
    if policy == "forecast":
        return predicted > 0 and 5 <= nodes <= 9
    return False


def synthesis_action(policy, demand, lead_ns, bytes_at_stake, estimated_extra_per_request):
    if policy == "never":
        return False
    if policy != "forecast":
        return True
    savings = demand.copies * bytes_at_stake * 1e9 / demand.bandwidth
    return savings > lead_ns + demand.requests * estimated_extra_per_request

