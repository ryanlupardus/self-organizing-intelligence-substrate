"""Crash-recoverable custody for admitted primitive packages.

The event simulator provides a trusted sender identity. A tick handler is an
atomic durable transaction in this model. Staged downloads are volatile.
"""

from collections import Counter
from dataclasses import dataclass, field

from .machine import digest
from .registry import inspect_package
from .simulator import Node


RETRY = 5
OFFER_TIMEOUT = 22


@dataclass(frozen=True, order=True)
class Transfer:
    source: str
    destination: str
    generation: int
    serial: int
    key: str
    slot: int
    artifact: str


@dataclass
class Outgoing:
    created: int
    last_send: int
    state: str = "open"
    admission: int | None = None
    settled: bool = False


@dataclass
class Incoming:
    state: str
    admission: int | None = None


@dataclass
class Disk:
    node: Node
    slots: set = field(default_factory=set)
    outgoing: dict = field(default_factory=dict)
    incoming: dict = field(default_factory=dict)
    sequence: int = 0
    admissions: int = 0


class Custodian:
    def __init__(self, config, catalog, net, separate_backups=False):
        self.name = config.name
        self.config = config
        self.catalog = dict(catalog)
        self.net = net
        self.separate_backups = separate_backups
        self.generation = 0
        self.disk = Disk(Node(config, catalog))
        self.staging = {}
        self.rank = Counter()
        self.online = True

    @property
    def store(self):
        return self.disk.node

    def protected(self):
        return {key for key, _ in self.disk.slots} | {
            tx.key for tx, incoming in self.disk.incoming.items() if incoming.state == "prepared"
        }

    def install(self, key, blob):
        """Apply the existing package gate before making any eviction decisions."""
        self.net.charge("verified_bytes", len(blob))
        package = inspect_package(key, blob, self.catalog)
        if package.dependencies:
            raise ValueError("Only primitive stages are stored in this experiment")
        if key in self.store.installed:
            return
        retained = list(self.store.installed)
        protected = self.protected()
        evictable = sorted((item for item in retained if item not in protected),
                           key=lambda item: (self.rank[item], item))
        while (
            len(blob) + sum(len(self.store.installed[item].blob) for item in retained) > self.config.storage_bytes
            or len(package.machine.rows) + sum(len(self.store.installed[item].machine.rows) for item in retained)
            > self.config.memory_states
        ):
            if not evictable:
                raise ValueError("storage-exhausted")
            retained.remove(evictable.pop(0))
        removed = self.store.apply(retained + [key], {key: blob})
        for item in removed:
            self.net.record("eviction", node=self.name, key=item, cause="unprotected-cache")
        self.net.record("installation", node=self.name, key=key, artifact=digest(blob))

    def boot(self, packages, slots):
        self.store.apply(sorted(packages), {key: item.blob for key, item in packages.items()})
        self.disk.slots.update(slots)

    def crash(self, destroy=False):
        self.online = False
        self.staging.clear()
        if destroy:
            self.generation += 1
            self.disk = Disk(Node(self.config, self.catalog))

    def begin(self, peer, key, slot):
        if (not self.online or peer == self.name or (key, slot) not in self.disk.slots
                or any(tx.key == key and row.state == "open" for tx, row in self.disk.outgoing.items())):
            return None
        self.disk.sequence += 1
        tx = Transfer(self.name, peer, self.generation, self.disk.sequence, key, slot, self.catalog[key])
        self.disk.outgoing[tx] = Outgoing(self.net.now, self.net.now)
        self.net.record("handoff_started", tx=tx)
        self.net.send(self.name, peer, "offer", tx)
        return tx

    def emit_decision(self, tx, row):
        self.net.send(self.name, tx.destination, "decision", tx, (row.state, row.admission))

    def maintain(self):
        for tx, row in sorted(self.disk.outgoing.items()):
            if row.settled:
                continue
            if row.state == "open" and self.net.now - row.created >= OFFER_TIMEOUT:
                row.state = "abort"
                self.net.record("source_abort", tx=tx, reason="receipt-timeout")
                row.last_send = self.net.now
                self.emit_decision(tx, row)
            elif self.net.now - row.last_send >= RETRY:
                row.last_send = self.net.now
                if row.state == "open":
                    self.net.send(self.name, tx.destination, "offer", tx)
                else:
                    self.emit_decision(tx, row)

    def receipt(self, tx):
        incoming = self.disk.incoming.get(tx)
        if incoming is not None and incoming.state == "prepared":
            self.net.record("receipt_issued", tx=tx, admission=incoming.admission, state=incoming.state)
            self.net.send(self.name, tx.source, "receipt", tx, incoming.admission)
        elif incoming is not None and incoming.state == "committed":
            self.net.send(self.name, tx.source, "settled", tx, "commit")

    def admit(self, tx):
        blob = self.staging.pop(tx, None)
        if blob is None or tx in self.disk.incoming:
            return
        existing = {slot for key, slot in self.disk.slots if key == tx.key} | {
            other.slot for other, row in self.disk.incoming.items()
            if other.key == tx.key and row.state == "prepared"
        }
        try:
            if tx.slot in existing or (existing and self.separate_backups):
                raise ValueError("conflicting-slot")
            if digest(blob) != tx.artifact:
                raise ValueError("transfer-digest-mismatch")
            self.install(tx.key, blob)
        except ValueError as error:
            self.net.record("admission_rejected", tx=tx, reason=str(error))
            return
        self.disk.admissions += 1
        self.disk.incoming[tx] = Incoming("prepared", self.disk.admissions)
        self.net.record("destination_prepared", tx=tx, admission=self.disk.admissions)
        self.net.local(1, self.name, "receipt", tx)

    def handle(self, sender, kind, tx, payload):
        from_source = kind in ("offer", "data", "decision")
        expected = (tx.source, tx.destination) if from_source else (tx.destination, tx.source)
        if (sender, self.name) != expected or self.catalog.get(tx.key) != tx.artifact:
            self.net.record("message_rejected", node=self.name, tx=tx, message=kind, reason="identity-or-digest")
            return
        if kind in ("offer", "data", "decision"):
            self.receive(tx, kind, payload)
        else:
            self.respond(tx, kind, payload)

    def receive(self, tx, kind, payload):
        incoming = self.disk.incoming.get(tx)
        if kind == "offer":
            if incoming is None:
                self.net.send(self.name, tx.source, "accept", tx)
            elif incoming.state in ("prepared", "committed"):
                self.receipt(tx)
        elif kind == "data":
            if incoming is None and tx not in self.staging:
                self.staging[tx] = payload
                self.net.local(1, self.name, "admit", tx)
            elif incoming is not None and incoming.state in ("prepared", "committed"):
                self.receipt(tx)
        else:
            decision, admission = payload
            if decision == "abort" and (incoming is None or incoming.state != "committed"):
                self.staging.pop(tx, None)
                self.disk.incoming[tx] = Incoming("aborted")
                self.net.record("destination_abort", tx=tx)
                self.net.send(self.name, tx.source, "settled", tx, "abort")
            elif (decision == "commit" and incoming is not None and incoming.state in ("prepared", "committed")
                  and incoming.admission == admission):
                if incoming.state == "prepared":
                    self.disk.slots.add((tx.key, tx.slot))
                    incoming.state = "committed"
                    self.net.record("destination_committed", tx=tx, admission=admission)
                self.net.send(self.name, tx.source, "settled", tx, "commit")

    def respond(self, tx, kind, payload):
        row = self.disk.outgoing.get(tx)
        if row is None:
            return
        if kind == "accept" and row.state == "open":
            self.net.send(self.name, tx.destination, "data", tx, self.store.installed[tx.key].blob)
        elif kind == "receipt":
            if row.state == "open" and type(payload) is int and payload > 0:
                slot = (tx.key, tx.slot)
                if slot not in self.disk.slots or tx.key not in self.store.installed:
                    raise RuntimeError("Local custody was lost before handoff")
                row.state, row.admission = "commit", payload
                self.disk.slots.remove(slot)
                self.net.record("source_released_slot", tx=tx, admission=payload)
            if not row.settled and row.state != "open":
                self.emit_decision(tx, row)
        elif kind == "settled" and payload == row.state and row.state != "open":
            if not row.settled:
                self.net.record("handoff_settled", tx=tx, decision=row.state)
            row.settled = True
