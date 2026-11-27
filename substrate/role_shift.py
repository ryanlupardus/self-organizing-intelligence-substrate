"""Execution-slot policies sharing the existing custody and cache runtime."""

from collections import Counter

from .layers import LayeredExperiment


WARMUP = 2
SETUP_UNITS = 16
SCORE_COST = 0.003
OBSERVATION_COST = 0.002


def warm_units(length):
    return (3 * length + 4) // 5


class RoleExperiment(LayeredExperiment):
    def __init__(self, seed, mode, reserves, catalog, initial, recipes, essential, rare, domains,
                 assignment, transfer_surcharge=0, **options):
        self.mode = mode
        self.assignment = dict(assignment)
        self.ready = dict.fromkeys(initial, 0)
        self.role_activity = {name: Counter() for name in initial}
        self.worker_history = {name: Counter() for name in initial}
        self.last_work = {name: Counter() for name in initial}
        self.transfer_surcharge = transfer_surcharge
        parent_arm = "pinned-reserve" if reserves else "pinned-cache"
        super().__init__(seed, parent_arm, catalog, initial, recipes, essential, rare, domains, **options)
        for name, key in self.assignment.items():
            self.computation.roles[name] = (key,)
        self.record("boot_roles", roles=self.assignment.copy())

    def inject(self, fault):
        super().inject(fault)
        if fault.action == "recover":
            for name in fault.nodes:
                self.reconfigure(name, self.assignment[name], "restart")

    def stage_units(self, name, key, trace):
        active = key == self.assignment[name] and self.now >= self.ready[name]
        return warm_units(len(trace)) if active else len(trace)

    def run_stage(self, name, key, trace):
        if key in self.nodes[name].store.installed:
            self.role_activity[name][key] += len(trace)
            self.charge("role_observations", 1)
        output = super().run_stage(name, key, trace)
        if output is not None and key == self.assignment[name]:
            if self.now < self.ready[name]:
                self.charge("stage_evaluations_during_warmup", 1)
            else:
                self.charge("warm_stage_evaluations", 1)
                self.charge("saved_execution_units", len(trace) - warm_units(len(trace)))
        return output

    def select_provider(self, item, key, trace, providers):
        self.charge("route_score_evaluations", len(providers))
        return super().select_provider(item, key, trace, providers)

    def cache_provider(self, name, key, providers):
        self.charge("cache_source_scores", len(providers))
        return max(providers, key=lambda peer: (self.ad_view[name][peer][0], peer))

    def role_scores(self, name):
        return {key: self.worker_history[name][key] + 5 * self.local_demand[name][key]
                for key in self.nodes[name].store.installed}

    def choose_role(self, name):
        if self.mode == "fixed":
            return
        values = self.role_scores(name)
        self.charge("role_candidate_scores", len(values))
        if values:
            best = max(values, key=lambda key: (values[key], key))
            current = self.assignment[name]
            if best != current and values[best] > values.get(current, 0) + 8:
                self.reconfigure(name, best, "observed-demand")

    def reconfigure(self, name, key, reason):
        old = self.assignment[name]
        self.assignment[name] = key
        self.ready[name] = self.now + WARMUP
        if reason != "restart":
            self.record("execution_role_change", node=name, prior=old, current=key, reason=reason)
        self.record("role_initialization", node=name, key=key, reason=reason, ready=self.ready[name])
        self.charge("initialization_units", SETUP_UNITS)
        self.charge("initialization_cost", SETUP_UNITS * self.nodes[name].config.symbol_cost)

    def plan(self, name):
        node = self.nodes[name]
        recent = self.role_activity[name]
        self.last_work[name] = recent.copy()
        self.worker_history[name] = Counter({key: 0.42 * self.worker_history[name][key] + recent[key]
                                             for key in self.essential})
        recent.clear()
        self.local_demand[name] = Counter({key: 0.45 * self.local_demand[name][key] + self.current_demand[name][key]
                                          for key in self.essential})
        self.current_demand[name].clear()
        self.charge("observation_updates", 2 * len(self.essential))
        self.choose_role(name)
        key = self.assignment[name]
        self.computation.roles[name] = (key,) if self.now >= self.ready[name] else ()
        self.computation.load[name] = self.role_activity_load(name)
        rank = self.local_demand[name].copy()
        node.rank = rank
        ads = self.valid_ads(name)
        self.custody.plan(self, node, rank, ads, lambda peer: (ads[peer][0], peer))
        self.cache.plan(self, node, rank, ads)

    def role_activity_load(self, name):
        return sum(self.last_work[name].values()) / (6 * self.nodes[name].config.cpu_symbols_per_window)

    def advertise(self, name):
        key = self.assignment[name]
        self.computation.roles[name] = (key,) if self.now >= self.ready[name] else ()
        super().advertise(name)

    def snapshot(self):
        super().snapshot()
        self.charge("role_warmup_node_ticks", sum(self.now < self.ready[name] and node.online
                                                 for name, node in self.nodes.items()))

    def run(self, jobs, ticks, adaptive=True, actions=None):
        result = super().run(jobs, ticks, adaptive, actions)
        metrics = result["metrics"]
        metrics["routing_compute_cost"] = SCORE_COST * metrics.get("route_score_evaluations", 0)
        metrics["adaptation_compute_cost"] = SCORE_COST * metrics.get("role_candidate_scores", 0)
        metrics["observation_compute_cost"] = OBSERVATION_COST * (
            metrics.get("role_observations", 0) + metrics.get("observation_updates", 0)
            + metrics.get("cache_source_scores", 0)
        )
        metrics["transfer_premium"] = self.transfer_surcharge * metrics.get("transfer_bytes", 0)
        added = sum(metrics.get(key, 0) for key in ("routing_compute_cost", "adaptation_compute_cost",
                    "initialization_cost", "observation_compute_cost", "transfer_premium"))
        metrics["modeled_cost"] += added
        metrics["service_adjusted_cost"] += added
        metrics["cost_per_success"] = metrics["modeled_cost"] / metrics["served"] if metrics["served"] else None
        return result
