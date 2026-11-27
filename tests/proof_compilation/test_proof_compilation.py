from itertools import product
import unittest

from substrate import bounded_ir as ir
from substrate.bounded_contracts import Contract, Leaf, Mismatch, SCALAR_NAMES, verify_root
from substrate.bounded_native import portable
from substrate.bounded_search import A, B, C, edits
from substrate.lifecycle import Cost
from substrate.machine import digest
from substrate.proof_compilation.discovery import catalogue, learn_inventory, observe, split, Solver
from substrate.proof_compilation.economics import break_even, crossover
from substrate.proof_compilation.lowering import activate_verified, compile_factor
from substrate.proof_compilation.verification import FactorAuthority, FactorProof, verify_derivative


class ProofCompilationTests(unittest.TestCase):
    def linked(self, contract, body):
        arg = ir.component(body)
        truth = bytes(int(c) for c in body[1])
        leaf = Leaf(arg, truth)
        key = digest(arg)
        head = 'scan' if contract.family == 'stream' else 'record'
        root = ir.Program(contract.key, (head, contract.layout, ('ref', key), A, B, C)).serialize()
        return root, {key: leaf}

    def test_full_domains_match_compiled_for_every_layout_and_rule(self):
        authority = FactorAuthority()
        for family, layout, rule in product(('stream', 'record'), range(4), SCALAR_NAMES):
            contract = Contract(family, layout, rule)
            linked, deps = self.linked(contract, edits(rule))
            certified = authority.prove(contract, linked, deps.__getitem__, Cost(), False)
            exhaustive = verify_root(contract, linked, lambda k: deps[k].blob, portable)
            self.assertEqual(certified.point_count, exhaustive['points'])
            derivative = compile_factor(certified)
            admitted = verify_derivative(contract, derivative, certified)
            self.assertTrue(admitted['verified_source_binding'])
            self.assertFalse(verify_derivative(contract, derivative)['verified_source_binding'])
            run = activate_verified(contract, derivative)
            self.assertTrue(all(run(*p) == contract.reference(*p) for p in contract.points()))

    def test_wrong_root_with_correct_component_is_refuted(self):
        contract = Contract('record', 2, 'clip')
        root, deps = self.linked(contract, edits('clip'))
        authority = FactorAuthority()
        authority.prove(contract, root, deps.__getitem__, Cost())
        bad = ir.read(root)['body']
        bad[1] = 1
        with self.assertRaises(Mismatch):
            authority.prove(contract, ir.Program(contract.key, bad).serialize(), deps.__getitem__, Cost())
        bad[1], bad[4] = 2, ['arg', True]
        with self.assertRaises(ValueError):
            authority.prove(contract, ir.Program(contract.key, bad).serialize(), deps.__getitem__, Cost())

    def test_wrong_leaf_and_fresh_compiled_hash_never_attest(self):
        contract = Contract('stream', 1, 'distance')
        wrong, deps = self.linked(contract, edits('clip'))
        with self.assertRaises(Mismatch):
            FactorAuthority().prove(contract, wrong, deps.__getitem__, Cost())
        root, deps = self.linked(contract, edits('distance'))
        proof = FactorAuthority().prove(contract, root, deps.__getitem__, Cost())
        artifact = compile_factor(proof)
        wrong = artifact[:-1] + bytes((artifact[-1] ^ 1,))
        self.assertNotEqual(digest(artifact), digest(wrong))
        with self.assertRaises(ValueError):
            verify_derivative(contract, wrong, proof)
        with self.assertRaises(ValueError):
            verify_derivative(contract, artifact[:36] + bytes(32) + artifact[68:], proof)
        with self.assertRaises(ValueError):
            activate_verified(contract, artifact)((0, 0, 0, 0), 0, True)

    def test_root_fallback_retains_full_contract(self):
        contract = Contract('graph', 2, 'reach')
        root = ir.Program(contract.key, ('graph', 'rows', 2, A, B, C)).serialize()
        authority = FactorAuthority()
        proof = authority.prove(contract, root, {}.__getitem__, Cost())
        self.assertEqual(proof['points'], 1024)
        with self.assertRaises(ValueError):
            authority.prove(contract, root, {}.__getitem__, Cost(), False)
        with self.assertRaises(ValueError):
            compile_factor(proof)

    def test_behavior_only_has_no_task_identity_and_can_link(self):
        self.assertEqual(len(split()['evaluation']), len(catalogue()))
        inventory, _ = learn_inventory()
        solver = Solver('structural', inventory)
        contract = Contract('record', 3, 'clip')
        observations = observe(contract, 'behavior', 592)
        self.assertEqual(tuple(vars(observations)), ('signature', 'examples', 'permitted_layouts'))
        self.assertEqual(observations.permitted_layouts, (0, 1, 2, 3))
        self.assertEqual(observations.examples, observe(contract, 'sketch', 592).examples)

        def check(body, deps):
            root = ir.Program(contract.key, body).serialize()
            proof = FactorAuthority().prove(contract, root, deps.__getitem__, Cost())
            return isinstance(proof, FactorProof), None

        row = solver.solve(observations, 'anonymous', check, Cost())
        self.assertTrue(row['linked'])

    def test_break_even_and_sustained_crossover(self):
        self.assertIsNone(break_even(0, 0))
        self.assertEqual(break_even(-10, 2), 6)
        self.assertEqual(break_even(1, -1), 0)
        self.assertEqual(crossover((4, 0, 3, 0), (2, 1, 2, 3)), 4)
        self.assertIsNone(crossover((4, 0, 4), (2, 3, 2)))


if __name__ == '__main__':
    unittest.main()
