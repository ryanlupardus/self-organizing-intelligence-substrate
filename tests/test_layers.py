import unittest
from unittest.mock import Mock, patch

from exp003 import DOMAINS, fault_cases, historical, phase
from substrate.registry import _replace_atomically


class LayeredOrganizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = dict(fault_cases())

    def test_old_evidence_digests(self):
        summary = historical()
        self.assertEqual(summary["exp001"]["count"], 774)
        self.assertEqual(summary["exp002"]["count"], 1136)

    def test_primary_never_moves_during_concurrent_role_change(self):
        output = self.cases["concurrent-role-change"]
        first = {}
        for row in output["events"]:
            first.setdefault(row["event"], row)
        self.assertLess(first["handoff_started"]["tick"], first["execution_role_change"]["tick"])
        self.assertLess(first["execution_role_change"]["tick"], first["destination_committed"]["tick"])
        for row in output["events"]:
            if row["event"] == "custody_layout":
                self.assertTrue(any(slot == 0 for _, slot in row["slots"]["east"]))
            if row["event"] == "source_released_slot":
                self.assertEqual(row["tx"]["slot"], 1)

    def test_distinct_domains_and_multiple_reserves(self):
        output = self.cases["two-reserve-one-survivor"]
        transfers = [row["tx"] for row in output["events"] if row["event"] == "destination_committed"]
        self.assertEqual({tx["slot"] for tx in transfers}, {1, 2})
        self.assertEqual(len({DOMAINS[tx["destination"]] for tx in transfers} | {DOMAINS["east"]}), 3)
        self.assertEqual(output["metrics"]["rare_served"], 1)
        self.assertEqual(output["metrics"]["ending_durable_loss"], 0)

    def test_reserve_commit_recovers_while_keeping_exact_admission(self):
        for name in ("interrupted-before-reserve-admission", "crash-after-reserve-admission", "lost-receipt"):
            with self.subTest(name=name):
                output = self.cases[name]
                self.assertEqual(output["audit"]["commits"], 1)
                self.assertEqual(output["metrics"]["destination_prepared"], 1)
                self.assertEqual(output["metrics"]["ending_durable_loss"], 0)
                self.assertFalse(output["counterexamples"])
        prepared_at = lambda key: next(row["tick"] for row in self.cases[key]["events"]
                                       if row["event"] == "destination_prepared")
        self.assertGreater(prepared_at("interrupted-before-reserve-admission"), 9)
        self.assertEqual(prepared_at("crash-after-reserve-admission"), 9)

    def test_reserve_and_process_recovery(self):
        one_failed = self.cases["reserve-process-failure"]["metrics"]
        both_failed = self.cases["simultaneous-process-failure"]["metrics"]
        self.assertEqual(one_failed.get("availability_interrupted", 0), 0)
        self.assertEqual(both_failed["recovery_ticks"], 7)
        self.assertEqual(self.cases["partition-recovery"]["metrics"]["served"], 2)

    def test_disk_destruction_is_a_tolerance_boundary(self):
        output = self.cases["dual-disk-destruction"]
        self.assertEqual(output["metrics"]["ending_durable_loss"], 1)
        self.assertEqual(len(output["physical_loss_boundaries"][0]["destroyed_custody_slots"]), 2)
        self.assertFalse(output["counterexamples"])

    def test_stale_cache_mid_composition_retries_after_actual_miss(self):
        output = self.cases["inflight-cache-eviction-stale-ad"]
        event = {row["event"]: row for row in output["events"]}
        self.assertLess(event["eviction"]["tick"], event["rpc_miss"]["tick"])
        self.assertEqual(event["result"]["route"], ["founder", "north"])
        self.assertEqual(output["metrics"]["split_served"], 1)
        self.assertEqual(output["audit"]["commits"], 0)

    def test_disruption_phase_boundaries(self):
        self.assertEqual([phase(tick) for tick in (40, 41, 78, 79)], ["before", "during", "during", "after"])

    def test_atomic_registry_replace_retries_windows_sharing_errors(self):
        occupied = PermissionError("temporary access denied")
        occupied.winerror = 5
        source = Mock()
        source.replace.side_effect = [occupied, None]
        with patch("substrate.registry.sleep") as pause:
            _replace_atomically(source, "admissions.index")
        self.assertEqual(source.replace.call_count, 2)
        pause.assert_called_once()


if __name__ == "__main__":
    unittest.main()
