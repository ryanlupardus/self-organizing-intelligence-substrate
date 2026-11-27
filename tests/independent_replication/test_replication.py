import ast
from dataclasses import fields
import hashlib
import unittest

from substrate.independent_replication import audit, data, study
from substrate.structure_discovery import authority, language, search


class ReplicationTest(unittest.TestCase):
    def test_freeze_and_catalogue_are_separate(self):
        record = data.provenance(check_history=False)
        root = data.ROOT / record['generator_command'][2]
        imports = [node for node in ast.walk(ast.parse(root.read_bytes()))
                   if isinstance(node, (ast.Import, ast.ImportFrom))]
        self.assertEqual([node.module if isinstance(node, ast.ImportFrom) else node.names[0].name
                          for node in imports], ['itertools', 'json'])
        self.assertEqual([field.name for field in fields(search.Observation)], ['signature', 'examples'])
        split = data.separation(data.load())
        self.assertEqual((split['prior_contracts'], split['frozen_contracts'], split['overlaps']), (19, 21, 0))

    def test_paired_schedule_starts_with_each_task_once(self):
        tasks = data.load()
        first = list(study.plan(tasks, 4319, 120))
        self.assertEqual(len(first), 120)
        self.assertEqual({task.name for meta, task in first if meta['first']}, set(tasks))
        self.assertEqual(sum(meta['first'] for meta, _ in first), len(tasks))
        for meta, task in first:
            obs = task.observe(meta['sample_seed'])
            self.assertEqual(set(meta['order']), set(study.ARMS[1:]))
            self.assertLessEqual(len(obs.examples), 14)
            self.assertEqual(len(obs.examples), len({point for point, _ in obs.examples}))

    def test_reproved_historical_components_and_malformed_cases(self):
        def load(key):
            blob = (data.UPSTREAM / 'objects' / key).read_bytes()
            self.assertEqual(key, hashlib.sha256(blob).hexdigest())
            return blob

        legacy = audit.initial(load)
        self.assertEqual(len(legacy), 3)
        result = audit.negative_cases(audit.contracts(), legacy)
        self.assertEqual(len(result), 5)
        self.assertNotEqual(*result['valid_leaf_wrong_relation'][1:])

    def test_compact_backend_matches_independent_conventional_source(self):
        checker = authority.Authority()
        for task in data.load().values():
            sig, key, truth = task.signature, task.key(), task.expected
            proof, witness = checker.root(sig, language.artifact(sig, task.conventional, key), truth)
            self.assertTrue(proof)
            self.assertIsNone(witness)
            compiled = authority.compile_table(sig, key, task.conventional, {})
            self.assertEqual(compiled, language.parity_blob(sig, key, truth))
            checker.derivative(sig, key, compiled, truth)
