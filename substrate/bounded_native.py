"""Conventional finite algorithms and indexed data representation for SOIS-010."""

from .bounded_contracts import SIGNATURES, SCALAR_NAMES
from .bounded_ir import DOMAINS, Program, literal
from .computation import require


RULES = {
    "clip": lambda a, b: min(3, a + b),
    "distance": lambda a, b: abs(a - b),
    "max": max,
    "product": lambda a, b: min(3, a * b),
    "wrap": lambda a, b: (a + b) & 3,
    "xor": lambda a, b: a ^ b,
}
SHIFTS = ((0, 0), (2, 1), (4, 2))


def native_scan(combine, layout):
    def execute(args):
        events, state, reset = args
        if not reset:
            a = combine(state, events[0])
            b = combine(a, events[1])
            c = combine(b, events[2])
            return a, b, c, combine(c, events[3])
        a = combine(0 if layout == 0 else state, events[0])
        b = combine(0 if layout == 1 else a, events[1])
        c = combine(0 if layout == 2 else b, events[2])
        return a, b, c, combine(0 if layout == 3 else c, events[3])
    return execute


def native_record(combine, layout):
    def execute(args):
        lword, rword, tag = args
        if tag ^ (layout & 1):
            rword = (rword >> 2) | ((rword & 3) << 2)
        low = combine(lword & 3, rword & 3)
        high = combine(lword >> 2, rword >> 2)
        return low | ((combine(low, high) if layout & 2 else high) << 2)
    return execute


def adjacency(edges, reverse):
    rows = ((edges & 3) << 1, (edges >> 2 & 1) | (edges >> 1 & 4), edges >> 4)
    if not reverse:
        return rows
    return ((rows[1] & 1) << 1 | (rows[2] & 1) << 2,
            (rows[0] >> 1 & 1) | (rows[2] & 2) << 1,
            (rows[0] >> 2) | (rows[1] >> 1 & 2))


def native_graph(layout):
    def execute(args):
        edges, seen, reverse = args
        if layout == 0:
            return seen
        rows = adjacency(edges ^ 63 if layout == 3 else edges, reverse)
        for _ in range(min(layout, 2)):
            seen |= (rows[0] if seen & 1 else 0) | (rows[1] if seen & 2 else 0) | (rows[2] if seen & 4 else 0)
        return seen
    return execute


def original(family, layout, rule):
    if family == "graph":
        return native_graph(layout)
    combine = RULES[rule]
    if family == "numeric":
        return lambda p: combine(*p)
    kernel = native_scan if family == "stream" else native_record
    return kernel(combine, layout)


def pack_vector(values):
    a, b, c, d = values
    return (a << 6) | (b << 4) | (c << 2) | d


VECTORS = tuple((x >> 6, x >> 4 & 3, x >> 2 & 3, x & 3) for x in range(256))


def indexed(input_types, output_type, data):
    if input_types[0] == "vec4":
        return lambda p: VECTORS[data[pack_vector(p[0]) * 8 + p[1] * 2 + p[2]]]
    if len(input_types) == 2:
        return lambda p: data[p[0] * 4 + p[1]]
    stride = DOMAINS[input_types[1]] * 2
    return lambda p: data[p[0] * stride + p[1] * 2 + p[2]]


def portable(args, inputs):
    require(len(args) == 4 and args[0] in ("native", "indexed") and
            type(args[1]) is str and args[1] in SIGNATURES and literal(args[2], 4), "Invalid portable kernel")
    kind, family, layout, payload = args
    signature, output = SIGNATURES[family]
    require(signature == inputs, "Portable signature mismatch")
    if kind == "native":
        allowed = ("reach",) if family == "graph" else SCALAR_NAMES
        require(payload in allowed, "Unknown portable rule")
        return output, original(family, layout, payload)
    extent = 1
    for t in inputs:
        extent *= DOMAINS[t]
    require(type(payload) is str and len(payload) == 2 * extent, "Invalid indexing extent")
    table = bytes.fromhex(payload)
    require(table.hex() == payload and max(table) < DOMAINS[output], "Invalid indexing data")
    return output, indexed(inputs, output, table)


def conventional(contract):
    native = Program(contract.key, ("portable", "native", *contract.identifier)).serialize()
    run = original(*contract.identifier)
    encoder = pack_vector if contract.signature[1] == "vec4" else int
    data = bytes(encoder(run(p)) for p in contract.points())
    dense = Program(contract.key, ("portable", "indexed", contract.family, contract.layout, data.hex())).serialize()
    return {"native": native, "indexed": dense}
