"""Independent finite-domain fixtures for the SOIS-010 typed executable boundary."""

from dataclasses import replace
from itertools import product
import unittest

from exp007 import _wire
from substrate import bounded_ir as ir
from substrate.bounded_contracts import Authority, Contract, Leaf, Mismatch, prove_component
from substrate.bounded_native import conventional, portable
from substrate.bounded_search import A, B, Problem, census, search
from substrate.bounded_study import exact, split, stream
from substrate.machine import canonical_json, digest


def empty(key):
    raise KeyError(key)


class TypedComputationTests(unittest.TestCase):
    def test_direct_and_indexed_representatives(self):
        for task in (("numeric", 0, "clip"), ("stream", 3, "distance"), ("record", 2, "product"),
                     *(("graph", i, "reach") for i in range(4))):
            contract = Contract(*task)
            for blob in conventional(contract).values():
                proof = Authority(0).admit(contract, _wire(blob), digest(blob), empty, portable)
                self.assertEqual(proof["points"], len(list(contract.points())))

    def test_root_proof_still_required_with_cached_leaf(self):
        numeric = Contract("numeric", 0, "clip")
        truth = bytes(numeric.reference(a, b) for a, b in product(range(4), repeat=2))
        leaf, _, novelty = census(ir.term("cap", ir.term("sum", A, B)), truth)
        key = digest(leaf.blob)
        self.assertFalse(novelty["semantic_library_match"])
        self.assertEqual(novelty["equivalent_conventional"], ["clip"])
        authority = Authority()
        self.assertFalse(authority.leaf(key, leaf)[1])
        self.assertTrue(authority.leaf(key, leaf)[1])
        self.assertFalse(Authority().leaf(key, leaf)[1])
        self.assertEqual(len(authority.leaves), 1)
        for target in (Contract("stream", 2, "clip"), Contract("record", 2, "clip")):
            problem = Problem(target.key, target.family, target.layout, ())
            candidate = problem.root(("ref", key))
            proof = authority.admit(target, _wire(candidate), digest(candidate), {key: leaf}.__getitem__, portable)
            self.assertEqual(proof["leaves"][0]["artifact"], key)
            incorrect = replace(target, rule="distance")
            bad = Problem(incorrect.key, incorrect.family, incorrect.layout, ()).root(("ref", key))
            with self.assertRaises(Mismatch):
                authority.admit(incorrect, _wire(bad), digest(bad), {key: leaf}.__getitem__, portable)
        with self.assertRaises(Mismatch):
            authority.leaf(key, Leaf(leaf.blob, bytes(16)))

    def test_corrupt_manifest_and_unsafe_programs(self):
        numeric = Contract("numeric", 0, "xor")
        def load(body):
            return ir.load(ir.Program(numeric.key, body).serialize(), numeric.key,
                           *numeric.signature, empty, portable)
        for body in (("shell", "anything"), ("cap", A), ("arg", True), ("xor", B, A),
                     ("graph", "edges", 4, A, B, A), ("table2", "0"), ("ref", "bad")):
            with self.assertRaises(ValueError, msg=repr(body)):
                load(body)
        body = A
        for _ in range(ir.MAX_DEPTH + 1):
            body = ("inv", body)
        with self.assertRaises(ValueError):
            load(body)
        bad = canonical_json({"schema": "sois-010-program", "contract": numeric.key, "deps": ["0" * 64],
                              "body": A})
        with self.assertRaises(ValueError):
            ir.load(bad, numeric.key, *numeric.signature, empty)

    def test_finite_input_rejects_bad_dimensions(self):
        task = Contract("stream", 0, "clip")
        blob = conventional(task)["native"]
        fn = ir.load(blob, task.key, *task.signature, empty, portable)
        self.assertEqual(fn((3, 1, 2, 1), 2, 1), (3, 3, 3, 3))
        for args in (((1, 2, 3), 1, 1), ((0, 1, 2, 4), 1, 0), ((1, 2, 3, 0), 0, True)):
            with self.assertRaises(ValueError):
                fn(*args)

    def test_independent_oracle_catches_overfit(self):
        target = Contract("record", 0, "xor")
        point = (0, 0, 0)
        problem = Problem(target.key, target.family, target.layout, ((point, 0),))
        candidates, _ = search(problem, "fresh", {}, keep=1)
        admitted, rejected = exact(target, candidates, {}, _wire)
        self.assertFalse(admitted)
        p, expected, actual = rejected[0]["counterexample"]
        self.assertEqual(expected, target.reference(*p))
        self.assertNotEqual(actual, expected)

    def test_bounded_search_preserves_disjoint_split(self):
        self.assertEqual(set(split()["pilot"]) & set(split()["held"]), set())
        source = Contract("numeric", 0, "distance")
        initial = Problem(source.key, source.family, source.layout, source.examples(17))
        self.assertEqual(search(initial, "fixed", {})[0], [])
        matches, stats = search(initial, "fresh", {})
        self.assertLessEqual(stats["attempts"], 96)
        leaf, _, _ = census(matches[0][0], bytes(v for _, v in initial.examples))
        prove_component(leaf.blob, leaf.truth)
        target = Contract("stream", 3, "distance")
        problem = Problem(target.key, target.family, target.layout, target.examples(29))
        result, stats = search(problem, "structural", {digest(leaf.blob): leaf})
        self.assertEqual(stats["attempts"], 1)
        admitted, rejected = exact(target, result, {digest(leaf.blob): leaf}, _wire)
        self.assertEqual(len(admitted), 1)
        self.assertFalse(rejected)
        self.assertNotEqual(source.key, target.key)

    def test_schedule_replay_and_shift(self):
        a = tuple(stream(1009, 120))
        self.assertEqual(a, tuple(stream(1009, 120)))
        self.assertNotEqual(a, tuple(stream(1013, 120)))
        self.assertEqual({e.context for e in a}, {"fast", "thin", "bulk"})
        self.assertEqual({e.task[0] for e in a}, {"numeric", "stream", "record", "graph"})


if __name__ == "__main__":
    unittest.main()
