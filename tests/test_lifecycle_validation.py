import unittest

from exp008 import TaskAssets
from substrate.computation import Component, dependencies, node, verify_program
from substrate.lifecycle import Cost, Demand, Inventory
from substrate.lifecycle_study import problem, schedule, synthesize, workload
from substrate.synthesis import truth_body


class IndependentLifecycleValidation(unittest.TestCase):
    def test_parameterized_instance_transfers_under_exact_proof(self):
        a, b = ("arg", 0), ("arg", 1)
        function = Component(2, node("add", node("xor", a, b), b))
        inventory = Inventory()
        inventory.insert(function, truth_body(function.expression, 2), "verified clock", 0, Cost())
        contract = problem("masked", 883, 2)
        parametric, metrics = synthesize(contract, inventory, True, 850)
        _, exact = synthesize(contract, inventory, False, 850)
        self.assertGreater(metrics["fits"], exact["fits"])
        self.assertIn(function.key, dependencies(parametric.fields))
        proof = verify_program(contract, parametric.serialize(), inventory.fetch)
        self.assertEqual(proof["logical_edges"], 256 * 16)

    def test_local_dispatch_opportunity_is_the_only_matched_factor(self):
        self.assertEqual(schedule(859, "thin"), schedule(859, "thin-flex"))
        self.assertTrue(all(workload(859, "thin", i) == workload(859, "thin-flex", i) for i in range(72)))
        assets = object.__new__(TaskAssets)
        assets.controls = ["indexed"]
        assets.options = {"indexed": {"wire": 1800, "size": 2500, "predicted_ns": 5_000}}
        demand = Demand(4, 4, 16, 4000, 9_000_000, 32768, 72 * 2**20)
        self.assertEqual(assets.choose(assets.controls, demand, False), ("indexed", False))
        self.assertEqual(assets.choose(assets.controls, demand, True), ("indexed", True))

    def test_capacity_rejects_evicting_a_dependency_of_new_entry(self):
        a, b = ("arg", 0), ("arg", 1)
        f = Component(2, node("add", node("xor", a, b), b))
        g = Component(2, node("xor", node("add", a, b), b))
        inventory = Inventory(capacity=1)
        inventory.insert(f, truth_body(f.expression, 2), "base", 0, Cost())
        result = inventory.insert(g, truth_body(g.expression, 2), "linked", 1, Cost(), dependencies=(f.key,))
        self.assertIsNone(result)
        self.assertEqual(tuple(inventory.entries), (f.key,))
        self.assertEqual(inventory.evicted, [])


if __name__ == "__main__":
    unittest.main()

