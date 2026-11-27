import json
import unittest
import zlib

from substrate.machine import Machine, canonical_json, digest
from substrate.representation import Contract, Descriptor, encode, load, load_closure, verify, MAX_BYTES
from substrate.representation_study import COMPOSITE, candidate, expected, generic_order, make_task, traces


class RepresentationTests(unittest.TestCase):
    def setUp(self):
        self.contract = Contract(Machine(("0", "1"), ("0", "1"),
                                         (((0, "0"), (1, "1")), ((1, "1"), (0, "0")), ((2, "1"), (2, "0"))), 1))

    def test_all_layouts_with_explicit_checkpoint_state(self):
        jobs = [((), 2), (("0", "1", "0", "0", "1"), 2), (("1", "1", "0"), None)]
        correct = expected(self.contract, jobs)
        for layout in ("reference", "map", "dense", "sparse", "packed", "columns", "binary", "rows", "pairs"):
            for encoding in ("identity", "reverse"):
                with self.subTest(layout=layout, encoding=encoding):
                    blob = encode(self.contract, Descriptor(layout, encoding, "deflate"))
                    executable = load(blob, None)
                    self.assertTrue(verify(self.contract, executable)["equivalent"])
                    self.assertEqual([executable.request(*job) for job in jobs], correct)
                    trace, start = jobs[1]
                    prefix, state = executable.request(trace[:2], start)
                    tail, state = executable.request(trace[2:], state)
                    self.assertEqual((prefix + tail, state), correct[1])
                    with self.assertRaises(ValueError):
                        executable.request(("2",), start)
                    with self.assertRaises(ValueError):
                        executable.request(trace, True)

    def test_contract_keeps_unreachable_states_and_reset_id(self):
        rebuilt = Contract.deserialize(self.contract.serialize())
        self.assertEqual(rebuilt, self.contract)
        normalized = Contract(self.contract.machine.canonical())
        self.assertNotEqual(normalized.key, self.contract.key)

    def test_logical_state_mismatch_is_rejected_even_when_output_is_equivalent(self):
        contract = Contract(Machine(("a",), ("x",), (((0, "x"),), ((1, "x"),))))
        blob = encode(contract, Descriptor("dense"))
        record = json.loads(blob[1:])
        record["data"][1] = [0, "x"]
        with self.assertRaisesRegex(ValueError, "Logical transition differs"):
            verify(contract, load(b"R" + canonical_json(record), None))

    def test_reachable_output_difference_supplies_a_witness(self):
        blob = encode(self.contract, Descriptor("dense"))
        record = json.loads(blob[1:])
        record["data"][2][1] = "0"
        with self.assertRaisesRegex(ValueError, "Behavior differs"):
            verify(self.contract, load(b"R" + canonical_json(record), None))

    def test_malformed_wire_payload_and_digest_are_rejected(self):
        blob = encode(self.contract, Descriptor("packed"))
        record = json.loads(blob[1:])
        record["data"] = "AA=="
        with self.assertRaises(ValueError):
            load(b"R" + canonical_json(record), None)
        with self.assertRaisesRegex(ValueError, "compressed artifact"):
            load(b"Z" + zlib.compress(b"x" * (MAX_BYTES + 1)), None)
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            load_closure(digest(blob), lambda key: b"R" + canonical_json(record))

    def test_composite_dependencies_are_verified_and_can_be_reused(self):
        for seed in (101, 102):
            task = make_task("product", seed)
            self.assertIn(COMPOSITE, generic_order(task))
            blobs = {}
            result, first, deps = candidate(task, COMPOSITE, blobs)
            jobs = traces(task.contract, seed, "calibration")
            self.assertEqual([first.request(*job) for job in jobs], expected(task.contract, jobs))
            self.assertEqual(len(result["checks"]), 3)
            repeated, _, _ = candidate(task, COMPOSITE, blobs, deps,
                                       {value.contract_key: key for key, value in deps.items()})
            self.assertEqual(repeated["key"], result["key"])
            self.assertEqual(set(repeated["checks"]), {result["key"]})
            self.assertEqual(set(repeated["reused_dependencies"]), set(deps))
            with self.assertRaises(KeyError):
                load_closure(result["key"], {result["key"]: blobs[result["key"]]}.__getitem__)


if __name__ == "__main__":
    unittest.main()
