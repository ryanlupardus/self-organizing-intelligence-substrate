import itertools
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from benchmark import experiment
from substrate.evaluator import BITS, Task, make_tasks, run_session
from substrate.learn import ModelReply, model_candidate
from substrate.machine import Machine, compose, digest, equivalent
from substrate.registry import Registry
from substrate.simulator import DEFAULT_NODES, Node, decode_package, encode_package


def small():
    return Machine(BITS, BITS, (((0, "0"), (0, "1")),))


class MachineTests(unittest.TestCase):
    def test_canonical_permutation_and_unreachable_state(self):
        a = Machine(BITS, BITS, (((1, "1"), (0, "0")), ((1, "0"), (0, "1"))))
        b = Machine(BITS, BITS, (((0, "0"), (2, "1")), ((1, "1"), (1, "0")),
                                ((0, "1"), (2, "0"))), initial=2)
        self.assertEqual(a.serialize(), b.serialize())
        self.assertTrue(equivalent(a, b).equivalent)
        self.assertEqual(Machine.deserialize(a.serialize()), a)
        with self.assertRaises(ValueError):
            Machine.deserialize(a.serialize() + b" ")

    def test_minimization_and_invalid_inputs(self):
        redundant = Machine(BITS, BITS, (((1, "0"), (0, "1")), ((0, "0"), (1, "1"))))
        self.assertEqual(redundant.minimize(), small())
        with self.assertRaises(ValueError):
            small().run(("2",))
        with self.assertRaises(ValueError):
            Machine(BITS, BITS, (((True, "0"), (0, "1")),))

    def test_shortest_counterexample_agrees_with_enumeration(self):
        base = small()
        other = Machine(BITS, BITS, (((0, "0"), (1, "1")), ((1, "1"), (1, "1"))))
        shortest = equivalent(base, other).counterexample
        self.assertEqual(shortest, ("1", "0"))
        for size in range(len(shortest)):
            for trace in itertools.product(BITS, repeat=size):
                self.assertEqual(base.run(trace), other.run(trace))
        self.assertNotEqual(base.run(shortest), other.run(shortest))

    def test_compositions_match_direct_execution(self):
        components, _ = make_tasks(11)
        left, right = [item.reference for item in components[:2]]
        cascade = compose("cascade", left, right).minimize()
        xor = compose("xor", left, right).minimize()
        for trace in itertools.product(BITS, repeat=5):
            self.assertEqual(cascade.run(trace), right.run(left.run(trace)))
            self.assertEqual(xor.run(trace), tuple(str(int(a != b)) for a, b in zip(left.run(trace), right.run(trace))))


class GateTests(unittest.TestCase):
    def setUp(self):
        self.scratch = TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.path = Path(self.scratch.name)
        self.registry = Registry(self.path / "registry")

    def test_candidate_budget_failure_is_preserved(self):
        task = make_tasks(11)[0][0]
        path = self.path / "candidate"
        with self.assertRaisesRegex(RuntimeError, "query budget"):
            run_session(task, "classical", path, max_queries=1)
        events = [json.loads(line) for line in (path / "oracle.jsonl").read_bytes().splitlines()]
        self.assertEqual(events[-1]["event"], "failed")
        self.assertEqual(events[-1]["metrics"]["membership_queries"], 1)
        self.assertFalse(self.registry.catalog())

    def test_unindexed_package_does_not_admit_itself(self):
        key = digest(small().serialize())
        (self.registry.path / f"{key}.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "admission catalog"):
            self.registry.get(key)

    def test_wrong_behavior_cannot_be_admitted(self):
        task = make_tasks(11)[0][0]
        with self.assertRaisesRegex(ValueError, "Admission counterexample"):
            self.registry.admit(task, small(), None, {}, self.path / "traces")
        self.assertFalse(self.registry.catalog())

    def test_persistence_install_rollback_and_revocation(self):
        task = Task("identity", "test", small(), 29)
        key = self.registry.admit(task, task.reference, None, {"task": task.name}, self.path / "traces")
        reloaded = Registry(self.registry.path)
        package = reloaded.audit({task.name: task})[key]
        node = Node(DEFAULT_NODES[1], reloaded.catalog())
        node.apply([key], {key: package.blob})
        self.assertEqual(node.execute(key, ("0", "1"))[0], ("0", "1"))
        with self.assertRaisesRegex(ValueError, "admission catalog"):
            node.apply([key], {key: package.blob + b" "})
        self.assertEqual(node.execute(key, ("1",))[0], ("1",))
        self.assertEqual(node.retire(key), [key])
        with self.assertRaisesRegex(ValueError, "admission catalog"):
            node.apply([key], {key: package.blob})

    def test_decompression_bound_and_trailing_data(self):
        blob = b"t" * 5000
        wire = encode_package(blob)
        self.assertEqual(decode_package(wire, len(blob)), blob)
        with self.assertRaises(ValueError):
            decode_package(wire, len(blob) - 1)
        with self.assertRaises(ValueError):
            decode_package(wire + b"x", len(blob))

    def test_exact_prefix_cache_requires_same_capability(self):
        node = Node(DEFAULT_NODES[1], {})
        node.remember("a", ("0", "1"), ("1", "0"))
        self.assertIsNone(node.recall("a", ("0",), prefix=False))
        self.assertEqual(node.recall("a", ("0",), prefix=True), ("1",))
        self.assertIsNone(node.recall("b", ("0",), prefix=True))
        self.assertIsNone(node.recall("a", ("1",), prefix=True))

    def test_model_can_query_and_revise_without_tools_or_credentials(self):
        machine = json.loads(small().serialize())
        adapter = self.path / "adapter.py"
        engine = str(Path(__file__).resolve().parents[1])
        adapter.write_text(
            "import json, sys\n"
            f"sys.path.insert(0, {engine!r})\n"
            "from candidate_worker import Channel\n"
            "from substrate.learn import ModelReply, model_candidate\n"
            "public = json.loads(sys.stdin.readline())\n"
            f"correct = {machine!r}\n"
            "wrong = {**correct, 'transitions': [[[0, '0'], [0, '0']]]}\n"
            "actions = iter([{'op':'membership','trace':['1']}, {'op':'propose','machine':wrong}, "
            "{'op':'propose','machine':correct}])\n"
            "channel = Channel()\n"
            "def client(prompt):\n"
            "    action = next(actions)\n"
            "    if action.get('machine') is correct:\n"
            "        assert json.loads(prompt)['feedback'][-1]['trace'] == ['1']\n"
            "    return ModelReply(action, 20, 10)\n"
            "model_candidate(channel, public, client)\n"
            "channel.exchange({'op':'done','recipe':None})\n",
            encoding="utf-8",
        )
        task = Task("identity", "test", small(), 29)
        candidate, _, attempts, metrics = run_session(
            task, "model", self.path / "model", command=[sys.executable, "-I", "-B", str(adapter)])
        self.assertEqual(candidate, small())
        self.assertEqual(attempts, 2)
        self.assertEqual(metrics["llm_calls"], 3)
        self.assertEqual(metrics["llm_input_tokens"], 60)
        self.assertEqual(metrics["counterexamples"], 1)

    def test_end_to_end_and_independent_replay(self):
        output = self.path / "evidence"
        actual = experiment(output, seeds=(11,))
        self.assertEqual(experiment(output, verify=True), actual)
        trial = actual["trials"][0]
        self.assertTrue(any(row.get("correct_while_disconnected", 0) for row in trial["placement"]))
        self.assertTrue(any(row.get("outage_edge_split", 0) for row in trial["organization"]))
        self.assertTrue(all(row.get("edge_split_jobs", 0) == 0 for row in trial["organization"]
                            if row["policy"] == "no-peering"))


if __name__ == "__main__":
    unittest.main()
