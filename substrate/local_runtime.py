"""Bounded local execution of already admitted Mealy packages."""

from dataclasses import dataclass
import json
import os
import re
from tempfile import NamedTemporaryFile
from threading import RLock

from .machine import canonical_json, digest
from .registry import _replace_atomically, _valid_hash, inspect_package


def lookup(registry, key):
    if not _valid_hash(key):
        raise ValueError("Invalid capability hash")
    with (registry.path / f"{key}.json").open("rb") as file:
        blob = file.read(262145)
    if len(blob) > 262144:
        raise ValueError("Package byte limit exceeded")
    return blob


def verify_tree(registry, key):
    authority = registry.catalog()
    verified = {}
    visiting = set()

    def visit(item):
        if item in verified:
            return
        if item in visiting or len(verified) + len(visiting) >= 32:
            raise ValueError("Invalid dependency graph or dependency limit exceeded")
        visiting.add(item)
        package = inspect_package(item, lookup(registry, item), authority)
        for dependency in package.dependencies:
            visit(dependency)
        visiting.remove(item)
        verified[item] = package

    visit(key)
    return verified[key]


def indexed(machine):
    """Conventional generic interpreter with columns already bound."""
    columns = {symbol: pos for pos, symbol in enumerate(machine.inputs)}
    rows = machine.rows

    def run(trace, state):
        result = []
        for symbol in trace:
            state, output = rows[state][columns[symbol]]
            result.append(output)
        return tuple(result), state

    return run


def initialize(machine):
    """Lower the table into per-state transition maps and check every edge."""
    if len(machine.rows) * len(machine.inputs) > 8192:
        raise ValueError("Initialization transition limit exceeded")
    rows = tuple(dict(zip(machine.inputs, row)) for row in machine.rows)
    for state, row in enumerate(machine.rows):
        for symbol, edge in zip(machine.inputs, row):
            if rows[state][symbol] != edge:
                raise ValueError("Lowered transition differs from admitted machine")

    def run(trace, state):
        result = []
        for symbol in trace:
            state, output = rows[state][symbol]
            result.append(output)
        return tuple(result), state

    return run


def binary(machine):
    """Hand-written binary transition loop, specialized to the benchmark alphabet."""
    if machine.inputs != ("0", "1"):
        raise ValueError("Binary benchmark kernel requires inputs 0 and 1")
    zeros, ones = zip(*machine.rows)

    def run(trace, state):
        result = []
        for symbol in trace:
            state, output = (zeros if symbol == "0" else ones)[state]
            result.append(output)
        return tuple(result), state

    return run


@dataclass(frozen=True)
class Installed:
    package: object
    ordinary: object


class LocalRuntime:
    """One local owner. Runtime caches and slots cannot write the registry."""

    def __init__(self, registry, state_path=None, capacity=8):
        self.registry = registry
        self.state_path = state_path
        self.capacity = capacity
        self._lock = RLock()
        self._installed = {}
        self._kernels = {}
        self._active = (None, None)

    @property
    def role(self):
        with self._lock:
            return self._active[0]

    def install(self, key):
        with self._lock:
            if key not in self._installed:
                if len(self._installed) >= self.capacity:
                    raise ValueError("Local install capacity exceeded")
                package = verify_tree(self.registry, key)
                self._installed[key] = Installed(package, indexed(package.machine))
            return self._installed[key].package

    def activate(self, key, profile="rebuild"):
        with self._lock:
            current = self._installed[key].package
            if profile == "revalidate":
                if verify_tree(self.registry, key).blob != current.blob:
                    raise ValueError("Installed package changed since admission")
            elif profile not in ("reuse", "rebuild"):
                raise ValueError("Invalid initialization profile")
            kernel = self._kernels.get(key) if profile == "reuse" else None
            if kernel is None:
                kernel = initialize(current.machine)
                if profile == "reuse":
                    self._kernels[key] = kernel
            self._active = (key, kernel)

    def invalidate(self, key):
        """Discard acceleration only. In-flight requests finish under the lock."""
        with self._lock:
            self._kernels.pop(key, None)
            if self._active[0] == key:
                self._active = (None, None)

    def _run(self, key, trace, state=None):
        installed = self._installed[key]
        machine = installed.package.machine
        if type(trace) not in (tuple, list) or len(trace) > 4096:
            raise ValueError("Trace must be a bounded tuple or list")
        if any(type(symbol) is not str or symbol not in machine.inputs for symbol in trace):
            raise ValueError("Input outside contract")
        active, kernel = self._active
        return (kernel if active == key else installed.ordinary)(trace, machine.initial if state is None else state)

    def reset(self, key, trace):
        with self._lock:
            return self._run(key, trace)

    def advance(self, key, session, trace, revision):
        """Extend one trace with a compare-and-set revision and an atomic checkpoint."""
        if self.state_path is None or type(session) is not str or not re.fullmatch(r"[0-9a-f]{32}", session):
            raise ValueError("Invalid session or checkpoint directory")
        if type(revision) is not int or revision < 0:
            raise ValueError("Invalid checkpoint revision")
        with self._lock:
            machine = self._installed[key].package.machine
            self.state_path.mkdir(parents=True, exist_ok=True)
            path = self.state_path / f"{session}.json"
            state = machine.initial
            if path.exists():
                with path.open("rb") as file:
                    encoded = file.read(1025)
                if len(encoded) > 1024:
                    raise ValueError("Checkpoint exceeds byte limit")
                checkpoint = json.loads(encoded)
                if type(checkpoint) is not dict or set(checkpoint) != {"payload", "checksum"}:
                    raise ValueError("Invalid checkpoint envelope")
                payload = checkpoint["payload"]
                if (type(payload) is not dict or set(payload) != {"key", "state", "revision"}
                        or type(payload["revision"]) is not int or payload["revision"] < 1):
                    raise ValueError("Invalid checkpoint payload")
                state = payload["state"]
                if (digest(canonical_json(payload)) != checkpoint["checksum"] or payload["key"] != key
                        or type(state) is not int or not 0 <= state < len(machine.rows)):
                    raise ValueError("Checkpoint is corrupt or belongs to another capability")
                if payload["revision"] != revision:
                    raise ValueError("Unexpected checkpoint revision")
            elif revision != 0:
                raise ValueError("Missing checkpoint revision")
            output, state = self._run(key, trace, state)
            payload = {"key": key, "state": state, "revision": revision + 1}
            with NamedTemporaryFile(dir=self.state_path, suffix=".pending", delete=False) as file:
                temporary = self.state_path / os.path.basename(file.name)
                try:
                    file.write(canonical_json({"payload": payload, "checksum": digest(canonical_json(payload))}))
                    file.flush()
                    os.fsync(file.fileno())
                except BaseException:
                    file.close()
                    temporary.unlink(missing_ok=True)
                    raise
            try:
                _replace_atomically(temporary, path)
            finally:
                temporary.unlink(missing_ok=True)
            return output, state, revision + 1
