from copy import deepcopy
import unittest

from exp002 import fault_cases, fault_fixtures, validate_history
from substrate.custody_audit import audit_journal


class ResilientCustodyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = dict(fault_cases())

    def test_historical_evidence_is_intact(self):
        self.assertEqual(validate_history()["count"], 774)

    def test_receipt_is_bound_to_verified_durable_storage(self):
        events = self.cases["normal"]["events"]
        ticks = {}
        for row in events:
            ticks.setdefault(row["event"], row["tick"])
        self.assertLess(ticks["destination_prepared"], ticks["receipt_issued"])
        self.assertLess(ticks["receipt_issued"], ticks["source_released_slot"])
        self.assertLess(ticks["source_released_slot"], ticks["destination_committed"])
        self.assertEqual(self.cases["normal"]["audit"]["commits"], 1)

    def test_crashes_resume_after_volatile_data_or_durable_admission(self):
        names = ("source-before-data", "source-after-sending", "destination-before-admission",
                 "destination-after-admission", "both-crash")
        for name in names:
            with self.subTest(name=name):
                result = self.cases[name]
                self.assertEqual(result["metrics"]["destination_committed"], 1)
                self.assertEqual(result["metrics"]["ending_durable_loss"], 0)
                self.assertFalse(result["counterexamples"])
        before = self.cases["destination-before-admission"]["events"]
        after = self.cases["destination-after-admission"]["events"]
        self.assertGreater(next(row["tick"] for row in before if row["event"] == "destination_prepared"), 10)
        self.assertEqual(next(row["tick"] for row in after if row["event"] == "destination_prepared"), 4)

    def test_network_retries_do_not_repeat_admission_or_retirement(self):
        for name in ("lost-receipt-and-commit-ack", "reorder-and-duplicate"):
            with self.subTest(name=name):
                metrics = self.cases[name]["metrics"]
                self.assertEqual(metrics["destination_prepared"], 1)
                self.assertEqual(metrics["source_released_slot"], 1)
                self.assertEqual(metrics["handoff_settled"], 1)
        self.assertEqual(self.cases["lost-receipt-and-commit-ack"]["metrics"]["drop"], 2)
        self.assertEqual(self.cases["reorder-and-duplicate"]["metrics"]["duplicate"], 1)

    def test_partition_timeout_leaves_source_and_unpins_only_after_abort(self):
        result = self.cases["partition-through-timeout"]
        self.assertNotIn("source_released_slot", result["metrics"])
        self.assertEqual(result["metrics"]["source_abort"], 1)
        self.assertTrue(all(row["tick"] > 29 for row in result["events"] if row["event"] == "destination_abort"))

    def test_stale_advertisement_cannot_create_availability_or_release(self):
        metrics = self.cases["stale-advertisement"]["metrics"]
        self.assertGreater(metrics["rpc_miss"], 0)
        self.assertEqual(metrics.get("served", 0), 0)
        self.assertNotIn("source_released_slot", metrics)

    def test_storage_conflicts_and_corruption_do_not_evict_a_protected_copy(self):
        for name in ("storage-exhaustion", "competing-transfers", "corrupted-data"):
            with self.subTest(name=name):
                result = self.cases[name]
                self.assertGreater(result["metrics"]["admission_rejected"], 0)
                self.assertFalse(result["counterexamples"])
        self.assertEqual(self.cases["competing-transfers"]["audit"]["commits"], 1)
        self.assertEqual(self.cases["competing-transfers"]["audit"]["aborts"], 1)

    def test_disk_destruction_produces_counterexample(self):
        result = self.cases["both-disks-destroyed"]
        self.assertEqual(result["metrics"]["ending_durable_loss"], 1)
        self.assertTrue(any(row["invariant"] == "custody-cardinality" for row in result["counterexamples"]))

    def test_independent_auditor_rejects_early_source_retirement(self):
        events = deepcopy(self.cases["normal"]["events"])
        release = next(index for index, row in enumerate(events) if row["event"] == "source_released_slot")
        prepare = next(index for index, row in enumerate(events) if row["event"] == "destination_prepared")
        events.insert(prepare, events.pop(release))
        with self.assertRaisesRegex(ValueError, "retirement lacked"):
            audit_journal(events, fault_fixtures()[0])


if __name__ == "__main__":
    unittest.main()
