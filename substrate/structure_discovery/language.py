"""Shared finite ABI, declarative primitives and a validated table backend."""

from dataclasses import dataclass
from itertools import product
from math import prod
import operator

from ..computation import require
from ..machine import canonical_json, digest


WIDTH = {'b': 1, 'w': 2, 'p': 4}
MAGIC = b'S12\x01'
MAX_NODES = 64
MAX_DEPTH = 12
MAX_POINTS = 256
MAX_DEPS = 8
SYSTEM = 'sois-012-finite-v1'


@dataclass(frozen=True)
class Signature:
    inputs: tuple
    output: str

    def __post_init__(self):
        require(1 <= len(self.inputs) <= 4 and
                all(t in WIDTH for t in (*self.inputs, self.output)) and
                self.size <= MAX_POINTS, 'Unsupported finite signature')

    @property
    def size(self):
        return prod(1 << WIDTH[t] for t in self.inputs)

    def points(self):
        return product(*(range(1 << WIDTH[t]) for t in self.inputs))

    def wire(self):
        return self.inputs, self.output


@dataclass(frozen=True)
class Primitive:
    inputs: tuple
    output: str
    apply: object
    unordered: bool = False


PRIMITIVES = {
    'xor': Primitive(('w', 'w'), 'w', operator.xor, True),
    'add': Primitive(('w', 'w'), 'w', lambda a, b: (a + b) & 3, True),
    'sub': Primitive(('w', 'w'), 'w', lambda a, b: (a - b) & 3),
    'and': Primitive(('w', 'w'), 'w', operator.and_, True),
    'or': Primitive(('w', 'w'), 'w', operator.or_, True),
    'lo': Primitive(('p',), 'w', lambda a: a & 3),
    'hi': Primitive(('p',), 'w', lambda a: a >> 2),
    'pack': Primitive(('w', 'w'), 'p', lambda a, b: a + 4 * b),
    'lt': Primitive(('w', 'w'), 'b', lambda a, b: int(a < b)),
    'eq': Primitive(('w', 'w'), 'b', lambda a, b: int(a == b), True),
    'word': Primitive(('b',), 'w', int),
    'odd': Primitive(('w',), 'b', lambda a: a & 1),
    'if': Primitive(('b', 'w', 'w'), 'w', lambda c, a, b: a if c else b),
}
CONSTANTS = (('lit', 'w', 0), ('lit', 'w', 1), ('lit', 'b', 0), ('lit', 'b', 1))


def tree(raw):
    """Convert JSON lists after the bounded wire parser has read them."""
    return tuple(map(tree, raw)) if type(raw) is list else raw


def children(expr):
    return () if expr[0] in ('arg', 'lit') else expr[2:] if expr[0] == 'call' else expr[1:]


def deps(expr):
    keys = {expr[1]} if expr[0] == 'call' else set()
    for child in children(expr):
        keys.update(deps(child))
    return tuple(sorted(keys))


def body_size(expr):
    return 1 + sum(map(body_size, children(expr)))


def artifact(signature, expr, contract=None):
    return canonical_json({'system': SYSTEM, 'signature': signature.wire(), 'contract': contract,
                           'dependencies': deps(expr), 'body': expr})


def parity_blob(signature, contract, truth):
    require(type(truth) is bytes and len(truth) == signature.size, 'Wrong table length')
    return MAGIC + bytes.fromhex(contract) + truth


def activate(signature, contract, blob):
    """The same checked backend serves synthesized and conventional programs."""
    require(type(blob) is bytes and len(blob) == 36 + signature.size and
            blob[:4] == MAGIC and blob[4:36].hex() == contract, 'Invalid table envelope')
    lookup = blob[36:].__getitem__
    shifts = tuple(WIDTH[t] for t in signature.inputs)
    limits = tuple(1 << width for width in shifts)
    output_limit = 1 << WIDTH[signature.output]
    require(max(blob[36:]) < output_limit, 'Invalid table output')

    def execute(values):
        require(type(values) is tuple and len(values) == len(limits), 'Wrong request shape')
        index = 0
        for value, shift, bound in zip(values, shifts, limits):
            require(type(value) is int and 0 <= value < bound, 'Wrong request value')
            index = (index << shift) | value
        return lookup(index)

    return execute


def contract_key(signature, truth):
    return digest(canonical_json((signature.wire(), truth.hex())))

