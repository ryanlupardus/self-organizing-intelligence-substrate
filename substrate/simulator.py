"""Paired three-node placement experiment with a modeled network."""

from collections import Counter, OrderedDict
from dataclasses import asdict, dataclass
from itertools import combinations
import random
from time import perf_counter_ns
import zlib

from .machine import canonical_json
from .registry import inspect_package


STRATEGIES = ("central", "exact-cache", "prefix-cache", "static", "reactive", "predictive", "joint")
STORAGE_RATE = 0.00006
LOOKUP_COST = 0.20
VERIFY_RATE = 0.00012
UNSERVED_PENALTY = 6.0


@dataclass(frozen=True)
class NodeConfig:
    name: str
    storage_bytes: int
    memory_states: int
    cpu_symbols_per_window: int
    symbol_cost: float
    symbol_us: float
    latency_ms: float
    bytes_per_ms: float
    byte_cost: float


DEFAULT_NODES = (
    NodeConfig("origin", 32_000, 512, 100_000, 0.058, 2.0, 0, 1, 0),
    NodeConfig("edge-a", 4_700, 80, 12_000, 0.041, 3.5, 4, 600, 0.0012),
    NodeConfig("edge-b", 5_000, 96, 12_000, 0.046, 4.1, 11, 320, 0.0016),
)


class Node:
    def __init__(self, config, authority, bundle_dependencies=True):
        self.config = config
        self.authority = dict(authority)
        self.bundle_dependencies = bundle_dependencies
        self.installed = {}
        self.roots = OrderedDict()
        self.results = OrderedDict()
        self.used_cpu = 0

    @property
    def used_bytes(self):
        return sum(len(package.blob) for package in self.installed.values()) + sum(
            len(entry[1]) for entry in self.results.values()
        )

    def apply(self, roots, incoming):
        """Validate an entire proposed layout before replacing the current one."""
        next_packages = {}

        def visit(key, visiting):
            if key in visiting:
                raise ValueError("Cyclic capability dependencies")
            if key not in next_packages:
                package = (inspect_package(key, incoming[key], self.authority) if key in incoming
                           else self.installed[key])
                if self.bundle_dependencies:
                    for dependency in package.dependencies:
                        visit(dependency, visiting | {key})
                next_packages[key] = package

        for key in roots:
            visit(key, set())
        if (incoming.keys() - next_packages.keys()
                or sum(len(item.blob) for item in next_packages.values())
                + sum(len(entry[1]) for entry in self.results.values()) > self.config.storage_bytes
                or sum(len(item.machine.rows) for item in next_packages.values()) > self.config.memory_states):
            raise ValueError("Layout exceeds the allowed package set or node budget")
        evicted = sorted(self.installed.keys() - next_packages.keys())
        self.installed = next_packages
        self.roots = OrderedDict.fromkeys(roots)
        return evicted

    def retire(self, key):
        """Apply an explicit local revocation and evict dependent roots."""
        retired = {key}
        while True:
            dependents = {cap for cap, package in self.installed.items()
                          if retired.intersection(package.dependencies)}
            if dependents <= retired:
                break
            retired.update(dependents)

        retained = [root for root in self.roots if root not in retired]
        evicted = self.apply(retained, {})
        for retired_key in retired:
            self.authority.pop(retired_key, None)
        for item in list(self.results):
            if item[0] == key:
                del self.results[item]
        return evicted

    def execute(self, key, trace, units=None):
        units = len(trace) if units is None else units
        if self.used_cpu + units > self.config.cpu_symbols_per_window:
            raise RuntimeError("Window CPU budget exhausted")
        machine = self.installed[key].machine
        started = perf_counter_ns()
        outputs = machine.run(trace)
        elapsed_ns = perf_counter_ns() - started
        self.used_cpu += units
        if key in self.roots:
            self.roots.move_to_end(key)
        return outputs, elapsed_ns

    def remember(self, key, trace, outputs):
        item = (key, trace)
        data = canonical_json([key, trace, outputs])
        if len(data) > self.config.storage_bytes:
            return
        self.results[item] = (outputs, data)
        self.results.move_to_end(item)
        while self.used_bytes > self.config.storage_bytes:
            self.results.popitem(last=False)

    def recall(self, key, trace, prefix):
        item = (key, trace)
        if item not in self.results and prefix:
            item = next((cached for cached in reversed(self.results) if cached[0] == key
                         and cached[1][:len(trace)] == trace), item)
        if item in self.results:
            outputs = self.results[item][0][:len(trace)]
            self.results.move_to_end(item)
            return outputs
        return None


def encode_package(blob):
    compressed = zlib.compress(blob)
    return b"Z" + compressed if len(compressed) < len(blob) else b"R" + blob


def decode_package(wire, limit):
    if wire[:1] == b"R" and len(wire) - 1 <= limit:
        return wire[1:]
    if wire[:1] == b"Z":
        decoder = zlib.decompressobj()
        try:
            blob = decoder.decompress(wire[1:], limit + 1)
        except zlib.error as error:
            raise ValueError("Invalid compressed package") from error
        if len(blob) <= limit and decoder.eof and not decoder.unused_data:
            return blob
    raise ValueError("Invalid package encoding or size")


def make_workloads(seed, keys, profile):
    rng = random.Random(f"workload-v1:{profile}:{seed}")
    early = (keys["cascade-0"], keys["xor-0"])
    late = (keys["xor-1"], keys["cascade-1"])
    pool = tuple(keys.values())
    motifs = [tuple(rng.choice("01") for _ in range(size)) for size in (16, 22, 31)]
    windows = []
    for window in range(9):
        jobs = []
        for index, name in enumerate(("origin", "edge-a", "edge-b")):
            favored = (early if window < 3 else late)[max(0, index - 1)]
            for number in range(12 if index == 0 else 34):
                key = favored if rng.random() < (0.76 if profile == "varied" else 0.84) else rng.choice(pool)
                if profile == "repeat-heavy" and rng.random() < 0.80:
                    motif = motifs[number % len(motifs)]
                    trace = motif if number % 4 else motif[:8]
                else:
                    trace = tuple(rng.choice("01") for _ in range(rng.randint(11, 36)))
                jobs.append((name, key, trace))
        windows.append(jobs)
    return windows


def availability(window, name):
    if (name == "edge-a" and window in (3, 4)) or (name == "edge-b" and window == 6):
        return False, 1.0
    return True, 2.2 if (name, window) in (("edge-a", 5), ("edge-b", 4)) else 1.0


def simulate(strategy, packages, authority, windows, static_roots, startup="cold", configs=DEFAULT_NODES,
             link_state=availability):
    joint = strategy == "joint"
    nodes = {config.name: Node(config, authority, bundle_dependencies=not joint or index == 0)
             for index, config in enumerate(configs)}
    origin = nodes[configs[0].name]
    origin.apply(sorted(packages), {key: package.blob for key, package in packages.items()})
    edges = [nodes[config.name] for config in configs[1:]]
    closures = {}
    wire_packages = {key: encode_package(package.blob) if joint else package.blob
                     for key, package in packages.items()}

    def closure(key):
        if joint:
            return {key}
        if key not in closures:
            closures[key] = {key}.union(*(closure(dep) for dep in packages[key].dependencies))
        return closures[key]

    totals = Counter()
    events = []
    responses = []
    counts = {node.config.name: Counter() for node in edges}
    forecast = {node.config.name: {} for node in edges}
    last_connected = {node.config.name: True for node in edges}
    window = -1

    def wire(node, size, roundtrips, scale, operation):
        config = node.config
        latency = 2 * roundtrips * config.latency_ms * scale + size * scale / config.bytes_per_ms
        totals["network_bytes"] += size
        totals["network_messages"] += 2 * roundtrips
        totals["communication_cost"] += config.byte_cost * size + 0.012 * latency
        events.append({"window": window, "node": config.name, "operation": operation,
                       "bytes": size, "rtt": roundtrips, "modeled_ms": latency})
        return latency

    def union(roots):
        return set().union(*(closure(key) for key in roots))

    def fits(node, keys):
        return (sum(len(packages[key].blob) for key in keys) <= node.config.storage_bytes
                and sum(len(packages[key].machine.rows) for key in keys) <= node.config.memory_states)

    def layout(node, roots, scale):
        missing = union(roots) - node.installed.keys()
        payload = {key: wire_packages[key] for key in sorted(missing)}
        latency = 0
        if payload:
            manifest = len(canonical_json(sorted(missing)))
            totals["lookups"] += 1
            totals["discovery_cost"] += LOOKUP_COST
            latency = wire(node, manifest + 12, 1, scale, "lookup")
            size = sum(len(blob) for blob in payload.values()) + manifest
            latency += wire(node, size, 1, scale, "transfer")
        incoming = {key: (decode_package(blob, node.config.storage_bytes) if joint else blob)
                    for key, blob in payload.items()}
        totals["verification_cost"] += VERIFY_RATE * sum(len(blob) for blob in incoming.values())
        if joint:
            totals["placement_planning_cost"] += 0.00005 * sum(len(blob) for blob in incoming.values())
        evicted = node.apply(roots, incoming)
        totals["installations"] += len(incoming)
        totals["evictions"] += len(evicted)
        if incoming or evicted:
            events.append({"window": window, "node": node.config.name, "operation": "layout",
                           "installed": sorted(incoming), "evicted": evicted, "roots": list(roots)})
        return latency

    def predict(node, history, scale):
        # Exact search over the bounded installed/observed catalog. Only past
        # observations enter history. Charge planning work for every subset.
        best = (0.0, ())
        options = sorted(history)
        for count in range(1, len(options) + 1):
            for roots in combinations(options, count):
                totals["placement_planning_cost"] += 0.0004
                keys = union(roots)
                if not fits(node, keys):
                    continue
                missing = keys - node.installed.keys()
                added_bytes = sum(len(wire_packages[key]) + 134 for key in missing)
                package_bytes = sum(len(packages[key].blob) for key in missing)
                storage = STORAGE_RATE * sum(len(packages[key].blob) for key in keys)
                transfer = 0 if not missing else (
                    LOOKUP_COST + node.config.byte_cost * added_bytes + VERIFY_RATE * package_bytes
                    + 0.012 * scale * (4 * node.config.latency_ms + added_bytes / node.config.bytes_per_ms)
                    + (0.00005 * package_bytes if joint else 0)
                )
                avoided = 0.0
                for key in keys.intersection(history):
                    jobs, symbols = history[key]
                    rpc_size = 72 + 8 * (symbols / jobs)
                    rpc_latency = scale * (2 * node.config.latency_ms + rpc_size / node.config.bytes_per_ms)
                    avoided += jobs * (node.config.byte_cost * rpc_size + 0.012 * rpc_latency)
                    avoided += (origin.config.symbol_cost - node.config.symbol_cost) * symbols
                score = 2 * (avoided - storage) - transfer
                if score > best[0] + 1e-9:
                    best = (score, roots)
        return best[1]

    if strategy == "static" or (strategy in ("reactive", "predictive", "joint") and startup == "warm"):
        for node in edges:
            roots = static_roots[node.config.name]
            layout(node, roots, 1.0)
            if startup == "warm":
                forecast[node.config.name] = {key: (12.0, 288.0) for key in roots}

    for window, jobs in enumerate(windows):
        states = {node.config.name: link_state(window, node.config.name) for node in edges}
        observed = {node.config.name: {} for node in edges}
        for node in nodes.values():
            node.used_cpu = 0
        if strategy in ("predictive", "joint"):
            for node in edges:
                connected, scale = states[node.config.name]
                if connected:
                    layout(node, predict(node, forecast[node.config.name], scale), scale)
        for name, key, trace in jobs:
            node = nodes[name]
            connected, scale = states.get(name, (True, 1.0))
            recovering = name in last_connected and connected and not last_connected[name]
            latency = 0.0
            elapsed = None
            output = None
            route = "unserved"
            if name in observed:
                jobs_seen, symbols_seen = observed[name].get(key, (0, 0))
                observed[name][key] = (jobs_seen + 1, symbols_seen + len(trace))
                counts[name][key] += 1
            if strategy in ("exact-cache", "prefix-cache"):
                output = node.recall(key, trace, strategy == "prefix-cache")
                if output is not None:
                    route = "result-cache"
                    totals["execution_cost"] += 0.002
                    latency += 0.003
            if output is None and key not in node.installed and connected:
                if strategy == "reactive" and counts[name][key] >= 2 and fits(node, closure(key)):
                    roots = list(node.roots) + [key]
                    while not fits(node, union(roots)):
                        roots.pop(0)
                    latency += layout(node, roots, scale)
            if output is None and (key in node.installed or connected):
                executor = node if key in node.installed else origin
                try:
                    output, elapsed = executor.execute(key, trace)
                except RuntimeError:
                    totals["cpu_budget_failures"] += 1
                else:
                    route = "local-table" if executor is node else "remote-table"
                    totals["execution_cost"] += executor.config.symbol_cost * len(trace)
                    latency += executor.config.symbol_us * len(trace) / 1000
                    if executor is origin and node is not origin:
                        size = len(canonical_json([key, trace])) + len(canonical_json(output))
                        latency += wire(node, size, 1, scale, "rpc")
                        if strategy in ("exact-cache", "prefix-cache"):
                            node.remember(key, trace, output)
            totals[route] += 1
            if output is None:
                totals["unserved_penalty"] += UNSERVED_PENALTY
            responses.append({"window": window, "node": name, "capability": key, "route": route,
                              "output": output, "disconnected": not connected, "recovering": recovering,
                              "elapsed_ns": elapsed, "modeled_ms": latency if output is not None else None})
        occupied = {node.config.name: node.used_bytes for node in nodes.values()}
        totals["storage_byte_windows"] += sum(occupied.values())
        totals["storage_cost"] += STORAGE_RATE * sum(occupied.values())
        events.append({"window": window, "operation": "occupancy", "bytes": occupied})
        for node in edges:
            name = node.config.name
            refreshed = {}
            for key in sorted(set(forecast[name]) | set(observed[name])):
                old_jobs, old_symbols = forecast[name].get(key, (0, 0))
                new_jobs, new_symbols = observed[name].get(key, (0, 0))
                jobs = 0.35 * old_jobs + 0.65 * new_jobs
                if jobs >= 0.25:
                    refreshed[key] = (jobs, 0.35 * old_symbols + 0.65 * new_symbols)
            forecast[name] = refreshed
            last_connected[name] = states[name][0]
    totals["modeled_cost"] = sum(totals[key] for key in (
        "execution_cost", "communication_cost", "storage_cost", "discovery_cost",
        "verification_cost", "placement_planning_cost",
    ))
    totals["service_adjusted_cost"] = totals["modeled_cost"] + totals["unserved_penalty"]
    return {"strategy": strategy, "startup": startup, "config": [asdict(config) for config in configs],
            "totals": dict(totals), "events": events, "responses": responses}
