"""Bounded wire admission and mobility policy primitives for SOIS-009."""

from dataclasses import dataclass
from itertools import product
import zlib

from .computation import load_program, runner, verify_program
from .machine import digest
from .representation import load, verify

NS = 1_000_000_000
BATCH = 32
MAX_ARTIFACT = 262_144
RUNTIME_BYTES = 32 * 2**20
TIMEOUT = 35_000_000
REQUEST_FRAME = 12
REPLY_FRAME = 12
BATCH_FRAME = 40
CONTROL_BYTES = 160
NEW = "synthesize"
EXISTING = "transfer"
REMOTE = "remote"


def decode_wire(wire, key):
    if len(wire) > MAX_ARTIFACT + 37 or len(wire) < 37:
        raise ValueError("Invalid transfer envelope size")
    if wire[:32].hex() != key or int.from_bytes(wire[32:36], "big") != len(wire) - 36:
        raise ValueError("Transfer address or length differs")
    if wire[36] == 0:
        blob = wire[37:]
    elif wire[36] == 1:
        decoder = zlib.decompressobj()
        try:
            blob = decoder.decompress(wire[37:], MAX_ARTIFACT + 1)
        except zlib.error as error:
            raise ValueError("Invalid compressed transfer") from error
        if not decoder.eof or decoder.unused_data:
            raise ValueError("Incomplete or trailing compressed transfer")
    else:
        raise ValueError("Unknown transfer encoding")
    if len(blob) > MAX_ARTIFACT or digest(blob) != key:
        raise ValueError("Transfer content differs")
    return blob


def no_dependency(key):
    raise ValueError(f"Missing local prerequisite {key}")


def activate(contract, blob, kind):
    if kind == "layout":
        return load(blob, None).run
    if kind == "ir":
        return runner(contract, load_program(blob, no_dependency)[1])
    raise ValueError("Unknown executor kind")


class Admission:
    """A local exact proof cache. An origin assertion cannot enroll a record."""

    def __init__(self, capacity=3):
        self.capacity = capacity
        self.proofs = {}

    def prove(self, contract, wire, key, kind, reuse=True):
        blob = decode_wire(wire, key)
        identity = contract.key, key, kind
        if reuse and identity in self.proofs:
            return blob, self.proofs[identity], True
        if kind == "layout":
            proof = verify(contract, load(blob, None))
        elif kind == "ir":
            proof = verify_program(contract, blob, no_dependency)
        else:
            raise ValueError("Unknown executor kind")
        if self.capacity:
            if identity not in self.proofs and len(self.proofs) >= self.capacity:
                del self.proofs[next(iter(self.proofs))]
            self.proofs[identity] = proof
        return blob, proof, False

    def invalidate(self):
        self.proofs.clear()


@dataclass(frozen=True)
class Link:
    bandwidth: int
    rtt_ns: int
    queue_ns: int
    contention_ns: int
    up: bool = True
    repair_ns: int = 0

    def serialize(self, size):
        return size * NS // self.bandwidth


@dataclass(frozen=True)
class Resources:
    storage: int
    memory: int
    cpu: int


@dataclass(frozen=True)
class Work:
    requests: int
    input_bytes: int
    output_bytes: int
    starts: int

    @property
    def batches(self):
        return (self.requests + BATCH - 1) // BATCH

    @property
    def rpc_bytes(self):
        return (self.input_bytes + self.output_bytes + REQUEST_FRAME + REPLY_FRAME) * self.requests + BATCH_FRAME * self.batches


@dataclass(frozen=True)
class Artifact:
    key: str
    kind: str
    wire: int
    expanded: int
    admission: int
    activation: int
    request: int
    cpu: int
    discovery: int = 0
    admission_cpu: int = 0
    activation_cpu: int = 0

    @property
    def working(self):
        # Conservative local representation envelope for the simulated runtime.
        return self.expanded * (6 if self.kind == "layout" else 4)


@dataclass(frozen=True)
class Plan:
    strategy: str
    artifact: Artifact
    cached: bool = False
    reserve: bool = False
    profile: str = ""


def reserve_link():
    return Link(300_000, 4_000_000, 100_000, 0)


def remote_cost(work, link, artifact):
    return {"bytes": work.rpc_bytes, "network": work.batches * link.rtt_ns + link.serialize(work.rpc_bytes),
            "queue": work.batches * link.queue_ns, "execution": artifact.request * work.requests,
            "execution_cpu": artifact.cpu * work.requests}


def local_cost(work, link, resources, plan):
    artifact = plan.artifact
    wire = 0 if plan.cached else artifact.wire + BATCH_FRAME
    return {"bytes": wire, "network": link.rtt_ns + link.serialize(wire) if wire else 0,
            "admission": 0 if plan.cached else artifact.admission * resources.cpu // 100,
            "activation": artifact.activation * work.starts * resources.cpu // 100,
            "admission_cpu": 0 if plan.cached else artifact.admission_cpu * resources.cpu // 100,
            "activation_cpu": artifact.activation_cpu * work.starts * resources.cpu // 100,
            "execution": artifact.request * work.requests * resources.cpu // 100,
            "execution_cpu": artifact.cpu * work.requests * resources.cpu // 100,
            "discovery": artifact.discovery if plan.strategy == NEW else 0}


WALL = ("network", "queue", "admission", "activation", "execution", "discovery", "decision", "interruption", "management")


def total(ledger):
    return sum(ledger.get(key, 0) for key in WALL)


def offer_cost(plan, work, link, resources):
    if plan.strategy == REMOTE:
        return total(remote_cost(work, reserve_link() if plan.reserve else link, plan.artifact))
    return total(local_cost(work, link, resources, plan))


def congestion(plans, works, links):
    if all(plan.strategy == REMOTE and not plan.reserve for plan in plans):
        return [work.batches * link.contention_ns for work, link in zip(works, links, strict=True)]
    return [0, 0]


def coordinate(sets, works, links, resources):
    def score(plans):
        base = sum(offer_cost(*args) for args in zip(plans, works, links, resources, strict=True))
        return base + sum(congestion(plans, works, links))
    return min(product(*sets), key=score)


class Destination:
    """LRU scratch replicas with an immutable, independently supplied reserve."""

    def __init__(self, reserve=()):
        self.protected = {item.key: item for item in reserve}
        self.slots = {}

    def can_fit(self, artifact, resources):
        held = {**self.protected, artifact.key: artifact}
        return self._fits(held, resources)

    @staticmethod
    def _fits(held, resources):
        return (sum(item.wire for item in held.values()) <= resources.storage
                and RUNTIME_BYTES + sum(item.working for item in held.values()) <= resources.memory)

    def shrink(self, resources):
        while self.slots and not self._fits({**self.protected, **self.slots}, resources):
            del self.slots[next(iter(self.slots))]

    def install(self, artifact, resources):
        if not self.can_fit(artifact, resources):
            return False
        if artifact.key not in self.protected:
            self.slots.pop(artifact.key, None)
            self.slots[artifact.key] = artifact
            self.shrink(resources)
        return True

    def invalidate(self):
        self.slots.clear()

    def resident(self, artifact):
        return artifact.key in self.slots or artifact.key in self.protected

    @property
    def occupancy(self):
        return sum(item.wire for item in (*self.protected.values(), *self.slots.values()))


class DemandHistory:
    """Forecast innovations learned from completed prior episodes, by observed link mode."""

    def __init__(self):
        self.last = {}
        self.residual = {}

    def forecast(self, hint, context, mode):
        if mode == "static":
            return Work(96, hint.input_bytes, hint.output_bytes, 2), 0.12
        if mode == "reactive":
            return self.last.get(context, hint), 0.16
        if mode == "learned" and context in self.residual:
            ratio, deviation, count = self.residual[context]
            if count >= 4:
                if deviation > 0.75:
                    return hint, 0.40
                return Work(min(4096, max(1, round(hint.requests * ratio))),
                            hint.input_bytes, hint.output_bytes, hint.starts), min(0.40, 0.06 + deviation / 4)
        return hint, 0.10

    def observe(self, hint, context, actual, mode):
        if mode == "reactive":
            self.last[context] = actual
        if mode == "learned":
            old, deviation, count = self.residual.get(context, (1, 0.35, 0))
            residual = min(4, max(0.25, actual.requests / hint.requests))
            self.residual[context] = ((3 * old + residual) / 4,
                                      (3 * deviation + abs(residual - old)) / 4, count + 1)


def ranked(plans, work, link, resources, uncertainty):
    """Gate unverified proposals on an explicit margin; keep a conventional fallback."""
    known = [plan for plan in plans if plan.strategy != NEW]
    incumbent = min(known or plans, key=lambda plan: offer_cost(plan, work, link, resources))
    ceiling = offer_cost(incumbent, work, link, resources)
    allowed = [plan for plan in plans if plan.strategy != NEW or
               (link.up and offer_cost(plan, work, link, resources) < ceiling * (1 - uncertainty))]
    return allowed or [incumbent]
