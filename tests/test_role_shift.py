import json
import unittest

from exp004 import CASES, fault_cases, historical, initial_state, matched_storage, workload, run_one, calibrate
from exp004_selective import rollback_case
from exp002 import ROOT, fault_fixtures
from substrate.evaluator import make_tasks
from substrate.machine import digest
from substrate.registry import Registry
from substrate.role_shift import warm_units


class RoleShiftTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.faults = dict(fault_cases())

    def test_old_evidence(self):
        self.assertEqual(historical()["exp003"]["count"], 2124)

    def test_warm_credit_is_rounded_and_exact_execution_still_verified(self):
        self.assertEqual([warm_units(n) for n in (0, 1, 5, 16)], [0, 1, 3, 10])
        self.assertGreater(self.faults["interrupted-acquisition"]["metrics"]["saved_execution_units"], 0)
        self.assertGreater(self.faults["concurrent-adaptation"]["metrics"]["initialization_cost"], 0)

    def test_concurrent_changes_and_crash_keep_primary_slots(self):
        for case in ("concurrent-adaptation", "crash-during-warmup"):
            result = self.faults[case]
            self.assertGreaterEqual(result["metrics"]["execution_role_change"], 1)
            self.assertGreater(result["metrics"]["role_warmup_node_ticks"], 0)
            self.assertEqual(result["audit"]["commits"], 0)
            self.assertFalse(result["counterexamples"])
            self.assertEqual(result["metrics"]["ending_durable_loss"], 0)

    def test_interrupted_acquisition_and_stale_ad_recover(self):
        pull = self.faults["interrupted-acquisition"]
        self.assertGreater(pull["metrics"]["cache_admitted"], 0)
        self.assertGreater(pull["metrics"]["drop"], 0)
        eviction = self.faults["eviction-stale-ad-between-stages"]
        self.assertEqual(eviction["metrics"]["served"], 1)
        self.assertGreater(eviction["metrics"]["rpc_miss"], 0)

    def test_reserve_and_partition_paths(self):
        reserve = self.faults["reserve-failure"]
        self.assertEqual(reserve["metrics"]["destination_committed"], 1)
        self.assertEqual(reserve["metrics"]["rare_served"], 2)
        shift = self.faults["shift-during-partition"]
        self.assertEqual(shift["metrics"]["served"], 9)

    def test_novel_tasks_and_factors_use_distinct_calibration(self):
        tasks = [task for family in make_tasks(11) for task in family]
        refs = {digest(task.reference.serialize()): task for task in tasks}
        keys = {task.name: key for key, task in refs.items()}
        primitives = tuple(keys[f"component-{index}"] for index in range(4))
        recipes = {key: ("single", (key,)) for key in refs}
        held, description = workload(11, "novel", primitives, recipes, refs)
        calibration, _ = workload(11, "novel", primitives, recipes, refs, calibration=True)
        expected = {keys["cascade-1"], keys["xor-1"]}
        self.assertEqual(expected & {job.task for job in calibration}, set())
        self.assertEqual(expected & {job.task for job in held}, expected)
        self.assertGreater(description["peak_tv"], 0.9)

    def test_fixed_adaptive_package_history_matches(self):
        catalog, _, _ = fault_fixtures()
        registry = Registry(ROOT / "evidence/experiment-001/seed-11/registry/library")
        packages = {key: registry.get(key) for key in catalog}
        keys = {json.loads(p.blob)["provenance"]["task"]: key for key, p in packages.items()}
        primitives = tuple(keys[f"component-{index}"] for index in range(4))
        refs = {digest(t.reference.serialize()): t for family in make_tasks(11) for t in family}
        recipes = {key: (json.loads(p.blob)["operator"], p.dependencies) if p.dependencies else ("single", (key,))
                   for key, p in packages.items()}
        jobs, _ = workload(11, "reversal", primitives, recipes, refs)
        calibration, _ = workload(11, "stable", primitives, recipes, refs, calibration=True)
        condition = CASES["reversal"]
        initial, configs = initial_state(11, condition, packages, primitives)
        fixed, _ = calibrate(calibration, initial, configs, recipes)
        fingerprints = [matched_storage(run_one(11, m, 1, condition, catalog, initial, recipes, primitives,
                                                fixed, configs, jobs, refs)[1]["events"])
                        for m in ("fixed", "adaptive")]
        self.assertEqual(fingerprints[0], fingerprints[1])

    def test_selective_probation_rolls_back_and_charges_both_initializations(self):
        output = rollback_case()
        events = output["events"]
        self.assertTrue(any(row["event"] == "role_trial_start" for row in events))
        self.assertTrue(any(row["event"] == "role_trial_decision" and not row["keep"] for row in events))
        charges = [row for row in events if row["event"] == "role_initialization"]
        self.assertEqual({row["reason"] for row in charges}, {"selective-trial", "rollback"})
        self.assertGreater(output["metrics"]["selective_compute_cost"], 0)
        self.assertEqual(output["audit"]["commits"], 0)


if __name__ == "__main__":
    unittest.main()
