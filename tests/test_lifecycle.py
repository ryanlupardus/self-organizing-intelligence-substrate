import unittest

from substrate.computation import Component, Program, node, verify_program
from substrate.lifecycle import Certificates, Cost, Demand, Inventory, accounted, break_even
from substrate.lifecycle import synthesis_action, verify_with_certificates
from substrate.lifecycle_study import problem, schedule, workload
from substrate.synthesis import factored, truth_body


A, B = ("arg", 0), ("arg", 1)
F = Component(2, node("add", node("xor", A, B), B))
G = Component(2, node("xor", node("add", A, B), B))


class LifecycleTests(unittest.TestCase):
    def test_certificates_bind_executable_and_truth_and_revoke(self):
        authority = Certificates()
        truth = truth_body(F.expression, F.arity)
        with self.assertRaises(ValueError):
            authority.resolve(F.key, F.serialize(), truth)
        authority.admit(F.serialize(), truth)
        self.assertEqual(authority.resolve(F.key, F.serialize(), truth), F)
        with self.assertRaises(ValueError):
            authority.resolve(F.key, G.serialize(), truth)
        with self.assertRaises(ValueError):
            authority.resolve(F.key, F.serialize(), bytes(256))
        authority.revoke(F.key)
        with self.assertRaises(ValueError):
            authority.resolve(F.key, F.serialize(), truth)

    def test_exact_composition_accepts_and_wrong_arguments_are_rejected(self):
        contract = problem("teach", 773, 0)
        leaf = F.serialize(), truth_body(F.expression, 2)
        authority = Certificates()
        authority.admit(*leaf)
        _, high, output = factored(contract).fields
        root = Program(contract.key, (("call", F.key, A, B), high, output)).serialize()
        fetch = {F.key: leaf}.__getitem__
        full = verify_program(contract, root, fetch)
        linked = verify_with_certificates(contract, root, fetch, authority)
        self.assertEqual(linked["logical_edges"], full["logical_edges"])
        self.assertEqual(linked["product_edges"], full["product_edges"])
        self.assertEqual(linked["dependency_points"], 0)
        bad = Program(contract.key, (("call", F.key, B, A), high, output)).serialize()
        for checker, args in ((verify_program, (fetch,)), (verify_with_certificates, (fetch, authority))):
            with self.assertRaisesRegex(ValueError, "counterexample"):
                checker(contract, bad, *args)

    def test_protected_custody_and_pinned_dependencies(self):
        library = Inventory(capacity=2)
        self.assertIsNotNone(library.insert(F, truth_body(F.expression, 2), "source", 0, Cost(), protected=True))
        self.assertIsNotNone(library.insert(G, truth_body(G.expression, 2), "source", 1, Cost(),
                                            dependencies=(F.key,)))
        self.assertFalse(library.evict(F.key))
        library.expire(8, 1)
        self.assertEqual(set(library.entries), {F.key})
        self.assertFalse(library.evict(F.key))

    def test_failed_capacity_is_transactional(self):
        library = Inventory(capacity=1)
        item = library.insert(F, truth_body(F.expression, 2), "source", 0, Cost(), protected=True)
        self.assertIsNone(library.insert(G, truth_body(G.expression, 2), "source", 1, Cost()))
        self.assertEqual(library.occupancy, item.size)
        self.assertEqual(library.failures, 1)
        self.assertIn(F.key, library.entries)

    def test_cost_identities_and_unfavorable_break_even(self):
        demand = Demand(40, 2, 3, 1_000_000_000, 2, 500, 1000)
        result = accounted(12, 34, 2, 3, demand)
        self.assertEqual(result["total_ns"], 12 + 4 + 120 + 3 * 36)
        self.assertEqual(result["transfer_bytes"], 102)
        self.assertIsNone(break_even(12, -2, 3, 40))
        self.assertEqual(break_even(12, 20, 3, 40), 7)
        self.assertFalse(synthesis_action("forecast", demand, 10_000, 12, 3))
        self.assertTrue(synthesis_action("reset", demand, 10_000, 12, 3))

    def test_demand_shift_and_reproducible_repetition(self):
        self.assertEqual(schedule(801, "shift"), schedule(801, "shift"))
        self.assertGreater(len(set(schedule(801, "shift"))), 12)
        forecast, actual = workload(801, "shift", 21)
        self.assertNotEqual(forecast.bandwidth, actual.bandwidth)
        self.assertEqual(workload(801, "shift", 21), (forecast, actual))
        self.assertNotEqual(problem("cascade", 801, 0).key, problem("masked", 801, 0).key)


if __name__ == "__main__":
    unittest.main()

