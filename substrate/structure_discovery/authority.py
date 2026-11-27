"""Candidate-independent finite checking, certificate issuance and backend admission."""

from dataclasses import dataclass
import json

from .language import (
    MAX_DEPS, MAX_DEPTH, MAX_NODES, PRIMITIVES, SYSTEM, WIDTH, Signature, activate, artifact,
    contract_key, parity_blob, tree,
)
from ..computation import require
from ..machine import canonical_json, digest


@dataclass(frozen=True)
class Certificate:
    key: str
    signature: Signature
    body: tuple
    blob: bytes
    truth: bytes
    depth: int

    def evidence(self):
        return {'artifact': self.key, 'truth': digest(self.truth), 'points': self.signature.size,
                'contract': contract_key(self.signature, self.truth), 'checker': SYSTEM}


def independent(op, values):
    """Reference semantics for the instruction set, independent of lowering templates."""
    if op == 'xor':
        return values[0] ^ values[1]
    if op == 'add':
        return sum(values) % 4
    if op == 'sub':
        return (values[0] + 4 - values[1]) % 4
    if op == 'and':
        return values[0] & values[1]
    if op == 'or':
        return values[0] | values[1]
    if op == 'lo':
        return values[0] % 4
    if op == 'hi':
        return values[0] // 4
    if op == 'pack':
        return values[0] + values[1] * 4
    if op == 'lt':
        return int(values[1] > values[0])
    if op == 'eq':
        return int(not (values[0] ^ values[1]))
    if op in ('word', 'odd'):
        return values[0] % 2
    if op == 'if':
        return values[2 - values[0]]
    raise ValueError('Undefined instruction')


def select(values, signature, table):
    index = 0
    for kind, value in zip(signature.inputs, values, strict=True):
        index = (index << WIDTH[kind]) | value
    return table[index]


class Authority:
    """Only locally verified certificates can discharge a dependency truth obligation."""

    def __init__(self):
        self.leaves = {}

    def bind(self, signature, blob, contract):
        require(type(blob) is bytes and len(blob) <= 8192, 'Artifact exceeds wire bound')
        try:
            row = json.loads(blob)
        except (ValueError, RecursionError) as error:
            raise ValueError('Invalid artifact encoding') from error
        require(type(row) is dict and set(row) ==
                {'system', 'signature', 'contract', 'dependencies', 'body'}, 'Invalid artifact fields')
        require(row['system'] == SYSTEM and canonical_json(row['signature']) ==
                canonical_json(signature.wire()) and row['contract'] == contract, 'Artifact contract mismatch')
        manifest = row['dependencies']
        require(type(manifest) is list and len(manifest) <= MAX_DEPS and
                all(type(k) is str and len(k) == 64 for k in manifest), 'Invalid dependency manifest')
        size, used = 0, set()

        def visit(node, depth):
            nonlocal size
            size += 1
            require(size <= MAX_NODES and depth <= MAX_DEPTH and type(node) is list and node and
                    type(node[0]) is str, 'Invalid or oversized expression')
            op = node[0]
            if op == 'arg':
                require(len(node) == 2 and type(node[1]) is int and 0 <= node[1] < len(signature.inputs),
                        'Invalid argument port')
                return signature.inputs[node[1]]
            if op == 'lit':
                require(len(node) == 3 and type(node[1]) is str and node[1] in WIDTH and
                        type(node[2]) is int and 0 <= node[2] < 1 << WIDTH[node[1]], 'Invalid constant')
                return node[1]
            if op == 'call':
                require(len(node) >= 2 and type(node[1]) is str and node[1] in self.leaves,
                        'Uncertified dependency')
                key = node[1]
                child = self.leaves[key]
                require(digest(child.blob) == child.key == key and depth + child.depth <= MAX_DEPTH,
                        'Dependency binding or expansion depth violation')
                used.add(key)
                inputs, output = child.signature.inputs, child.signature.output
                args = node[2:]
            else:
                require(op in PRIMITIVES, 'Unknown operation')
                inputs, output = PRIMITIVES[op].inputs, PRIMITIVES[op].output
                args = node[1:]
            require(len(args) == len(inputs) and tuple(visit(arg, depth + 1) for arg in args) == inputs,
                    'Incompatible wiring or arity')
            return output

        require(visit(row['body'], 1) == signature.output, 'Wrong result type')
        require(manifest == sorted(used) and canonical_json(row) == blob, 'Noncanonical artifact or dependency list')
        return tree(row['body'])

    def output(self, expr, point):
        op = expr[0]
        if op == 'arg':
            return point[expr[1]]
        if op == 'lit':
            return expr[2]
        if op == 'call':
            leaf = self.leaves[expr[1]]
            values = tuple(self.output(child, point) for child in expr[2:])
            return select(values, leaf.signature, leaf.truth)
        return independent(op, tuple(self.output(child, point) for child in expr[1:]))

    def subrelation(self, root, boundary, args):
        """Derive the new component's contract by cutting an admitted program at explicit ports."""
        # Inlined exact semantics take the independently nominated boundary values as inputs.
        expr, ports = boundary

        def cut(node, point):
            if node in ports:
                return point[ports.index(node)]
            op = node[0]
            if op == 'lit':
                return node[2]
            if op == 'call':
                child = self.leaves[node[1]]
                return select(tuple(cut(e, point) for e in node[2:]), child.signature, child.truth)
            require(op != 'arg', 'Extraction cut omits an input')
            return independent(op, tuple(cut(e, point) for e in node[1:]))

        require(root is not None, 'Extraction requires a verified root')
        return bytes(cut(expr, point) for point in args.points())

    def certify(self, signature, blob, expected):
        key = contract_key(signature, expected)
        expr = self.bind(signature, blob, key)
        witness = self.compare(signature, expr, expected)
        require(witness is None, f'Component mismatch {witness}')
        # Retained components are self-contained. Roots may compose multiple certified leaves.
        row = json.loads(blob)
        require(not row['dependencies'], 'Leaf certificates require standalone components')

        def height(node):
            return 1 + max((height(arg) for arg in node[1:] if type(arg) is tuple), default=0)

        certificate = Certificate(digest(blob), signature, expr, blob, expected, height(expr))
        self.leaves[certificate.key] = certificate
        return certificate

    def compare(self, signature, expr, expected):
        for point, want in zip(signature.points(), expected, strict=True):
            got = self.output(expr, point)
            if got != want:
                return point, want, got
        return None

    def root(self, signature, blob, expected):
        key = contract_key(signature, expected)
        expr = self.bind(signature, blob, key)
        witness = self.compare(signature, expr, expected)
        if witness is not None:
            return None, witness
        return {'artifact': digest(blob), 'contract': key, 'points': signature.size,
                'truth': digest(expected), 'dependencies': json.loads(blob)['dependencies'],
                'checker': SYSTEM}, None

    def derivative(self, signature, key, blob, expected):
        require(len(expected) == signature.size, 'Wrong independent contract size')
        kernel = activate(signature, key, blob)
        for point, want in zip(signature.points(), expected, strict=True):
            got = kernel(point)
            require(got == want, f'Compiled mismatch at {point}: {got} != {want}')
        return kernel


def compile_table(signature, key, expression, leaves):
    """Trusted closure templates; no generated Python or native instruction execution."""
    slots = {}

    def perform(expr, inputs):
        op = expr[0]
        if op == 'arg':
            return inputs[expr[1]]
        if op == 'lit':
            return expr[2]
        if op == 'call':
            child = leaves[expr[1]]
            args = tuple(perform(e, inputs) for e in expr[2:])
            return perform(child.body, args)
        return PRIMITIVES[op].apply(*(perform(e, inputs) for e in expr[1:]))

    def build(expr):
        if expr in slots:
            return slots[expr]
        op = expr[0]
        if op == 'arg':
            index = expr[1]
            fn = lambda p: p[index]
        elif op == 'lit':
            value = expr[2]
            fn = lambda _: value
        elif op == 'call':
            child = leaves[expr[1]]
            inputs = tuple(build(e) for e in expr[2:])
            fn = lambda p: perform(child.body, tuple(item(p) for item in inputs))
        else:
            inputs = tuple(build(e) for e in expr[1:])
            apply = PRIMITIVES[op].apply
            fn = lambda p: apply(*(item(p) for item in inputs))
        slots[expr] = fn
        return fn

    execute = build(expression)
    return parity_blob(signature, key, bytes(execute(point) for point in signature.points()))

