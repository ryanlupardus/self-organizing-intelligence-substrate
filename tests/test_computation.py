import unittest
import json

from exp007 import candidate_pool
from substrate.computation import (
    Component, Program, compile_fields, load_program, node, runner, verify_component, verify_program,
)
from substrate.invention_study import DEVELOPMENT, HELD_OUT, TRAINING, VALIDATION_FAMILIES, task
from substrate.machine import Machine, canonical_json
from substrate.representation import Contract
from substrate.synthesis import (
    Library, discover, equivalence_key, extraction, factored, initial_library, inline_program, novelty,
    observations, truth_body,
)


A, X, H = (("arg", i) for i in range(3))
F = Component(2, node("add", X, node("xor", A, X)))


class ComputationTests(unittest.TestCase):
    def test_word_and_bool_types_and_canonical_order(self):
        expression = node("if", node("eq", A, X), ("lit", 11), node("add", A, X))
        good = Component(2, expression)
        actual = compile_fields((Component.load(good.serialize()).expression,))
        self.assertEqual(actual(7, 7), (11,))
        self.assertEqual(actual(7, 12), (3,))
        self.assertEqual(verify_component(good.serialize(), truth_body(expression, 2))["points"], 256)
        for bad in (("if", A, A, X), ("add", ("eq", A, X), X), ("exec", A),
                    ("add", X, A), ("lit", True), ("table", "0", A), ("arg", 2)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                Component.load(Component(2, bad).serialize())

    def test_exact_gate_checks_unreachable_logical_states_and_final_state(self):
        contract = Contract(Machine(("a",), ("b",), (((0, "b"),), ((1, "b"),))))
        wrong = Program(contract.key, (("lit", 0), ("lit", 0), ("lit", 0)))
        with self.assertRaisesRegex(ValueError, "at 1, 0"):
            verify_program(contract, wrong.serialize(), {}.__getitem__)
        good = Program(contract.key, (A, ("lit", 0), ("lit", 0)))
        proof = verify_program(contract, good.serialize(), {}.__getitem__)
        self.assertEqual(proof["logical_edges"], 2)
        self.assertEqual(proof["product_edges"], 1)
        _, step, _ = load_program(good.serialize(), {}.__getitem__)
        request = runner(contract, step)
        self.assertEqual(request((), 1), ((), 1))
        self.assertEqual(request(("a", "a"), 1), (("b", "b"), 1))
        with self.assertRaises(ValueError):
            request((), -1)

    def test_dependencies_are_content_checked_with_exact_truth(self):
        library = Library()
        truth = truth_body(F.expression, 2)
        ident = library.admit(F, truth, {"origin": "test"})
        contract = task("clock", DEVELOPMENT)
        base, _ = discover(contract, Library())
        linked = Program(contract.key, (("call", ident, A, X), *base.fields[1:]))
        proof = verify_program(contract, linked.serialize(), library.fetch)
        self.assertEqual(proof["dependencies"], [ident])
        with self.assertRaisesRegex(ValueError, "counterexample"):
            verify_program(contract, linked.serialize(), lambda _: (F.serialize(), bytes(256)))
        with self.assertRaisesRegex(ValueError, "digest"):
            verify_program(contract, linked.serialize(), lambda _: (Component(1, A).serialize(), bytes(16)))
        self.assertEqual(base, inline_program(linked, library))

    def test_expansion_and_transport_bounds(self):
        truth = truth_body(F.expression, 2)
        expression = A
        for _ in range(12):
            expression = ("call", F.key, X, expression)
        blob = Program("f" * 64, (expression, A, X)).serialize()
        with self.assertRaisesRegex(ValueError, "Expanded"):
            load_program(blob, lambda _: (F.serialize(), truth))
        with self.assertRaises(ValueError):
            Component.load(canonical_json({"schema": "sois007-function-v1", "arity": 2,
                                           "body": ["table", "f" * 70_000, ["arg", 0]]}))

    def test_novelty_rejects_semantic_aliases_and_parameter_swaps(self):
        disguised = Component(2, node("xor", node("and", A, X), node("or", A, X)))
        alias = novelty(disguised, truth_body(disguised.expression, 2), initial_library())
        self.assertFalse(alias["structural_initial_match"])
        self.assertTrue(alias["semantic_initial_match"])
        self.assertEqual(alias["level"], "B")
        swapped = node("add", A, node("xor", A, X))
        self.assertEqual(equivalence_key(2, truth_body(swapped, 2)), equivalence_key(2, truth_body(F.expression, 2)))
        self.assertEqual(novelty(F, truth_body(F.expression, 2), initial_library())["level"], "C")

    def test_structure_transfers_without_contradicting_held_out_contract(self):
        source = task("clock", DEVELOPMENT)
        trained = Library()
        synthesized, _ = discover(source, trained)
        verify_program(source, synthesized.serialize(), trained.fetch)
        proposals, _ = extraction(observations(source)[0], synthesized, trained)
        for item in proposals:
            trained.admit(item, truth_body(item.expression, item.arity), {"origin": source.key})
        self.assertIn(F.key, trained.entries)
        held = task("relay", DEVELOPMENT)
        standalone, base = discover(held, Library())
        linked, retained = discover(held, trained)
        self.assertNotEqual(source.key, held.key)
        self.assertEqual(retained["dependencies"], [F.key])
        self.assertLess(sum(i["queries"] for i in retained["fields"]), sum(i["queries"] for i in base["fields"]))
        self.assertLess(len(inline_program(linked, trained).serialize()), len(standalone.serialize()))
        verify_program(held, linked.serialize(), trained.fetch)

    def test_caps_and_family_splits(self):
        self.assertEqual(len(set(TRAINING + VALIDATION_FAMILIES + HELD_OUT)), 8)
        for family in HELD_OUT:
            contract = task(family, DEVELOPMENT)
            package, stats = discover(contract, Library(), budget=25)
            self.assertTrue(all(row["queries"] <= 25 for row in stats["fields"]))
            verify_program(contract, package.serialize(), {}.__getitem__)
            verify_program(contract, factored(contract).serialize(), {}.__getitem__)

    def test_candidate_pool_order_survives_canonical_storage(self):
        trial = {"controls": {"indexed": "indexed-id", "wire": "wire-id", "factored": "projected-id"},
                 "arms": {"reset": {"root": "new-root", "inline": "new-root"}}}
        self.assertEqual(candidate_pool(trial, "reset"), candidate_pool(json.loads(canonical_json(trial)), "reset"))


if __name__ == "__main__":
    unittest.main()
