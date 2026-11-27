"""Independent correctness, interruption, and resource probes for the local runtime."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from exp005 import Controller, fixture, reference, workload
from substrate.local_runtime import LocalRuntime, binary, indexed, initialize
from substrate.machine import Machine, canonical_json, digest
from substrate.registry import Registry


class LocalRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry, cls.keys, cls.machines = fixture(277)

    def runtime(self, directory=None, capacity=8):
        runtime = LocalRuntime(self.registry, directory, capacity)
        runtime.install(self.keys[0])
        return runtime

    def test_cold_warm_and_alternative_kernels_match_every_edge(self):
        for machine in (*self.machines.values(), Machine(("x",), ("y",), (((1, "y"),), ((1, "y"),)), initial=1)):
            kernels = (initialize, indexed, binary) if machine.inputs == ("0", "1") else (initialize, indexed)
            for build in kernels:
                kernel = build(machine)
                for state in range(len(machine.rows)):
                    for symbol in machine.inputs:
                        self.assertEqual(kernel((symbol,), state), reference(machine, (symbol,), state))
        key = self.keys[0]
        runtime = self.runtime()
        trace = ("1", "0", "1")
        expected = reference(self.machines[key], trace)
        self.assertEqual(runtime.reset(key, trace), expected)
        for profile in ("reuse", "rebuild", "revalidate"):
            runtime.activate(key, profile)
            self.assertEqual(runtime.reset(key, trace), expected)

    def test_invalid_artifact_and_hash_are_rejected(self):
        with TemporaryDirectory() as directory:
            registry = Registry(Path(directory))
            key = self.keys[0]
            (registry.path / "admissions.index").write_bytes(canonical_json(self.registry.catalog()))
            (registry.path / f"{key}.json").write_bytes(b"{}")
            runtime = LocalRuntime(registry)
            with self.assertRaisesRegex(ValueError, "admission catalog"):
                runtime.install(key)
            with self.assertRaisesRegex(ValueError, "Invalid capability hash"):
                runtime.install("../invalid")
            with self.assertRaises(KeyError):
                runtime.reset(key, ())

    def test_missing_dependency_blocks_installation(self):
        with TemporaryDirectory() as directory:
            registry = Registry(Path(directory))
            shutil.copy(self.registry.path / "admissions.index", registry.path)
            composed = next(key for key in self.machines if self.registry.get(key).dependencies)
            shutil.copy(self.registry.path / f"{composed}.json", registry.path)
            with self.assertRaises(FileNotFoundError):
                LocalRuntime(registry).install(composed)

    def test_failed_initialization_keeps_prior_role(self):
        runtime = self.runtime()
        old, new = self.keys[:2]
        runtime.install(new)
        runtime.activate(old)
        with patch("substrate.local_runtime.initialize", side_effect=MemoryError("test allocation failure")):
            with self.assertRaises(MemoryError):
                runtime.activate(new)
        self.assertEqual(runtime.role, old)
        self.assertEqual(runtime.reset(new, ("0",)), reference(self.machines[new], ("0",)))

    def test_cache_invalidation_does_not_touch_durable_admission(self):
        key = self.keys[0]
        runtime = self.runtime()
        before = self.registry.catalog()
        runtime.activate(key, "reuse")
        runtime.invalidate(key)
        self.assertIsNone(runtime.role)
        self.assertEqual(runtime.reset(key, ("0",)), reference(self.machines[key], ("0",)))
        with patch("substrate.local_runtime.initialize", wraps=initialize) as build:
            runtime.activate(key, "reuse")
            build.assert_called_once()
        self.assertEqual(self.registry.catalog(), before)

    def test_interrupted_checkpoint_keeps_previous_revision_and_recovers(self):
        key = self.keys[0]
        session = "1" * 32
        with TemporaryDirectory() as directory:
            path = Path(directory)
            runtime = self.runtime(path)
            _, state, version = runtime.advance(key, session, ("1",), 0)
            with patch("substrate.local_runtime._replace_atomically", side_effect=OSError("test interruption")):
                with self.assertRaises(OSError):
                    runtime.advance(key, session, ("0",), version)
            recovered = self.runtime(path)
            self.assertEqual(recovered.advance(key, session, ("0",), version),
                             (*reference(self.machines[key], ("0",), state), 2))
            self.assertEqual(len(list(path.iterdir())), 1)
            with self.assertRaisesRegex(ValueError, "Unexpected checkpoint revision"):
                recovered.advance(key, session, ("0",), version)

    def test_concurrent_revisions_and_switches_serialize(self):
        old, new = self.keys[:2]
        with TemporaryDirectory() as directory, ThreadPoolExecutor(max_workers=2) as workers:
            runtime = self.runtime(Path(directory))
            runtime.install(new)
            runtime.activate(old)
            session = "2" * 32

            def advance():
                try:
                    runtime.advance(old, session, ("1",), 0)
                except ValueError:
                    return "stale"
                return "saved"

            saved, switch, stale = workers.submit(advance), workers.submit(runtime.activate, new), workers.submit(advance)
            self.assertCountEqual((saved.result(timeout=5), stale.result(timeout=5)), ("saved", "stale"))
            switch.result(timeout=5)
            self.assertEqual(runtime.role, new)

    def test_limits_and_checkpoint_schema(self):
        key = self.keys[0]
        with TemporaryDirectory() as directory:
            path = Path(directory)
            runtime = self.runtime(path, capacity=1)
            with self.assertRaisesRegex(ValueError, "install capacity"):
                runtime.install(self.keys[1])
            with self.assertRaisesRegex(ValueError, "bounded tuple"):
                runtime.reset(key, ("0",) * 4097)
            with self.assertRaisesRegex(ValueError, "Input outside contract"):
                runtime.reset(key, ("X",))
            session = "3" * 32
            payload = {"key": key, "state": 999, "revision": 1}
            (path / f"{session}.json").write_bytes(canonical_json({"payload": payload, "checksum": digest(canonical_json(payload))}))
            with self.assertRaisesRegex(ValueError, "Checkpoint is corrupt"):
                runtime.advance(key, session, ("0",), 1)

    def test_controller_only_acts_on_observed_demands(self):
        records = workload(999, 32, self.keys)
        calibration = {"kernels": {"ordinary": {"median": 2000}, "fast": {"median": 1000}},
                       "switch_pair_ns": {"reuse": {"median": 100}}}
        adaptive = Controller("adaptive", self.keys, "reuse", calibration)
        selective = Controller("selective", self.keys, "reuse", calibration)
        # Feed an explicit sequence with a reversal after an observed window.
        for controller in (adaptive, selective):
            controller.counts.update([self.keys[0]] * 8)
            self.assertEqual(controller.decide(self.keys[0]), self.keys[0])
            controller.counts.update([self.keys[1]] * 8)
        self.assertEqual(adaptive.decide(self.keys[0]), self.keys[1])
        self.assertEqual(selective.decide(self.keys[0]), self.keys[0])
        selective.counts.update([self.keys[1]] * 8)
        self.assertEqual(selective.decide(self.keys[0]), self.keys[1])
        self.assertEqual(len(records), 1536)
