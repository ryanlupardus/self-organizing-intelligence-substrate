import unittest
from dataclasses import replace

import exp007
from substrate.computation import Program
from substrate.machine import digest
from substrate.mobility import (
    Admission, Artifact, DemandHistory, Destination, EXISTING, Link, NEW, Plan, REMOTE, RUNTIME_BYTES,
    Resources, Work, activate, coordinate, decode_wire, offer_cost, remote_cost, total,
)
from substrate.mobility_benchmark import Catalog, Client, execute
from substrate.mobility_study import contract_for, stream
from substrate.representation import Descriptor, encode
from substrate.representation_study import expected
from substrate.synthesis import factored


def artifact(key, sized=128):
    return Artifact(key, "layout", sized, sized, 50_000, 10_000, 800, 700)


class TrustTests(unittest.TestCase):
    def setUp(self):
        self.contract = contract_for((883, "pilot-mux", 0))
        self.blob = encode(self.contract, Descriptor("dense"))
        self.key = digest(self.blob)
        self.wire = exp007._wire(self.blob)

    def test_admission_scoped_independent_and_revocable(self):
        a, b = Admission(), Admission()
        self.assertFalse(a.prove(self.contract, self.wire, self.key, "layout")[2])
        self.assertTrue(a.prove(self.contract, self.wire, self.key, "layout")[2])
        self.assertFalse(b.prove(self.contract, self.wire, self.key, "layout")[2])
        wrong = contract_for((883, "pilot-random", 0))
        with self.assertRaises(ValueError):
            a.prove(wrong, self.wire, self.key, "layout")
        a.invalidate()
        self.assertFalse(a.prove(self.contract, self.wire, self.key, "layout")[2])
        with self.assertRaises(ValueError):
            a.prove(self.contract, self.wire, self.key, "ir")

    def test_payload_corruption_and_oversized_expansion(self):
        import zlib
        from substrate.mobility import MAX_ARTIFACT
        body = b"\x01" + zlib.compress(b"a" * (MAX_ARTIFACT + 1))
        zip_bomb = bytes.fromhex(self.key) + len(body).to_bytes(4, "big") + body
        for blob in (self.wire[:-1], self.wire[:36] + b"\x03" + self.wire[37:],
                     self.wire[:-1] + bytes((self.wire[-1] ^ 16,)), zip_bomb):
            with self.subTest(length=len(blob)):
                with self.assertRaises(ValueError):
                    decode_wire(blob, self.key)

    def test_content_address_does_not_make_wrong_root_correct(self):
        right = factored(self.contract)
        bad = Program(right.contract_key, (("lit", 0), *right.fields[1:])).serialize()
        with self.assertRaises(ValueError):
            Admission().prove(self.contract, exp007._wire(bad), digest(bad), "ir")
        job = [(("u0", "u2", "uf"), len(self.contract.machine.rows) - 1)]
        self.assertEqual([activate(self.contract, self.blob, "layout")(*j) for j in job],
                         expected(self.contract, job))


class MobilityTests(unittest.TestCase):
    def test_reserve_survives_shrink_and_an_infeasible_install(self):
        reserved, cached, too_big = artifact("reserve"), artifact("cache"), artifact("big", 2048)
        storage = Resources(300, RUNTIME_BYTES + 4000, 100)
        dest = Destination((reserved,))
        self.assertTrue(dest.install(cached, storage))
        self.assertFalse(dest.install(too_big, storage))
        self.assertTrue(dest.resident(cached))
        dest.shrink(replace(storage, storage=128))
        self.assertTrue(dest.resident(reserved))
        self.assertFalse(dest.resident(cached))
        dest.invalidate()
        self.assertTrue(dest.resident(reserved))

    def test_reactive_and_online_forecast_observe_only_past(self):
        state = DemandHistory()
        initial, observed = Work(10, 24, 24, 1), Work(20, 24, 24, 1)
        self.assertEqual(state.forecast(initial, "rpc", "learned")[0], initial)
        for _ in range(4):
            state.observe(initial, "rpc", observed, "learned")
        self.assertGreater(state.forecast(initial, "rpc", "learned")[0].requests, 10)
        self.assertEqual(state.forecast(initial, "bulk", "learned")[0], initial)

    def test_decision_isolated_from_realized_link_and_demand(self):
        case = next(iter(stream(907, "rpc", 12, True)))[0]
        altered = replace(case, actual=replace(case.actual, requests=4096),
                          link=replace(case.link, up=False, bandwidth=4000))
        candidates = [artifact("indexed"), artifact("compact"), artifact("projected")]
        choices_a = Client().choices(case, candidates, case.public, {}, "conventional", 0)
        choices_b = Client().choices(altered, candidates, altered.public, {}, "conventional", 0)
        self.assertEqual(choices_a, choices_b)

    def test_retention_catalog_is_bounded(self):
        kept = Catalog()
        for i in range(10):
            self.assertTrue(kept.keep((i, "compact"), artifact(str(i), 2048)))
        self.assertEqual(len(kept.source), 4)
        self.assertEqual(kept.occupancy, 8192)
        self.assertFalse(kept.keep(("big", "compact"), artifact("big", 8193)))
        self.assertEqual(len(kept.source), 4)

    def test_pair_optimizer_prices_conflicting_remote_requests(self):
        a = artifact("contract")
        link = Link(10**8, 500, 0, 20_000_000)
        work = Work(4, 10, 10, 1)
        resource = Resources(2048, RUNTIME_BYTES + 2000, 100)
        remote, transfer = Plan(REMOTE, a), Plan(EXISTING, a)
        self.assertLess(offer_cost(remote, work, link, resource), offer_cost(transfer, work, link, resource))
        chosen = coordinate([[remote, transfer], [remote, transfer]], [work, work], [link, link], [resource, resource])
        self.assertEqual({item.strategy for item in chosen}, {REMOTE, EXISTING})
        self.assertEqual(remote_cost(work, link, a)["bytes"], 4 * (10 + 10 + 24) + 40)

    def test_partition_defer_or_reserve_without_unsafe_install(self):
        a = artifact("contract")
        case = next(cases[1] for cases in stream(907, "shift", 36, True)
                    if not cases[1].link.up and cases[1].task[1] != "reserve")
        user = Client()
        picked, ledger, _ = execute(user, case, Plan(REMOTE, a), {}, [a], case.hint, case.public, "forecast")
        self.assertEqual(picked.strategy, REMOTE)
        self.assertEqual(ledger["deferred"], case.actual.requests)
        self.assertGreaterEqual(ledger["interruption"], case.link.repair_ns)
        alternative = replace(case, task=(907, "reserve", 0))
        picked, ledger, _ = execute(user, alternative, Plan(REMOTE, a), {}, [a], case.hint, case.public, "forecast")
        self.assertTrue(picked.reserve)
        self.assertNotIn("deferred", ledger)
        self.assertEqual(total(ledger), sum(ledger[k] for k in ("network", "queue", "execution", "interruption")))

    def test_local_warm_reuse_does_not_charge_remote_or_revalidation(self):
        found = artifact("contract")
        case = next(iter(stream(907, "rpc", 12, True)))[0]
        user = Client()
        _, first, _ = execute(user, case, Plan(EXISTING, found), {}, [found], case.hint, case.public, "forecast")
        _, warm, _ = execute(user, case, Plan(EXISTING, found, user.cache.resident(found)), {}, [found],
                             case.hint, case.public, "forecast")
        self.assertGreater(first["admission"], 0)
        self.assertGreater(first["bytes"], 0)
        self.assertEqual(warm["admission"], 0)
        self.assertEqual(warm["bytes"], 0)
        self.assertEqual(warm["execution"], first["execution"])


if __name__ == "__main__":
    unittest.main()
