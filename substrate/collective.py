"""Discrete events for local specialization, verified execution, and custody."""

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
import hashlib
import heapq
from math import log2

from .custody import Custodian, Transfer
from .machine import canonical_json, digest
from .simulator import NodeConfig, STORAGE_RATE, UNSERVED_PENALTY, VERIFY_RATE


POLICIES = ("no-peering", "local-demand", "pinned-local", "peer-feedback", "resilient", "redundant", "static")
SAFE = {"pinned-local", "resilient", "redundant"}
MOBILE = {"resilient", "redundant"}
FEEDBACK = {"peer-feedback", *MOBILE}
CUSTODY_MESSAGES = {"offer", "accept", "data", "receipt", "decision", "settled"}
FOUNDER = "founder"
AD_TTL = 15
JOB_TTL = 13


@dataclass(frozen=True)
class Fault:
    tick: int
    action: str
    nodes: tuple


@dataclass(frozen=True)
class PacketRule:
    kind: str
    occurrence: int
    action: str
    value: int = 0


@dataclass(frozen=True)
class Job:
    id: int
    tick: int
    client: str
    task: str
    trace: tuple


@dataclass
class Attempt:
    job: Job
    during_outage: bool
    outputs: list = field(default_factory=list)
    route: list = field(default_factory=list)
    rejected: set = field(default_factory=set)
    provider: str | None = None
    number: int = 0
    sent_at: int = 0


def config(name):
    return NodeConfig(name, 3200, 9, 450, 0.046 if name == FOUNDER else 0.041, 2.0, 4.0, 320, 0.0012)


def describe(value):
    if isinstance(value, bytes):
        return {"bytes": len(value), "sha256": digest(value)}
    if isinstance(value, Transfer):
        return asdict(value)
    if isinstance(value, tuple):
        return [describe(item) for item in value]
    return value


class Experiment:
    def __init__(self, seed, policy, catalog, initial, recipes, essential, rare, faults=(), rules=(),
                 loss_percent=0, max_delay=1, configurations=None, enforce=True):
        self.seed, self.policy, self.recipes = seed, policy, recipes
        self.catalog = catalog
        self.essential = tuple(sorted(essential))
        self.rare = rare
        self.rules = {(rule.kind, rule.occurrence): rule for rule in rules}
        self.faults = defaultdict(list)
        for fault in faults:
            self.faults[fault.tick].append(fault)
        self.loss_percent, self.max_delay = loss_percent, max_delay
        self.enforce = enforce
        self.now = self.sequence = 0
        self.events = []
        self.pending = []
        self.blocked = set()
        self.metrics = Counter()
        self.occurrences = Counter()
        self.ad_view = {name: {} for name in initial}
        self.local_demand = {name: Counter() for name in initial}
        self.current_demand = {name: Counter() for name in initial}
        self.cooperation = {name: Counter() for name in initial}
        self.last_pull = {}
        self.jobs = {}
        self.responses = {}
        self.roles = Counter()
        self.role_windows = defaultdict(Counter)
        self.snapshots = []
        self.counterexamples = []
        self.seen_violations = set()
        self.nodes = {}
        self.expected_slots = set()
        self.previous_loss = set()
        self.unavailable_since = {}
        self.last_layout = None
        configs = configurations or {name: config(name) for name in initial}
        for name, (packages, primary_keys) in initial.items():
            node = Custodian(configs[name], catalog, self, separate_backups=policy == "redundant")
            slots = self.initial_slots(primary_keys)
            self.expected_slots.update(slots)
            node.boot(packages, slots)
            self.nodes[name] = node
        self.record("initial", inventory={name: sorted(node.store.installed) for name, node in self.nodes.items()},
                    slots={name: sorted(node.disk.slots) for name, node in self.nodes.items()})

    def initial_slots(self, primary_keys):
        slots = {(key, 0) for key in primary_keys} if self.policy in SAFE else set()
        if self.policy == "redundant" and self.rare in primary_keys:
            slots.add((self.rare, 1))
        return slots

    def charge(self, category, amount):
        self.metrics[category] += amount

    def record(self, event, **fields):
        self.events.append({"tick": self.now, "event": event, **{key: describe(value) for key, value in fields.items()}})
        self.metrics[event] += 1

    def schedule(self, delay, kind, *args):
        self.sequence += 1
        heapq.heappush(self.pending, (self.now + delay, self.sequence, kind, args))

    def local(self, delay, name, kind, tx):
        self.schedule(delay, "local", name, kind, tx)

    def allowed(self, left, right):
        return (left == right or ((self.policy != "no-peering" or FOUNDER in (left, right))
                                  and tuple(sorted((left, right))) not in self.blocked))

    def participants(self, name):
        return [peer for peer in self.nodes if peer != name
                and (self.policy != "no-peering" or FOUNDER in (name, peer))]

    def send(self, sender, receiver, kind, subject, payload=None):
        self.occurrences[kind] += 1
        rule = self.rules.get((kind, self.occurrences[kind]))
        material = canonical_json([sender, receiver, kind, describe(subject), self.now])
        value = int.from_bytes(hashlib.blake2b(material, key=str(self.seed).encode(), digest_size=8).digest())
        delay = 1 + (value >> 8) % self.max_delay
        size = len(canonical_json([kind, describe(subject), describe(payload)]))
        if isinstance(payload, bytes):
            size += len(payload)
        self.charge("wire_bytes", size)
        self.charge("wire_messages", 1)
        if kind in CUSTODY_MESSAGES or kind in ("pull", "cache"):
            self.charge("transfer_bytes", size)
        self.record("send", sender=sender, receiver=receiver, kind=kind, subject=subject, payload=payload, size=size)
        packet = self.events[-1]
        packet["id"] = len(self.events)
        identity = packet["id"]
        reason = None
        if not self.nodes[sender].online or not self.allowed(sender, receiver):
            reason = "sender-down-or-link"
        elif rule is not None and rule.action == "drop":
            reason = "injected-loss"
        elif (rule is None or rule.action != "deliver") and value % 100 < self.loss_percent:
            reason = "seeded-loss"
        if reason:
            self.record("drop", id=identity, sender=sender, receiver=receiver, kind=kind, reason=reason)
            return
        if rule is not None:
            if rule.action == "delay":
                delay += rule.value
            elif rule.action == "corrupt":
                payload += b" "
                self.record("corrupt", id=identity, kind=kind, payload=payload)
        self.schedule(delay, "deliver", identity, sender, receiver, kind, subject, payload)
        if (rule and rule.action == "duplicate") or (
            self.max_delay > 1 and value % 31 == 0 and kind in CUSTODY_MESSAGES
        ):
            self.record("duplicate", id=identity, kind=kind)
            self.schedule(delay + 1, "deliver", identity, sender, receiver, kind, subject, payload)

    def inject(self, fault):
        self.record("fault", action=fault.action, nodes=fault.nodes)
        if fault.action == "evict-cache":
            name, key = fault.nodes
            node = self.nodes[name]
            if key in node.protected():
                raise ValueError("An injected cache eviction cannot remove custody")
            node.store.apply([item for item in node.store.installed if item != key], {})
            self.record("eviction", node=name, key=key, cause="injected-cache-pressure")
            return
        if fault.action in ("partition", "heal"):
            left, right = fault.nodes
            links = {tuple(sorted((a, b))) for a in left for b in right}
            if fault.action == "partition":
                self.blocked.update(links)
            else:
                self.blocked.difference_update(links)
            return
        for name in fault.nodes:
            node = self.nodes[name]
            if fault.action == "recover":
                node.online = True
            elif fault.action in ("crash", "destroy"):
                node.crash(destroy=fault.action == "destroy")
                self.ad_view[name].clear()
                for item in list(self.jobs.values()):
                    if item.job.client == name:
                        self.finish(item, "client-crash")
            else:
                raise ValueError(f"Unknown fault {fault.action}")

    def valid_ads(self, name):
        return {peer: ad for peer, ad in self.ad_view[name].items() if self.now - ad[0] <= AD_TTL}

    def advertise(self, name):
        node = self.nodes[name]
        keys = tuple(sorted(node.store.installed))
        demand = tuple(sorted((key, round(score, 3)) for key, score in self.local_demand[name].items()
                              if key not in keys and score > 0))
        slots = tuple(sorted(node.protected()))
        for peer in self.participants(name):
            self.send(name, peer, "ad", name, (self.now, keys, demand, slots, node.store.used_bytes))

    def plan(self, name):
        node = self.nodes[name]
        self.local_demand[name] = Counter({
            key: 0.4 * self.local_demand[name][key] + self.current_demand[name][key]
            for key in self.essential
        })
        self.current_demand[name].clear()
        if self.policy == "static":
            return
        ads = self.valid_ads(name)
        rank = self.local_demand[name].copy()
        if self.policy in FEEDBACK:
            for key in self.essential:
                copies = sum(key in ad[1] for ad in ads.values())
                interest = sum(dict(ad[2]).get(key, 0) for ad in ads.values())
                rank[key] = (0.66 if copies else 1.0) * rank[key] + 0.30 * interest / (1 + copies)
        node.rank = rank
        protected = node.protected()

        def preference(peer):
            ad = ads[peer]
            return (self.cooperation[name][peer], ad[0], -ad[4], peer)

        if self.policy in MOBILE:
            self.move_slots(node, rank, ads, preference)
        for key in sorted(self.essential, key=lambda key: (-rank[key], key)):
            if key in node.store.installed or self.now - self.last_pull.get((name, key), -100) < 8:
                continue
            providers = [peer for peer, ad in ads.items() if key in ad[1]]
            if not providers or rank[key] < 2:
                continue
            if len(node.store.installed) >= 2:
                replaceable = [rank[item] for item in node.store.installed if item not in protected]
                if not replaceable or rank[key] <= min(replaceable) + 0.5:
                    continue
            self.last_pull[(name, key)] = self.now
            self.send(name, max(providers, key=preference), "pull", key)
            break

    def move_slots(self, node, rank, ads, preference):
        for key, slot in sorted(node.disk.slots, key=lambda item: (-item[1], item[0])):
            if any(tx.key == key and row.state == "open" for tx, row in node.disk.outgoing.items()):
                continue
            spreading = (key, 1 - slot) in node.disk.slots
            pressure = max((rank[k] for k in self.essential if k not in node.store.installed), default=0)
            if not spreading and (pressure <= rank[key] + 2 or len(node.store.installed) < 2):
                continue
            peers = [peer for peer, ad in ads.items() if key not in ad[3]
                     and (len(ad[3]) < 2) and (key in ad[1] or ad[4] < 2200 or dict(ad[2]).get(key, 0) > 0)]
            if peers and node.begin(max(peers, key=preference), key, slot):
                break

    def start(self, job):
        operator, keys = self.recipes[job.task]
        outage = not self.nodes[FOUNDER].online
        self.record("job", id=job.id, client=job.client, task=job.task, trace=job.trace, outage=outage)
        item = Attempt(job, outage)
        self.jobs[job.id] = item
        if not self.nodes[job.client].online:
            self.finish(item, "offline-at-submit")
            return
        self.current_demand[job.client].update(keys)
        self.schedule(JOB_TTL, "deadline", job.id)
        self.dispatch(item)

    def finish(self, item, reason=None):
        job = item.job
        output = None
        if reason is None:
            operator, _ = self.recipes[job.task]
            output = (tuple(str(int(a != b)) for a, b in zip(*item.outputs))
                      if operator == "xor" else item.outputs[-1])
            self.charge("served", 1)
            self.charge("outage_served", item.during_outage)
            self.charge("rare_served", job.task == self.rare)
            self.charge("rare_outage_served", item.during_outage and job.task == self.rare)
            self.charge("split_served", len(set(item.route)) > 1)
            self.charge("served_ticks", self.now - job.tick)
            _, keys = self.recipes[job.task]
            for key, provider in zip(keys, item.route):
                self.roles[provider, key] += 1
                self.role_windows[job.tick // 15][provider, key] += 1
        self.charge("jobs", 1)
        self.charge("outage_jobs", item.during_outage)
        self.charge("rare_jobs", job.task == self.rare)
        self.charge("rare_outage_jobs", item.during_outage and job.task == self.rare)
        response = {"tick": self.now, "ok": reason is None, "reason": reason, "output": output, "route": item.route}
        self.responses[job.id] = response
        self.record("result", id=job.id, **response)
        del self.jobs[job.id]

    def run_stage(self, name, key, trace):
        node = self.nodes[name]
        if key not in node.store.installed:
            return None
        units = self.stage_units(name, key, trace)
        try:
            output, _ = node.store.execute(key, trace, units)
        except RuntimeError:
            self.charge("cpu_exhaustions", 1)
            return None
        self.charge("execution_cost", node.config.symbol_cost * units)
        return output

    def stage_units(self, name, key, trace):
        return len(trace)

    def select_provider(self, item, key, trace, providers):
        name = item.job.client
        return max(providers, key=lambda peer: (self.cooperation[name][peer], self.ad_view[name][peer][0], peer))

    def stage_feedback(self, item, peer, success):
        self.cooperation[item.job.client][peer] += 1 if success else -1

    def dispatch(self, item):
        job = item.job
        operator, keys = self.recipes[job.task]
        index = len(item.outputs)
        if index == len(keys):
            self.finish(item)
            return
        key = keys[index]
        trace = item.outputs[-1] if operator == "cascade" and index else job.trace
        local = self.run_stage(job.client, key, trace)
        if local is not None:
            item.route.append(job.client)
            item.outputs.append(local)
            item.rejected.clear()
            self.dispatch(item)
            return
        providers = [peer for peer, ad in self.valid_ads(job.client).items()
                     if key in ad[1] and peer not in item.rejected]
        item.number += 1
        if providers:
            item.provider = self.select_provider(item, key, trace, providers)
            item.sent_at = self.now
            self.send(job.client, item.provider, "rpc", (job.id, index, item.number), (key, trace))
            self.schedule(2 * self.max_delay + 1, "retry", job.id, item.number)
        else:
            item.provider = None
            item.rejected.clear()
            self.schedule(3, "retry", job.id, item.number)

    def deliver(self, packet, sender, receiver, kind, subject, payload):
        node = self.nodes[receiver]
        if not node.online or not self.allowed(sender, receiver):
            self.record("drop", id=packet, sender=sender, receiver=receiver, kind=kind, reason="receiver-down-or-link")
            return
        self.record("deliver", id=packet, sender=sender, receiver=receiver, kind=kind)
        if kind in CUSTODY_MESSAGES:
            node.handle(sender, kind, subject, payload)
        elif kind == "ad":
            prior = self.ad_view[receiver].get(sender)
            if prior is None or prior[0] < payload[0]:
                self.ad_view[receiver][sender] = payload
        elif kind == "pull":
            if subject in node.store.installed:
                self.send(receiver, sender, "cache", subject, node.store.installed[subject].blob)
            else:
                self.record("pull_failed", node=receiver, key=subject, peer=sender, reason="advertised-copy-absent")
        elif kind == "cache":
            # A delayed response can arrive after local priorities shifted.
            if subject in node.store.installed:
                return
            replaceable = [node.rank[key] for key in node.store.installed if key not in node.protected()]
            if (len(node.store.installed) >= 2 and replaceable
                    and node.rank[subject] <= min(replaceable) + 0.5):
                self.record("cache_rejected", node=receiver, key=subject, reason="demand-shift")
                return
            try:
                node.install(subject, payload)
                self.record("cache_admitted", node=receiver, key=subject)
            except ValueError as error:
                self.record("cache_rejected", node=receiver, key=subject, reason=str(error))
        elif kind == "rpc":
            key, trace = payload
            result = self.run_stage(receiver, key, trace)
            if result is None:
                self.record("rpc_miss", node=receiver, key=key, peer=sender,
                            reason="absent" if key not in node.store.installed else "cpu-exhausted")
            self.send(receiver, sender, "reply", subject, result)
        elif kind == "reply":
            job_id, index, attempt = subject
            item = self.jobs.get(job_id)
            if item is not None and item.job.client == receiver and (
                len(item.outputs), item.number, item.provider
            ) == (index, attempt, sender):
                if payload is None:
                    self.stage_feedback(item, sender, False)
                    item.rejected.add(sender)
                else:
                    self.stage_feedback(item, sender, True)
                    item.outputs.append(payload)
                    item.route.append(sender)
                    item.rejected.clear()
                self.dispatch(item)
        else:
            raise ValueError(f"Unknown message {kind}")

    def handle_event(self, kind, args):
        if kind == "deliver":
            self.deliver(*args)
        elif kind == "local":
            name, action, tx = args
            node = self.nodes[name]
            if node.online:
                getattr(node, action)(tx)
            else:
                self.record("stage_interrupted", node=name, stage=action, tx=tx)
        else:
            item = self.jobs.get(args[0])
            if item is None:
                return
            if kind == "deadline":
                self.finish(item, "deadline")
            elif item.number == args[1]:
                if item.provider is not None:
                    self.stage_feedback(item, item.provider, False)
                    item.rejected.add(item.provider)
                self.dispatch(item)

    def violation(self, item):
        if item not in self.seen_violations:
            self.seen_violations.add(item)
            entry = {"event": len(self.events), "tick": self.now, "invariant": item[0], "detail": item[1:]}
            self.counterexamples.append(entry)
            self.record("invariant_violation", **{key: value for key, value in entry.items()
                                                if key not in ("event", "tick")})

    def observe(self):
        """Read-only network-wide observer. No actor receives this view."""
        owners = Counter()
        disk_copies = Counter()
        online_copies = Counter()
        for name, node in self.nodes.items():
            disk_copies.update(node.store.installed.keys())
            if node.online:
                online_copies.update(node.store.installed.keys())
            for key in node.protected() - node.store.installed.keys():
                self.violation(("missing-protected-executable", name, key))
            owners.update(node.disk.slots)
            for tx, row in node.disk.outgoing.items():
                if row.state == "open" and (tx.key, tx.slot) not in node.disk.slots:
                    self.violation(("open-source-without-slot", name, tx.key, tx.slot))
                if row.state == "commit":
                    remote = self.nodes[tx.destination].disk.incoming.get(tx)
                    if remote is None or remote.admission != row.admission or remote.state == "aborted":
                        self.violation(("commit-without-durable-receipt", name, tx.key, tx.serial))
                    elif remote.state == "prepared":
                        owners[tx.key, tx.slot] += 1
        for key, slot in sorted(self.expected_slots):
            if owners[key, slot] != 1:
                self.violation(("custody-cardinality", key, slot, owners[key, slot]))
        unavailable = set(self.essential) - online_copies.keys()
        for key in sorted(self.unavailable_since.keys() - unavailable):
            delay = self.now - self.unavailable_since.pop(key)
            self.record("availability_recovered", key=key, delay=delay)
            self.metrics["recovery_ticks"] += delay
        for key in sorted(unavailable - self.unavailable_since.keys()):
            self.unavailable_since[key] = self.now
            self.record("availability_interrupted", key=key)
        loss = set(self.essential) - disk_copies.keys()
        for key in sorted(loss - self.previous_loss):
            self.record("durable_loss", key=key, rare=key == self.rare)
        self.previous_loss = loss
        if self.enforce and self.counterexamples:
            raise RuntimeError(f"Custody invariant violation at tick {self.now}")
        return disk_copies, online_copies

    def snapshot(self):
        copies, online = self.observe()
        holdings = {name: sorted(node.store.installed) for name, node in self.nodes.items()}
        if holdings != self.last_layout:
            self.record("layout", holdings=holdings)
            self.last_layout = holdings
        reachable = {}
        for client, node in self.nodes.items():
            if node.online:
                reachable[client] = len(set().union(*(
                    set(other.store.installed) for peer, other in self.nodes.items()
                    if other.online and self.allowed(client, peer)
                )))
        self.snapshots.append({"tick": self.now, "disk": dict(copies), "online": dict(online),
                               "reachable": reachable,
                               "founder_online": self.nodes[FOUNDER].online})
        self.charge("storage_byte_ticks", sum(node.store.used_bytes for node in self.nodes.values()))
        self.charge("custody_record_ticks", sum(len(node.disk.slots) + len(node.disk.incoming) + len(node.disk.outgoing)
                                              for node in self.nodes.values()))
        self.charge("online_capability_ticks", len(online))
        self.charge("possible_capability_ticks", len(self.essential))
        self.charge("reachable_capability_ticks", sum(reachable.values()))
        self.charge("possible_reachable_ticks", len(reachable) * len(self.essential))
        self.charge("rare_replica_ticks", max(0, copies[self.rare] - 1))
        self.charge("redundant_replica_ticks", sum(count - 1 for count in copies.values()))

    def run(self, jobs, ticks, adaptive=True, actions=None):
        by_tick = defaultdict(list)
        for job in jobs:
            by_tick[job.tick].append(job)
        actions = actions or {}
        self.observe()
        for self.now in range(ticks):
            for node in self.nodes.values():
                node.store.used_cpu = 0
            for fault in self.faults[self.now]:
                self.inject(fault)
                self.observe()
            while self.pending and self.pending[0][0] == self.now:
                _, _, kind, args = heapq.heappop(self.pending)
                self.handle_event(kind, args)
                if kind == "local" or (kind == "deliver" and args[3] in CUSTODY_MESSAGES | {"cache"}):
                    self.observe()
            for source, dest, key, slot in actions.get(self.now, ()):
                self.nodes[source].begin(dest, key, slot)
            for name, node in self.nodes.items():
                if node.online:
                    node.maintain()
                    offset = self.now + list(self.nodes).index(name)
                    if adaptive and offset % 6 == 0:
                        self.plan(name)
                    if adaptive and offset % 5 == 0:
                        self.advertise(name)
            for job in by_tick[self.now]:
                self.start(job)
            self.snapshot()
        for item in list(self.jobs.values()):
            self.finish(item, "run-ended")
        self.charge("censored_unavailable", len(self.unavailable_since))
        self.charge("censored_unavailable_ticks", sum(ticks - start for start in self.unavailable_since.values()))
        self.charge("ending_durable_loss", len(self.previous_loss))
        self.charge("unsettled_handoffs", sum(not row.settled for node in self.nodes.values()
                                            for row in node.disk.outgoing.values()))
        self.charge("communication_cost", 0.0012 * self.metrics["wire_bytes"] + 0.025 * self.metrics["wire_messages"])
        self.charge("storage_cost", STORAGE_RATE / 6 * self.metrics["storage_byte_ticks"])
        self.charge("verification_cost", VERIFY_RATE * self.metrics["verified_bytes"])
        self.charge("custody_metadata_cost", 0.0003 * self.metrics["custody_record_ticks"])
        self.charge("unserved_cost", UNSERVED_PENALTY * (self.metrics["jobs"] - self.metrics["served"]))
        self.charge("modeled_cost", sum(self.metrics[key] for key in (
            "execution_cost", "communication_cost", "storage_cost", "verification_cost", "custody_metadata_cost",
        )))
        self.charge("service_adjusted_cost", self.metrics["modeled_cost"] + self.metrics["unserved_cost"])
        roles = [[name, key, count] for (name, key), count in sorted(self.roles.items())]
        total = sum(self.roles.values())
        nodes, keys = Counter(), Counter()
        for (name, key), count in self.roles.items():
            nodes[name] += count
            keys[key] += count
        self.metrics["role_information_bits"] = sum(
            count / total * log2(count * total / (nodes[name] * keys[key])) for name, key, count in roles
        )
        previous = {}
        for window, values in sorted(self.role_windows.items()):
            dominant = {}
            for name in self.nodes:
                active = [(count, key) for (peer, key), count in values.items() if peer == name]
                if active:
                    dominant[name] = max(active)[1]
            for name in sorted(previous.keys() & dominant.keys()):
                self.charge("role_comparisons", 1)
                self.charge("role_persisted", previous[name] == dominant[name])
            previous = dominant
        return {"metrics": dict(self.metrics), "roles": roles,
                "roles_by_window": {window: [[name, key, count] for (name, key), count in sorted(values.items())]
                                    for window, values in self.role_windows.items()},
                "counterexamples": self.counterexamples, "snapshots": self.snapshots, "events": self.events}
