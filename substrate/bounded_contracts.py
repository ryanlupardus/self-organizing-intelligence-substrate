"""Evaluator-owned bounded contracts, independent references, and exact admission."""

from dataclasses import dataclass
from itertools import product
from random import Random
from time import perf_counter_ns

from . import bounded_ir as ir
from .computation import require
from .machine import canonical_json, digest
from .mobility import decode_wire

SIGNATURES = {
    "numeric": (ir.SCALAR, "u2"),
    "stream": (("vec4", "u2", "bit"), "vec4"),
    "record": (("u4", "u4", "bit"), "u4"),
    "graph": (("graph", "set", "bit"), "set"),
}
SCALAR_NAMES = ("clip", "distance", "max", "product", "wrap", "xor")
UNIVERSE = {name: tuple(range(size)) for name, size in ir.DOMAINS.items()}
UNIVERSE["vec4"] = tuple(product(range(4), repeat=4))


@dataclass(frozen=True)
class Mismatch(ValueError):
    point: tuple
    expected: object
    actual: object

    def __str__(self):
        return f"{self.point!r}: expected {self.expected!r}, got {self.actual!r}"


def math_reference(kind, x, y):
    if kind == "clip":
        return (0, 1, 2, 3, 3, 3, 3)[x + y]
    if kind == "distance":
        return (x - y) if x > y else (y - x)
    if kind == "max":
        return x if x >= y else y
    if kind == "product":
        return 3 if x * y >= 3 else x * y
    if kind == "wrap":
        return (x + y) % 4
    if kind == "xor":
        return ((x + y) - 2 * (x & y))
    raise ValueError("Unknown numeric contract")


def graph_reference(encoded, origins, direction, depth):
    links = {(u, v) for u in range(3) for v in range(3) if u != v
             and (encoded // (2 ** (2 * u + v - (u < v)))) % 2}
    if direction:
        links = {(v, u) for u, v in links}
    distances = {v: 0 for v in range(3) if (origins // (2 ** v)) % 2}
    todo = list(distances)
    for start in todo:
        if distances[start] >= depth:
            continue
        for u, v in links:
            if u == start and v not in distances:
                distances[v] = distances[start] + 1
                todo.append(v)
    return sum(2 ** v for v in distances)


@dataclass(frozen=True)
class Contract:
    family: str
    layout: int
    rule: str

    def __post_init__(self):
        require(self.family in SIGNATURES and ir.literal(self.layout, 4), "Invalid contract")
        require((self.rule == "reach" if self.family == "graph" else self.rule in SCALAR_NAMES)
                and (self.family != "numeric" or self.layout == 0), "Invalid contract semantics")

    @property
    def signature(self):
        return SIGNATURES[self.family]

    @property
    def identifier(self):
        return self.family, self.layout, self.rule

    @property
    def key(self):
        return digest(canonical_json(("sois-010-contract", self.identifier, self.signature)))

    def points(self):
        return product(*(UNIVERSE[t] for t in self.signature[0]))

    def reference(self, *args):
        if self.family == "numeric":
            return math_reference(self.rule, *args)
        if self.family == "graph":
            # Layouts 0–2 are distinct reachability depths. Layout 3 uses the complement
            # of the given directed edge relation and tests the language/search boundary.
            graph, start, rev = args
            return graph_reference(graph ^ 63 if self.layout == 3 else graph,
                                   start, rev, min(self.layout, 2))
        if self.family == "stream":
            events, start, reset = args
            out = []
            for size in range(1, 5):
                tail = reset and size > self.layout
                x = 0 if tail else start
                for event in events[self.layout if tail else 0:size]:
                    x = math_reference(self.rule, x, event)
                out.append(x)
            return tuple(out)
        left, right, tag = args
        pairs = [divmod(word, 4)[::-1] for word in (left, right)]
        if bool(tag) != bool(self.layout % 2):
            pairs[1] = pairs[1][::-1]
        low, high = (math_reference(self.rule, *lane) for lane in zip(*pairs))
        if self.layout >= 2:
            high = math_reference(self.rule, low, high)
        return high * 4 + low

    def examples(self, seed):
        points = list(self.points())
        if self.family != "numeric":
            points = Random(seed).sample(points, 27 if self.family == "graph" else 24)
        return tuple((p, self.reference(*p)) for p in points)


def behavioral_digest(contract):
    return digest(canonical_json([contract.signature, [contract.reference(*p) for p in contract.points()]]))


def semantic_key(truth):
    require(type(truth) is bytes and len(truth) == 16 and max(truth) < 4, "Invalid scalar truth")
    transpose = bytes(truth[4 * b + a] for a, b in product(range(4), repeat=2))
    return digest(min(truth, transpose))


def prove_component(blob, truth):
    semantic_key(truth)
    evaluate = ir.scalar(blob)
    for i, p in enumerate(product(range(4), repeat=2)):
        value = evaluate(p)
        if type(value) is not int or value != truth[i]:
            raise Mismatch(p, truth[i], value)
    return {"artifact": digest(blob), "truth": digest(truth), "points": 16,
            "semantic": semantic_key(truth), "backend": "scalar-exhaustion-v1"}


@dataclass(frozen=True)
class Leaf:
    blob: bytes
    truth: bytes

    def serialize(self):
        return canonical_json({"artifact": self.blob.hex(), "truth": self.truth.hex()})


def unpack_leaf(blob):
    data = ir.read(blob)
    require(set(data) == {"artifact", "truth"} and all(type(x) is str for x in data.values()),
            "Invalid leaf envelope")
    leaf = Leaf(bytes.fromhex(data["artifact"]), bytes.fromhex(data["truth"]))
    require(leaf.serialize() == blob and len(leaf.truth) == 16, "Noncanonical leaf envelope")
    return leaf


class Authority:
    """A node-local bounded certificate store. A new root is always checked in full."""

    def __init__(self, capacity=8):
        require(ir.literal(capacity, 33), "Invalid certificate capacity")
        self.capacity = capacity
        self.leaves = {}

    def leaf(self, key, leaf):
        require(digest(leaf.blob) == key, "Wrong executable dependency")
        identity = key, digest(leaf.truth)
        if identity in self.leaves:
            return self.leaves[identity], True
        proof = prove_component(leaf.blob, leaf.truth)
        if self.capacity:
            if len(self.leaves) == self.capacity:
                del self.leaves[next(iter(self.leaves))]
            self.leaves[identity] = proof
        return proof, False

    def admit(self, contract, wire, key, fetch, intrinsics):
        blob = decode_wire(wire, key)
        dependencies = {}
        proofs = []
        state = ir.read(blob)
        keys = ir.wire_dependencies(state.get("body"))
        require(len(keys) <= ir.MAX_DEPS, "Excess dependencies")
        for child in keys:
            leaf = fetch(child)
            proof, _ = self.leaf(child, leaf)
            proofs.append(proof)
            dependencies[child] = leaf.blob
        return verify_root(contract, blob, dependencies.__getitem__, intrinsics, proofs)


def verify_root(contract, blob, fetch, intrinsics, leaves=()):
    evaluate = ir.load(blob, contract.key, *contract.signature, fetch, intrinsics)
    values = []
    for point in contract.points():
        expected, actual = contract.reference(*point), evaluate(*point)
        if actual != expected:
            raise Mismatch(point, expected, actual)
        values.append(actual)
    return {"contract": contract.key, "artifact": digest(blob), "points": len(values),
            "truth": digest(canonical_json([contract.signature, values])),
            "leaves": list(leaves), "backend": "bounded-product-exhaustion-v1"}
