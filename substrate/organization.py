"""Peer execution of verified recipes with locally chosen computational roles."""

from collections import Counter
from dataclasses import replace
from itertools import combinations, product
from math import log2
import json

from .machine import canonical_json
from .simulator import DEFAULT_NODES, Node, STORAGE_RATE, UNSERVED_PENALTY, VERIFY_RATE


POLICIES = ("no-peering", "local-demand", "peer-feedback")
HANDOFF_POLICIES = ("local-demand-handoff", "peer-feedback-handoff")


def organize(policy, packages, authority, windows):
    feedback = policy.startswith("peer-feedback")
    handoff = policy in HANDOFF_POLICIES
    recipes = {}
    components = {}
    for key, package in packages.items():
        if package.dependencies:
            recipes[key] = (json.loads(package.blob)["operator"], package.dependencies)
        else:
            components[key] = package
    nodes = {config.name: Node(config if index == 0 else replace(config, memory_states=9), authority)
             for index, config in enumerate(DEFAULT_NODES)}
    founder, *edges = nodes
    nodes[founder].apply(sorted(components), {key: package.blob for key, package in components.items()})
    demand = {name: Counter() for name in edges}
    peer_demand = {name: Counter() for name in edges}
    totals = Counter()
    events = []
    responses = []
    roles = Counter()

    def connected(left, right):
        if left == right:
            return not (left == founder and founder_down)
        if founder in (left, right):
            return not founder_down
        return policy != "no-peering" and window != 7

    def wire(left, right, size, operation):
        if left == right:
            return
        totals["network_bytes"] += size
        totals["messages"] += 1
        totals["communication_cost"] += size * 0.0012 + (0.06 if founder in (left, right) else 0.025)
        events.append({"window": window, "operation": operation, "sender": left, "receiver": right, "bytes": size})

    def layout(name, advertised, required=()):
        node = nodes[name]
        other = next(edge for edge in edges if edge != name)
        sources = {key: next((peer for peer in (other, founder)
                             if key in advertised.get(peer, ()) and key in nodes[peer].installed), None)
                   for key in components}
        available = sorted(set(node.installed) | {key for key, peer in sources.items() if peer})
        best = (float("-inf"), tuple(sorted(required))) if required else (0, ())
        for count in range(1, len(available) + 1):
            for keys in combinations(available, count):
                if (not set(required).issubset(keys)
                        or sum(len(components[key].machine.rows) for key in keys) > node.config.memory_states
                        or sum(len(components[key].blob) for key in keys) > node.config.storage_bytes):
                    continue
                score = 0
                for key in keys:
                    shared = key in advertised.get(other, ())
                    score += demand[name][key] * (0.60 if shared and feedback else 1)
                    if not shared and feedback:
                        score += 0.85 * peer_demand[name][key]
                    score -= 0.45 if key in node.installed else 1.5
                if score > best[0]:
                    best = (score, keys)
        return best[1], sources

    def transfer(name, wanted, sources):
        payload = {}
        for key in wanted:
            if key in nodes[name].installed:
                continue
            peer = sources[key]
            blob = nodes[peer].installed[key].blob
            payload[key] = blob
            wire(name, peer, len(key), "package_request")
            wire(peer, name, len(blob), "package")
            totals["verification_cost"] += VERIFY_RATE * len(blob)
        return payload

    def apply(name, wanted, payload):
        before = set(nodes[name].installed)
        nodes[name].apply(wanted, payload)
        totals["role_changes"] += len(before.symmetric_difference(wanted))

    for window, jobs in enumerate(windows):
        founder_down = window in (3, 4, 5)
        advertised = {name: tuple(sorted(node.installed)) for name, node in nodes.items()}
        views = {}
        for name, node in nodes.items():
            node.used_cpu = 0
            view = {peer: packages for peer, packages in advertised.items() if connected(name, peer)}
            views[name] = view
            for peer, keys in view.items():
                if peer != name:
                    wire(peer, name, len(canonical_json(keys)), "advertise")
        if handoff and founder_down and connected(*edges):
            # The peers take turns holding a lease over the retirement decision.
            # Each protects its currently unique capabilities using a fresh reply.
            turn = edges if window % 2 else list(reversed(edges))
            previous_union = set().union(*(nodes[name].installed for name in edges))
            for name, other in (turn, list(reversed(turn))):
                wire(name, other, len(canonical_json({"op": "hold-while-I-plan"})), "handoff_request")
                current = tuple(sorted(nodes[other].installed))
                wire(other, name, len(canonical_json(current)), "handoff_reply")
                required = set(nodes[name].installed) - set(current)
                wanted, sources = layout(name, {other: current}, required)
                apply(name, wanted, transfer(name, wanted, sources))
            if previous_union != set().union(*(nodes[name].installed for name in edges)):
                raise RuntimeError("Exclusive capability was lost during peer handoff")
        else:
            plans = {name: layout(name, views[name]) for name in edges}
            # Transfer from the advertised snapshot before either side evicts anything.
            payloads = {name: transfer(name, wanted, sources) for name, (wanted, sources) in plans.items()}
            for name, (wanted, _) in plans.items():
                apply(name, wanted, payloads[name])
        totals["specialized_windows"] += int(
            all(nodes[name].installed for name in edges)
            and all(set(nodes[name].installed) - set(nodes[other].installed)
                    for name, other in (edges, list(reversed(edges))))
        )
        events.append({"window": window, "operation": "roles", "founder_down": founder_down,
                       "roles": {name: sorted(nodes[name].installed) for name in edges}})
        advert_after = {name: tuple(sorted(node.installed)) for name, node in nodes.items()}
        for sender, keys in advert_after.items():
            if keys != advertised[sender]:
                for receiver in nodes:
                    if receiver != sender and connected(sender, receiver):
                        wire(sender, receiver, len(canonical_json(keys)), "role_update")
        new_demand = {name: Counter() for name in edges}
        new_peer_demand = {name: Counter() for name in edges}
        for name, task, trace in jobs:
            operator, dependencies = recipes.get(task, ("single", (task,)))
            if name in edges:
                new_demand[name].update(dependencies)
                if feedback:
                    other = next(edge for edge in edges if edge != name)
                    missing = [key for key in dependencies if key not in nodes[name].installed]
                    if missing and connected(name, other):
                        new_peer_demand[other].update(missing)
                        wire(name, other, len(canonical_json(missing)), "unmet_role_demand")
            providers = [
                [peer for peer in nodes if connected(name, peer) and key in advert_after[peer]]
                for key in dependencies
            ]
            routes = []
            for route in product(*providers):
                cpu = Counter(route)
                if any(nodes[peer].used_cpu + steps * len(trace) > nodes[peer].config.cpu_symbols_per_window
                       for peer, steps in cpu.items()):
                    continue
                if operator == "cascade" and not connected(*route):
                    continue
                hops = ([(name, route[0]), (route[0], route[1]), (route[1], name)]
                        if operator == "cascade" else [(name, peer) for peer in route] +
                        [(peer, name) for peer in route])
                # All stages consume equally long traces. Select by local link prices and node costs.
                cost = sum(nodes[peer].config.symbol_cost * len(trace) for peer in route)
                cost += sum((0.06 if founder in (left, right) else 0.025) + 0.0048 * len(trace)
                            for left, right in hops if left != right)
                routes.append((cost, route, hops))
            output = None
            route = ()
            if routes:
                _, route, hops = min(routes)
                stage_outputs = []
                for key, peer in zip(dependencies, route):
                    incoming = stage_outputs[-1] if operator == "cascade" and stage_outputs else trace
                    result, _ = nodes[peer].execute(key, incoming)
                    stage_outputs.append(result)
                    totals["execution_cost"] += len(trace) * nodes[peer].config.symbol_cost
                    roles[(peer, key)] += 1
                for left, right in hops:
                    wire(left, right, len(canonical_json(trace)), "stage_data")
                output = (tuple(str(int(left != right)) for left, right in zip(*stage_outputs))
                          if operator == "xor" else stage_outputs[-1])
                if operator == "xor":
                    totals["execution_cost"] += len(trace) * 0.007
                totals["served"] += 1
                totals["split_jobs"] += len(set(route)) > 1
                totals["edge_split_jobs"] += set(route) == set(edges)
                totals["outage_served"] += founder_down
                totals["outage_edge_split"] += founder_down and set(route) == set(edges)
            else:
                totals["unserved_penalty"] += UNSERVED_PENALTY
            totals["jobs"] += 1
            totals["outage_jobs"] += founder_down
            totals["outage_edge_jobs"] += founder_down and name != founder
            responses.append({"window": window, "node": name, "task": task, "route": route, "output": output})
        byte_count = sum(node.used_bytes for node in nodes.values())
        totals["storage_byte_windows"] += byte_count
        totals["storage_cost"] += byte_count * STORAGE_RATE
        for name in edges:
            demand[name] = Counter({key: new_demand[name][key] + 0.35 * demand[name][key] for key in components})
            peer_demand[name] = Counter({key: new_peer_demand[name][key] + 0.35 * peer_demand[name][key]
                                         for key in components})

    edge_roles = {(name, key): count for (name, key), count in roles.items() if name in edges}
    total_edge_steps = sum(edge_roles.values())
    node_counts = Counter()
    capability_counts = Counter()
    for (name, key), count in edge_roles.items():
        node_counts[name] += count
        capability_counts[key] += count
    totals["edge_role_mutual_information_bits"] = sum(
        count / total_edge_steps * log2(count * total_edge_steps / (node_counts[name] * capability_counts[key]))
        for (name, key), count in sorted(edge_roles.items())
    )
    totals["service_adjusted_cost"] = sum(totals[key] for key in (
        "execution_cost", "communication_cost", "storage_cost", "verification_cost", "unserved_penalty"
    ))
    return {"policy": policy, "totals": dict(totals), "roles": [
        {"node": name, "component": key, "executions": count} for (name, key), count in sorted(roles.items())
    ], "events": events, "responses": responses}
