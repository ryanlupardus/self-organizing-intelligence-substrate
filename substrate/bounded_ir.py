"""SOIS-010 typed data programs. Dispatch targets are trusted, fixed operations."""

from dataclasses import dataclass
import json
import operator

from .computation import address, require
from .machine import canonical_json, digest

DOMAINS = {"u2": 4, "u4": 16, "bit": 2, "vec4": 256, "graph": 64, "set": 8}
SCALAR = ("u2", "u2")
MAX_BYTES = 24_576
MAX_DEPTH = 12
MAX_NODES = 96
MAX_DEPS = 4
EDGES = ((0, 1), (0, 2), (1, 0), (1, 2), (2, 0), (2, 1))
COMMUTATIVE = frozenset(("sum", "mul", "max", "min", "xor", "and", "or"))
OPERATORS = {
    "sum": (SCALAR, "u4", operator.add),
    "mul": (SCALAR, "u4", operator.mul),
    "max": (SCALAR, "u2", max),
    "min": (SCALAR, "u2", min),
    "xor": (SCALAR, "u2", operator.xor),
    "and": (SCALAR, "u2", operator.and_),
    "or": (SCALAR, "u2", operator.or_),
    "sub": (SCALAR, "u2", lambda a, b: (a - b) & 3),
    "cap": (("u4",), "u2", lambda x: min(x, 3)),
    "low": (("u4",), "u2", lambda x: x & 3),
    "inv": (("u2",), "u2", lambda x: x ^ 3),
}


def term(op, *args):
    return (op, *(sorted(args) if op in COMMUTATIVE else args))


def read(blob):
    require(type(blob) is bytes and 0 < len(blob) <= MAX_BYTES, "Artifact exceeds byte limit")
    try:
        obj = json.loads(blob)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Malformed artifact") from exc
    require(type(obj) is dict, "Expected an artifact record")
    return obj


def literal(value, limit):
    return type(value) is int and 0 <= value < limit


def valid(value, kind):
    if kind == "vec4":
        return type(value) is tuple and len(value) == 4 and all(literal(v, 4) for v in value)
    return literal(value, DOMAINS[kind])


def checked(inputs, result, evaluate):
    def execute(*values):
        require(len(values) == len(inputs) and all(valid(v, t) for v, t in zip(values, inputs)),
                "Input differs from declared type")
        out = evaluate(values)
        require(valid(out, result), "Output differs from declared type")
        return out
    return execute


def scan(combine, events, start, reset, pattern):
    result = []
    for i, value in enumerate(events):
        if reset and i == pattern:
            start = 0
        start = combine((start, value))
        result.append(start)
    return tuple(result)


def record(combine, left, right, tag, layout):
    a, b = left & 3, left >> 2
    c, d = right & 3, right >> 2
    if tag ^ (layout & 1):
        c, d = d, c
    low, high = combine((a, c)), combine((b, d))
    if layout & 2:
        high = combine((low, high))
    return low | (high << 2)


def propagate(graph, seen, reverse, rounds, mode):
    edges = tuple((b, a) for a, b in EDGES) if reverse else EDGES
    if mode == "rows":
        rows = [0, 0, 0]
        for i, (a, b) in enumerate(edges):
            if graph & (1 << i):
                rows[a] |= 1 << b
        arcs = tuple((1 << a, b) for a, b in enumerate(rows))
    else:
        arcs = tuple((1 << a, 1 << b) for i, (a, b) in enumerate(edges) if graph & (1 << i))
    for _ in range(rounds):
        extended = seen
        for starts, targets in arcs:
            if seen & starts:
                extended |= targets
        if extended == seen:
            break
        seen = extended
    return seen


def wire_dependencies(expr):
    keys = set()
    stack = [expr]
    while stack:
        item = stack.pop()
        if type(item) in (tuple, list) and item:
            if item[0] == "ref":
                require(len(item) == 2 and address(item[1]), "Invalid dependency address")
                keys.add(item[1])
            stack.extend(item[1:])
    return tuple(sorted(keys))


@dataclass(frozen=True)
class Program:
    contract: str
    body: tuple

    def serialize(self):
        return canonical_json({"schema": "sois-010-program", "contract": self.contract,
                               "deps": wire_dependencies(self.body), "body": self.body})


def component(body):
    return canonical_json({"schema": "sois-010-scalar", "body": body})


class Compiler:
    def __init__(self, deps, intrinsics=None):
        self.deps = deps
        self.intrinsics = intrinsics
        self.nodes = 0

    def build(self, expression, inputs, depth=0):
        self.nodes += 1
        require(depth <= MAX_DEPTH and self.nodes <= MAX_NODES, "Program exceeds syntax limits")
        require(type(expression) is list and expression and type(expression[0]) is str, "Bad expression")
        op, *args = expression
        if op in ("arg", "literal"):
            require(len(args) == 1 and literal(args[0], len(inputs) if op == "arg" else 4), "Bad operand")
            i = args[0]
            return ((inputs[i], lambda v: v[i]) if op == "arg" else ("u2", lambda _: i))
        if op == "table2":
            require(inputs == SCALAR and len(args) == 1 and type(args[0]) is str and
                    len(args[0]) == 16 and all(v in "0123" for v in args[0]), "Bad scalar table")
            vals = tuple(map(int, args[0]))
            return "u2", lambda v: vals[v[0] * 4 + v[1]]
        if op == "portable":
            require(depth == 0 and self.intrinsics is not None, "Portable executor is root only")
            return self.intrinsics(args, inputs)
        if op == "ref":
            require(inputs == SCALAR and len(args) == 1 and address(args[0]) and args[0] in self.deps,
                    "Invalid component reference")
            return "u2", self.deps[args[0]]
        if op in ("scan", "record"):
            limit = 4
            require(len(args) == 5 and literal(args[0], limit), "Invalid operator parameter")
            layout, body, *operands = args
            output, combine = self.build(body, SCALAR, depth + 1)
            require(output == "u2", "Operator parameter must produce u2")
            signature = ("vec4", "u2", "bit") if op == "scan" else ("u4", "u4", "bit")
            children = self.operands(operands, signature, inputs, depth)
            operation = scan if op == "scan" else record
            return signature[0], lambda v: operation(combine, *(child(v) for child in children), layout)
        if op == "graph":
            require(len(args) == 5 and args[0] in ("rows", "edges") and literal(args[1], 4),
                    "Invalid bounded graph plan")
            mode, count, *operands = args
            children = self.operands(operands, ("graph", "set", "bit"), inputs, depth)
            return "set", lambda v: propagate(*(child(v) for child in children), count, mode)
        require(op in OPERATORS, "Unknown opcode")
        signature, output, operation = OPERATORS[op]
        require(op not in COMMUTATIVE or args == sorted(args, key=_ordered), "Noncanonical operands")
        children = self.operands(args, signature, inputs, depth)
        if len(children) == 1:
            (child,) = children
            return output, lambda v: operation(child(v))
        a, b = children
        return output, lambda v: operation(a(v), b(v))

    def operands(self, args, signature, inputs, depth):
        require(len(args) == len(signature), "Wrong operand count")
        nodes = [self.build(arg, inputs, depth + 1) for arg in args]
        require(tuple(t for t, _ in nodes) == signature, "Operand type mismatch")
        return tuple(fn for _, fn in nodes)


def _ordered(expr):
    # Compare the canonical JSON tree as tuples, including integer operands.
    if type(expr) is list:
        return ("array", tuple(_ordered(child) for child in expr))
    return (type(expr).__name__, expr if type(expr) in (int, str) else str(expr))


def scalar(blob):
    item = read(blob)
    require(set(item) == {"schema", "body"} and item["schema"] == "sois-010-scalar" and
            canonical_json(item) == blob, "Noncanonical scalar")
    kind, fn = Compiler({}).build(item["body"], SCALAR)
    require(kind == "u2", "Scalar result must be u2")
    return fn


def load(blob, contract, inputs, output, fetch, intrinsics=None):
    spec = read(blob)
    require(set(spec) == {"schema", "contract", "deps", "body"} and
            spec["schema"] == "sois-010-program" and spec["contract"] == contract and
            canonical_json(spec) == blob, "Noncanonical or mismatched program")
    keys = wire_dependencies(spec["body"])
    require(spec["deps"] == list(keys) and len(keys) <= MAX_DEPS, "Dependency manifest mismatch")
    resolved = {}
    for key in keys:
        data = fetch(key)
        require(type(data) is bytes and digest(data) == key, "Dependency content mismatch")
        resolved[key] = scalar(data)
    result, evaluate = Compiler(resolved, intrinsics).build(spec["body"], inputs)
    require(result == output, "Root type mismatch")
    return checked(inputs, output, evaluate)
