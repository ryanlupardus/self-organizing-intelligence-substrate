"""Conservative execution-slot adaptation with a local probation and rollback."""

from dataclasses import dataclass

from .role_shift import RoleExperiment, SCORE_COST, SETUP_UNITS


@dataclass
class Trial:
    prior: str
    candidate: str
    finish: int
    prior_symbols: int = 0
    candidate_symbols: int = 0


class SelectiveExperiment(RoleExperiment):
    def __init__(self, *args, **options):
        super().__init__(*args, **options)
        self.proposed = {}
        self.trials = {}
        self.cooldown = dict.fromkeys(self.nodes, 0)

    def choose_role(self, name):
        if self.mode != "selective":
            return super().choose_role(name)
        pending = self.trials.get(name)
        if pending:
            self.charge("selective_evaluations", 1)
            pending.prior_symbols += self.last_work[name][pending.prior]
            pending.candidate_symbols += self.last_work[name][pending.candidate]
            if self.now >= pending.finish:
                benefit = 0.4 * (pending.candidate_symbols - pending.prior_symbols) - SETUP_UNITS
                kept = benefit > 0 and pending.candidate in self.nodes[name].store.installed
                self.record("role_trial_decision", node=name, prior=pending.prior, candidate=pending.candidate,
                            net_units=round(benefit, 3), keep=kept)
                del self.trials[name]
                self.cooldown[name] = self.now + 12
                if not kept:
                    self.reconfigure(name, pending.prior, "rollback")
                    self.charge("rollbacks", 1)
            return
        if self.now < self.cooldown[name]:
            return
        values = self.role_scores(name)
        self.charge("role_candidate_scores", len(values))
        if not values:
            self.proposed.pop(name, None)
            return
        candidate = max(values, key=lambda key: (values[key], key))
        prior = self.assignment[name]
        # Estimate two and a half windows of marginal symbol savings, with a
        # memoryless cost for startup, two lost warm ticks and a conservative margin.
        projected = 0.4 * 2.5 * (values[candidate] - values.get(prior, 0))
        charge = SETUP_UNITS + 0.4 * values[candidate] / 3 + 10
        self.charge("selective_evaluations", 1)
        if candidate == prior or projected <= charge:
            self.proposed.pop(name, None)
        elif self.proposed.get(name) == candidate:
            del self.proposed[name]
            self.record("role_trial_start", node=name, prior=prior, candidate=candidate,
                        expected_units=round(projected, 3), estimated_charge=round(charge, 3))
            self.reconfigure(name, candidate, "selective-trial")
            self.trials[name] = Trial(prior, candidate, self.now + 12)
        else:
            self.proposed[name] = candidate

    def inject(self, fault):
        super().inject(fault)
        if fault.action == "crash":
            for name in fault.nodes:
                self.proposed.pop(name, None)
                trial = self.trials.pop(name, None)
                if trial is not None:
                    # Restore the known configuration while offline. Restart initializes it.
                    self.assignment[name] = trial.prior
                    self.record("role_trial_interrupted", node=name, prior=trial.prior, candidate=trial.candidate)
                    self.charge("rollbacks", 1)
                    self.cooldown[name] = self.now + 12

    def run(self, jobs, ticks, adaptive=True, actions=None):
        result = super().run(jobs, ticks, adaptive, actions)
        metrics = result["metrics"]
        charge = SCORE_COST * metrics.get("selective_evaluations", 0)
        metrics["selective_compute_cost"] = charge
        metrics["modeled_cost"] += charge
        metrics["service_adjusted_cost"] += charge
        metrics["cost_per_success"] = metrics["modeled_cost"] / metrics["served"] if metrics["served"] else None
        return result
