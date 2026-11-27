"""Independent policies for durable custody, routing, and opportunistic caches."""

from collections import Counter

from .collective import Experiment, FOUNDER


POLICY = {
    "no-peering": ("no-peering", None, None, 0),
    "peer-feedback": ("peer-feedback", None, None, 0),
    "mobile-resilient": ("resilient", None, None, 0),
    "pinned-primary": ("pinned-local", None, None, 0),
    "optimized-fixed": ("pinned-local", "fixed", "fixed", 0),
    "pinned-passive": ("pinned-local", "passive", "off", 0),
    "pinned-adaptive": ("pinned-local", "adaptive", "off", 0),
    "pinned-cache": ("pinned-local", "adaptive", "adaptive", 0),
    "mobile-adaptive": ("resilient", "adaptive", "adaptive", 0),
    "pinned-reserve": ("pinned-local", "adaptive", "adaptive", 1),
    "pinned-two-reserves": ("pinned-local", "adaptive", "adaptive", 2),
}


class CustodyLayer:
    def __init__(self, mobile, reserves, domains):
        self.mobile, self.reserves, self.domains = mobile, reserves, domains

    def initial(self, primary_keys, rare):
        return {(rare, slot) for slot in range(1, self.reserves + 1)} if rare in primary_keys else set()

    def plan(self, exp, node, rank, ads, prefer):
        if self.mobile:
            exp.move_slots(node, rank, ads, prefer)
            return
        if not self.reserves or (exp.rare, 0) not in node.disk.slots:
            return
        domains = {self.domains[node.name]}
        for tx, row in node.disk.outgoing.items():
            if tx.key == exp.rare and (row.state != "abort" or not row.settled):
                domains.add(self.domains[tx.destination])
        candidates = [
            peer for peer, ad in ads.items()
            if peer != FOUNDER and self.domains[peer] not in domains
            and exp.rare not in ad[3] and len(ad[3]) < 2
        ]
        waiting = sorted(slot for key, slot in node.disk.slots if key == exp.rare and slot)
        if candidates and waiting:
            dest = max(candidates, key=lambda peer: (exp.rare in ads[peer][1], -len(ads[peer][3]), prefer(peer)))
            node.begin(dest, exp.rare, waiting[0])


class ComputationLayer:
    def __init__(self, kind, fixed, names):
        self.kind, self.fixed = kind, fixed
        self.rates = {name: {} for name in names}
        self.roles = {name: () for name in names}
        self.recent = {name: Counter() for name in names}
        self.activity = {name: Counter() for name in names}
        self.load = dict.fromkeys(names, 0.0)
        self.ticks_used = dict.fromkeys(names, 0)

    def record(self, name, key, symbols):
        self.activity[name][key] += 1
        self.ticks_used[name] += symbols

    def update(self, exp, node):
        name = node.name
        prior = self.roles[name]
        recent = self.recent[name]
        for key in exp.essential:
            recent[key] = 0.45 * recent[key] + self.activity[name][key]
        self.activity[name].clear()
        self.load[name] = 0.4 * self.load[name] + 0.6 * (
            self.ticks_used[name] / (6 * node.config.cpu_symbols_per_window)
        )
        self.ticks_used[name] = 0
        if self.kind == "fixed":
            roles = tuple(key for key in self.fixed[name] if key in node.store.installed)
        elif self.kind == "adaptive":
            # A sustained local or peer workload earns a soft execution preference.
            scores = {key: 0.7 * recent[key] + 0.45 * exp.local_demand[name][key]
                      for key in node.store.installed}
            choices = sorted(scores, key=lambda key: (-(scores[key] + (0.8 if key in prior else 0)), key))
            roles = tuple(key for key in choices[:1] if scores[key] > 1)
        else:
            roles = ()
        if roles != prior:
            self.roles[name] = roles
            exp.record("execution_role_change", node=name, prior=prior, current=roles)

    def prefer(self, exp, requester, peer, key, size):
        ad = exp.ad_view[requester][peer]
        uptime, roundtrip = self.rates[requester].get(peer, (0.8, exp.max_delay + 1))
        age = exp.now - ad[0]
        roles = tuple(ad[1][index] for index in ad[5])
        cost = ad[7] / 1000 * size
        # Lower expected cost is preferred. The extra term penalizes repeated failures.
        score = roundtrip + (1 - uptime) * 6 + age * 0.19 + ad[6] / 400 + cost
        return (-(score - (1.3 if key in roles else 0)), ad[0], peer)

    def feedback(self, exp, item, peer, success):
        requester = item.job.client
        uptime, delay = self.rates[requester].get(peer, (0.8, exp.max_delay + 1))
        observed = exp.now - item.sent_at if success else min(JOB_RETRY_MAX, 2 * exp.max_delay + 1)
        self.rates[requester][peer] = (0.65 * uptime + 0.35 * success, 0.7 * delay + 0.3 * observed)


JOB_RETRY_MAX = 8


class CacheLayer:
    def __init__(self, kind, fixed):
        self.kind, self.fixed = kind, fixed

    def score(self, exp, node):
        if self.kind == "fixed":
            return Counter({key: 10 - index for index, key in enumerate(self.fixed[node.name])})
        return Counter({key: exp.local_demand[node.name][key] + 0.25 * exp.computation.recent[node.name][key]
                        for key in exp.essential})

    def plan(self, exp, node, rank, ads):
        if self.kind == "off":
            return
        name = node.name
        protected = node.protected()
        for key in sorted(exp.essential, key=lambda key: (-rank[key], key)):
            if key in node.store.installed or rank[key] < 2.5 or exp.now - exp.last_pull.get((name, key), -100) < 8:
                continue
            providers = [peer for peer, ad in ads.items() if key in ad[1]]
            if not providers:
                continue
            evictable = [rank[item] for item in node.store.installed if item not in protected]
            if len(node.store.installed) >= 2 and (not evictable or min(evictable) + 0.75 >= rank[key]):
                continue
            exp.last_pull[name, key] = exp.now
            dest = exp.cache_provider(name, key, providers)
            exp.send(name, dest, "pull", key)
            break


class LayeredExperiment(Experiment):
    def __init__(self, seed, arm, catalog, initial, recipes, essential, rare, domains, fixed=None, **options):
        base, role, cache, reserves = POLICY[arm]
        self.arm = arm
        self.layered = role is not None
        self.primary_pinned = base == "pinned-local"
        self.custody = CustodyLayer(base == "resilient", reserves, dict(domains))
        self.computation = ComputationLayer(role, fixed, initial)
        self.cache = CacheLayer(cache, fixed)
        self.primary_homes = {key: name for name, (_, keys) in initial.items() for key in keys}
        self.destroyed = set()
        self.destroyed_receipts = set()
        self.boundaries = []
        self.node_work = {name: Counter() for name in initial}
        self.node_symbols = {name: Counter() for name in initial}
        self.last_custody = None
        super().__init__(seed, base, catalog, initial, recipes, essential, rare, **options)
        for node in self.nodes.values():
            node.separate_backups = bool(reserves)

    def initial_slots(self, primary_keys):
        return super().initial_slots(primary_keys) | self.custody.initial(primary_keys, self.rare)

    def inject(self, fault):
        if fault.action == "destroy":
            self.destroyed.update(fault.nodes)
            lost = {slot for name in fault.nodes for slot in self.nodes[name].disk.slots}
            for source in self.nodes.values():
                for tx, row in source.disk.outgoing.items():
                    if row.state == "commit" and tx.destination in fault.nodes:
                        self.destroyed_receipts.add(("commit-without-durable-receipt", source.name, tx.key, tx.serial))
                        incoming = self.nodes[tx.destination].disk.incoming.get(tx)
                        if incoming is not None and incoming.state == "prepared":
                            lost.add((tx.key, tx.slot))
            self.expected_slots.difference_update(lost)
            self.boundaries.append({"tick": self.now, "nodes": fault.nodes, "destroyed_custody_slots": sorted(lost)})
        super().inject(fault)

    def violation(self, item):
        if item not in self.destroyed_receipts:
            super().violation(item)

    def observe(self):
        copies, online = super().observe()
        if self.primary_pinned:
            for key, home in self.primary_homes.items():
                if home not in self.destroyed and (key, 0) not in self.nodes[home].disk.slots:
                    self.violation(("pinned-primary-moved", key, home))
        domains = Counter(self.custody.domains[name] for name, node in self.nodes.items()
                          if name != self.primary_homes.get(self.rare)
                          and any(key == self.rare and slot > 0 for key, slot in node.disk.slots))
        if self.custody.reserves:
            domain = self.custody.domains[self.primary_homes[self.rare]]
            if domain in domains or any(count > 1 for count in domains.values()):
                self.violation(("reserves-share-failure-domain", self.rare))
        if self.enforce and self.counterexamples:
            raise RuntimeError(f"Layer invariant violation at tick {self.now}")
        return copies, online

    def advertise(self, name):
        if not self.layered:
            return super().advertise(name)
        node = self.nodes[name]
        keys = tuple(sorted(node.store.installed))
        roles = tuple(keys.index(key) for key in self.computation.roles[name] if key in keys)
        payload = (self.now, keys, (), tuple(sorted(node.protected())), node.store.used_bytes,
                   roles, round(1000 * self.computation.load[name]), round(1000 * node.config.symbol_cost))
        for peer in self.participants(name):
            self.send(name, peer, "ad", name, payload)

    def plan(self, name):
        if not self.layered:
            return super().plan(name)
        node = self.nodes[name]
        self.local_demand[name] = Counter({key: 0.45 * self.local_demand[name][key] + self.current_demand[name][key]
                                          for key in self.essential})
        self.current_demand[name].clear()
        self.computation.update(self, node)
        rank = self.cache.score(self, node)
        node.rank = rank
        ads = self.valid_ads(name)
        self.custody.plan(self, node, rank, ads,
                          lambda peer: self.computation.prefer(self, name, peer, self.rare, 12))
        self.cache.plan(self, node, rank, ads)

    def select_provider(self, item, key, trace, providers):
        if self.computation.kind in ("adaptive", "fixed"):
            return max(providers, key=lambda peer: self.computation.prefer(self, item.job.client, peer, key, len(trace)))
        return super().select_provider(item, key, trace, providers)

    def cache_provider(self, name, key, providers):
        return max(providers, key=lambda peer: self.computation.prefer(self, name, peer, key, 12))

    def stage_feedback(self, item, peer, success):
        super().stage_feedback(item, peer, success)
        if self.computation.kind == "adaptive":
            self.computation.feedback(self, item, peer, success)

    def run_stage(self, name, key, trace):
        output = super().run_stage(name, key, trace)
        if output is not None:
            node = self.nodes[name]
            served_from = "protected" if key in node.protected() else "cache"
            counters = self.node_work[name]
            counters["stages"] += 1
            counters[f"{served_from}_stages"] += 1
            counters["rare_stages"] += key == self.rare
            self.node_symbols[name][key] += len(trace)
            self.charge("stage_executions", 1)
            self.charge(f"{served_from}_executions", 1)
            if self.layered:
                self.computation.record(name, key, len(trace))
        return output

    def snapshot(self):
        super().snapshot()
        layout = {}
        for name, node in self.nodes.items():
            slots = sorted(node.disk.slots)
            protected = node.protected()
            self.node_work[name]["primary_ticks"] += sum(slot == 0 for _, slot in slots)
            self.node_work[name]["reserve_ticks"] += sum(slot > 0 and key == self.rare
                                                         and name != self.primary_homes[key] for key, slot in slots)
            self.node_work[name]["cached_capability_ticks"] += len(node.store.installed.keys() - protected)
            layout[name] = slots
            self.charge("cache_byte_ticks", sum(len(node.store.installed[key].blob)
                                                for key in node.store.installed.keys() - protected))
            backup_keys = {key for key, slot in slots if slot > 0 and self.primary_homes[key] != name}
            self.charge("reserve_byte_ticks", sum(len(node.store.installed[key].blob) for key in backup_keys))
            self.charge("online_reserve_ticks", len(backup_keys) if node.online else 0)
        if layout != self.last_custody:
            self.record("custody_layout", slots=layout)
            self.last_custody = layout

    def run(self, jobs, ticks, adaptive=True, actions=None):
        result = super().run(jobs, ticks, adaptive, actions)
        result["nodes"] = {name: {**dict(values), "symbol_counts": dict(self.node_symbols[name]),
                                 "failure_domain": self.custody.domains[name]}
                           for name, values in self.node_work.items()}
        result["physical_loss_boundaries"] = self.boundaries
        return result
