"""Persistent content-addressed admission and transferable verified packages."""

from dataclasses import dataclass
import json
import re
from time import sleep

from .evaluator import reproduce_verification
from .machine import Machine, canonical_json, compose, digest


def _valid_hash(value):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def resources(executable, machine):
    return {"executable_bytes": len(executable), "states": len(machine.rows),
            "symbols_per_step": 1}


def _replace_atomically(source, target):
    """Retry temporary Windows access or sharing errors without changing write semantics."""
    for delay in (0.02, 0.04, 0.08, 0.16, 0.32, None):
        try:
            source.replace(target)
            return
        except PermissionError as error:
            if delay is None or getattr(error, "winerror", None) not in (5, 32, 33):
                raise
            sleep(delay)


@dataclass(frozen=True)
class Package:
    key: str
    blob: bytes
    machine: Machine
    dependencies: tuple


def inspect_package(key, blob, authority):
    if not _valid_hash(key) or authority.get(key) != digest(blob):
        raise ValueError("Package does not match the admission catalog")
    record = json.loads(blob)
    if canonical_json(record) != blob or record["schema"] != "capability-v1":
        raise ValueError("Invalid capability format")
    executable = record["executable"].encode()
    machine = Machine.deserialize(executable)
    if record["sha256"] != key or digest(executable) != key:
        raise ValueError("Executable content hash mismatch")
    if record["contract"] != machine.contract or record["resources"] != resources(executable, machine):
        raise ValueError("Capability metadata does not match executable")
    dependencies = tuple(record["dependencies"])
    if (any(not _valid_hash(item) or item not in authority for item in dependencies)
            or len(set(dependencies)) != len(dependencies) or key in dependencies):
        raise ValueError("Invalid dependencies")
    if record["version"] != 1 or record["evidence"]["formal"]["equivalent"] is not True:
        raise ValueError("Capability is missing exact admission evidence")
    return Package(key, blob, machine, dependencies)


class Registry:
    """Single-writer registry. Each admission is atomically installed on disk."""

    def __init__(self, path):
        self.path = path
        path.mkdir(parents=True, exist_ok=True)

    def catalog(self):
        index = self.path / "admissions.index"
        return json.loads(index.read_bytes()) if index.exists() else {}

    def get(self, key):
        if not _valid_hash(key):
            raise ValueError("Invalid capability hash")
        return inspect_package(key, (self.path / f"{key}.json").read_bytes(), self.catalog())

    def admit(self, task, candidate, recipe, provenance, evidence_dir):
        machine = candidate.minimize()
        executable = machine.serialize()
        key = digest(executable)
        dependencies = []
        operator = None
        if recipe is not None:
            if type(recipe) is not dict or set(recipe) != {"operator", "dependencies"}:
                raise ValueError("Invalid recipe declaration")
            operator, dependencies = recipe["operator"], recipe["dependencies"]
            if type(dependencies) is not list or len(dependencies) != 2 or len(set(dependencies)) != 2:
                raise ValueError("A recipe requires two distinct verified dependencies")
            left, right = (self.get(dependency).machine for dependency in dependencies)
            if compose(operator, left, right).minimize().serialize() != executable:
                raise ValueError("Recipe disagrees with admitted executable")

        evidence, observations = reproduce_verification(task, machine)
        if evidence["empirical"]["correct"] != evidence["empirical"]["total"]:
            raise ValueError("Executable failed hidden traces")
        record = {
            "schema": "capability-v1", "version": 1, "sha256": key,
            "contract": machine.contract, "executable": executable.decode(),
            "resources": resources(executable, machine), "dependencies": dependencies,
            "operator": operator, "provenance": provenance, "evidence": evidence,
        }
        evidence_dir.mkdir(parents=True, exist_ok=True)
        trace_path = evidence_dir / "hidden_traces.json"
        trace_bytes = canonical_json(observations) + b"\n"
        if not trace_path.exists():
            trace_path.write_bytes(trace_bytes)
        elif trace_path.read_bytes() != trace_bytes:
            raise ValueError("Conflicting hidden trace record")
        path = self.path / f"{key}.json"
        blob = canonical_json(record)
        if path.exists():
            if path.read_bytes() != blob:
                raise ValueError("Conflicting admission for the same canonical executable")
        else:
            temporary = path.with_suffix(".pending")
            temporary.write_bytes(blob)
            _replace_atomically(temporary, path)
        authority = self.catalog()
        if authority.get(key, digest(blob)) != digest(blob):
            raise ValueError("Admission catalog conflicts with executable package")
        authority[key] = digest(blob)
        temporary = self.path / "admissions.pending"
        temporary.write_bytes(canonical_json(authority))
        _replace_atomically(temporary, self.path / "admissions.index")
        return key

    def audit(self, expected_tasks):
        authority = self.catalog()
        if set(authority) != {path.stem for path in self.path.glob("*.json")}:
            raise ValueError("Admission index and package files disagree")
        packages = {key: self.get(key) for key in authority}
        audited = set()
        for key, package in packages.items():
            record = json.loads(package.blob)
            name = record["provenance"]["task"]
            if name in audited:
                raise ValueError("Duplicate task admission")
            task = expected_tasks[name]
            evidence, _ = reproduce_verification(task, package.machine)
            if evidence != record["evidence"] or evidence["empirical"]["correct"] != evidence["empirical"]["total"]:
                raise ValueError(f"Verification record mismatch for {name}")
            if package.machine.minimize().serialize() != package.machine.serialize():
                raise ValueError(f"Nonminimal executable for {name}")
            if task.recipe is None and package.dependencies:
                raise ValueError(f"Unexpected dependencies for {name}")
            if package.dependencies:
                left, right = (packages[item].machine for item in package.dependencies)
                if compose(record["operator"], left, right).minimize().serialize() != package.machine.serialize():
                    raise ValueError(f"Dependency mismatch for {name}")
            elif record["operator"] is not None:
                raise ValueError(f"Operator without dependencies for {name}")
            audited.add(name)
        if audited != set(expected_tasks):
            raise ValueError("Registry task coverage mismatch")
        return packages
