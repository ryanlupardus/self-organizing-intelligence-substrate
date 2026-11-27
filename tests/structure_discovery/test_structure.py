import ast
from pathlib import Path
import unittest

from substrate.lifecycle import Cost
from substrate.machine import canonical_json, digest
from substrate.structure_discovery import audit, authority, language, learning, search, study, tasks


class StructureDiscoveryTests(unittest.TestCase):
    def test_signatures_hide_wrapper(self):
        shared = [task for task in tasks.held_out() if task.signature == language.Signature(('p', 'w'), 'p')]
        self.assertGreaterEqual(len({t.family for t in shared}), 3)
        self.assertEqual({f.name for f in search.Observation.__dataclass_fields__.values()}, {'signature', 'examples'})
        solver_source = ast.parse(Path(search.__file__).read_text(encoding='utf-8'))
        imports = [n.module for n in ast.walk(solver_source) if isinstance(n, ast.ImportFrom)]
        self.assertTrue(set(imports) <= {'collections', 'dataclasses', 'itertools', 'language'})
        self.assertEqual(len(tasks.split()['held_out']), 15)

    def test_exhaustive_conventional_and_compiler(self):
        for task in (*tasks.held_out(), *tasks.teaching(), *tasks.development()):
            with self.subTest(task=task.name):
                auth = authority.Authority()
                blob = language.artifact(task.signature, task.conventional, task.key())
                proof, witness = auth.root(task.signature, blob, task.truth())
                self.assertTrue(proof)
                self.assertIsNone(witness)
                table = authority.compile_table(task.signature, task.key(), task.conventional, {})
                checked = auth.derivative(task.signature, task.key(), table, task.truth())
                with self.assertRaises(ValueError):
                    checked(tuple(True for _ in task.signature.inputs))

    def test_wrong_state_wiring_and_compiled_behavior(self):
        cases = audit.challenges()
        self.assertEqual(len(cases), 8)
        self.assertIn('witness', cases['drops_reset'])
        self.assertIn('witness', cases['substitution_of_independently_verified_same_type_leaf'])
        self.assertIn('error', cases['wrong_table_fresh_hash'])
        self.assertEqual(len(audit.alternative_decompositions()), 3)

    def test_blind_boundary_extracted_and_composed(self):
        lesson = tasks.teaching()[0]
        lib, auth = learning.Library(), authority.Authority()
        got = study.acquisition(lesson, lesson.truth(), lesson.key(), lesson.observe(321), 'structural',
                                lib, auth, digest, Cost())
        self.assertIsNotNone(got['retention'])
        leaf, = lib.components.values()
        self.assertEqual(leaf.signature, language.Signature(('w', 'w'), 'w'))
        self.assertNotEqual(leaf.key, got['proof']['artifact'])
        self.assertFalse(learning.equivalent_primitive(leaf.signature, leaf.truth))
        task = next(t for t in tasks.held_out() if t.name == 'mixed-rolling-update')
        result = study.acquisition(task, task.truth(), task.key(), task.observe(321), 'structural',
                                   lib, auth, digest, Cost())
        self.assertIsNotNone(result['proof'])
        self.assertIn(leaf.key, result['proof']['dependencies'])
        self.assertIsNone(audit.remove_components(task.observe(321), task, auth, (leaf.key,), ())['body'])

    def test_oversize_and_noncanonical_are_rejected(self):
        sig = language.Signature(('w',), 'w')
        body = ('arg', 0)
        for _ in range(15):
            body = ('xor', body, ('lit', 'w', 0))
        truth = bytes(range(4))
        key = language.contract_key(sig, truth)
        with self.assertRaises(ValueError):
            authority.Authority().root(sig, language.artifact(sig, body, key), truth)
        with self.assertRaises(ValueError):
            authority.Authority().root(sig, language.artifact(sig, ('arg', 0), key) + b' ', truth)

    def test_budget_and_deterministic_ledger(self):
        a = study.run(3001, digest, pilot=True)
        b = study.run(3001, digest, pilot=True, timing=False)
        self.assertEqual(canonical_json(study.semantic(a)), canonical_json(study.semantic(b)))
        for row in a['rows']:
            for cell in row['arms'].values():
                self.assertLessEqual(cell['proofs'], search.PROOFS)
                self.assertLessEqual(cell['attempts'], search.BUDGET)
        ledger = study.amortize(a, 1, True)
        for row in ledger:
            for arm in study.ARMS:
                self.assertGreaterEqual(row['arms'][arm]['total_ns'], row['arms']['conventional']['total_ns'])
                self.assertEqual(row['arms'][arm]['local_ns'] + row['shared']['network_ns'],
                                 row['arms'][arm]['total_ns'])

