"""Evaluator-only catalogue. Reference and conventional IR are separately expressed."""

from dataclasses import dataclass
from itertools import permutations
from random import Random

from .language import PRIMITIVES, Signature, contract_key
from .search import EXAMPLES, Observation


def x(a, b):
    return ('xor', a, b)


def add(a, b):
    return ('add', a, b)


def sub(a, b):
    return ('sub', a, b)


def both(a, b):
    return ('and', a, b)


def either(a, b):
    return ('or', a, b)


def pack(a, b):
    return ('pack', a, b)


def mix(a, b):
    return add(a, x(a, b))


def mask(a, b):
    return sub(either(a, b), b)


A, B, C = (('arg', i) for i in range(3))
L, H = ('lo', A), ('hi', A)
ZERO, ONE = ('lit', 'w', 0), ('lit', 'w', 1)


@dataclass(frozen=True)
class Task:
    name: str
    family: str
    signature: Signature
    reference: object
    conventional: tuple
    ambiguous: bool = False

    def truth(self):
        return bytes(self.reference(*p) for p in self.signature.points())

    def key(self):
        return contract_key(self.signature, self.truth())

    def observe(self, seed):
        points = tuple(self.signature.points())
        random = Random(seed)
        sample = random.sample(points, min(EXAMPLES, len(points)))
        return Observation(self.signature, tuple((p, self.reference(*p)) for p in sample))

    def sketch(self):
        nodes, index = [], {}

        def shape(expr):
            if expr not in index:
                if expr[0] in ('arg', 'lit'):
                    node = expr
                elif expr[0] in ('lo', 'hi') and expr[1][0] == 'arg':
                    node = ('fixed', expr)
                else:
                    op = PRIMITIVES[expr[0]]
                    node = ('node', op.inputs, op.output, tuple(shape(e) for e in expr[1:]))
                index[expr] = len(nodes)
                nodes.append(node)
            return index[expr]

        root = shape(self.conventional)
        return tuple(nodes), root

    def permutation_key(self):
        # Detect equal external relations after permutations of equally typed input ports.
        equivalent = []
        types = self.signature.inputs
        for order in permutations(range(len(types))):
            if tuple(types[i] for i in order) == types:
                equivalent.append(bytes(self.reference(*(point[i] for i in order))
                                        for point in self.signature.points()))
        return contract_key(self.signature, min(equivalent))


def teaching():
    return (
        Task('pair-lesson', 'teaching-pair', Signature(('w', 'w'), 'p'),
             lambda a, b: ((a + (a ^ b)) % 4) + 4 * ((a - b) % 4), pack(mix(A, B), sub(A, B))),
        Task('guard-lesson', 'teaching-guard', Signature(('w', 'w', 'b'), 'w'),
             lambda a, b, g: (a & (3 ^ b)) if g else b, ('if', C, mask(A, B), B)),
    )


def development():
    return (
        Task('carry-preview', 'development', Signature(('p', 'w'), 'w'),
             lambda p, k: ((p % 4 + p // 4) % 4) ^ k, x(add(L, H), B)),
        Task('funnel-preview', 'development', Signature(('p', 'w'), 'p'),
             lambda p, k: (p // 4) + 4 * (((p % 4) - k) % 4), pack(H, sub(L, B))),
    )


def held_out():
    # The catalogue uses explicit formulas and sequential references, never generated trees.
    def event_fold(events, start):
        outputs = []
        for event in (events % 4, events // 4):
            start = (start + (start ^ event)) % 4
            outputs.append(start)
        return outputs[0] + 4 * outputs[1]

    def mixed_event_fold(events, start):
        first = (start + (start ^ (events & 3))) & 3
        return first + 4 * ((first + (events >> 2)) & 3)

    def gated_events(events, start, reset):
        previous = 0 if reset else start
        first = (previous ^ (events & 3))
        second = (first + (events >> 2)) & 3
        return first + 4 * second

    def merge_workflow(p, k):
        left, right = p & 3, p >> 2
        delta = (left - k) & 3
        normalized = (right + (right ^ delta)) & 3
        return normalized + 4 * (left ^ normalized)

    def guarded_update(p, k):
        left, right = p % 4, p // 4
        save = right if left < k else left
        return save + 4 * ((right - k) % 4)

    def staged_mask(p, k):
        left, right = p % 4, p // 4
        a, b = right & (3 ^ left), left & (3 ^ k)
        return (a ^ b) + 4 * a

    step = mix(B, L)
    reset_step = x(('if', C, ZERO, B), L)
    normalized = mix(H, sub(L, B))
    m = mask(H, L)
    return (
        Task('rolling-mix', 'event', Signature(('p', 'w'), 'p'), event_fold,
             pack(step, mix(step, H))),
        Task('mixed-rolling-update', 'event', Signature(('p', 'w'), 'p'), mixed_event_fold,
             pack(step, add(step, H))),
        Task('reset-prefix', 'event', Signature(('p', 'w', 'b'), 'p'), gated_events,
             pack(reset_step, add(reset_step, H))),
        Task('tagged-record', 'record', Signature(('p', 'w'), 'p'),
             lambda p, k: ((p % 4 + (p % 4 ^ k)) % 4) + 4 * (p // 4 ^ k),
             pack(mix(L, B), x(H, B))),
        Task('lane-filter', 'record', Signature(('p', 'w'), 'p'),
             lambda p, k: ((p % 4) & (3 ^ k)) + 4 * (p // 4), pack(mask(L, B), H)),
        Task('guarded-record-update', 'record', Signature(('p', 'w'), 'p'), guarded_update,
             pack(('if', ('lt', L, B), H, L), sub(H, B))),
        Task('swap-stream-encoding', 'transform', Signature(('p',), 'p'),
             lambda p: ((p & 3) << 2) | (p >> 2), pack(H, L)),
        Task('sum-difference-code', 'transform', Signature(('p',), 'p'),
             lambda p: ((p // 4 - p % 4) & 3) * 4 + ((p % 4 + p // 4) & 3),
             pack(add(L, H), sub(H, L)), True),
        Task('mixed-bit-code', 'transform', Signature(('p',), 'p'),
             lambda p: (p // 4 + ((p >> 2) ^ (p & 3))) % 4 + 4 * ((p >> 2) & (p & 3)),
             pack(mix(H, L), both(L, H)), True),
        Task('adjusted-blend', 'arithmetic', Signature(('w', 'w', 'w'), 'w'),
             lambda a, b, c: (b + (b ^ c) - a) % 4, sub(mix(B, C), A)),
        Task('carry-compare', 'arithmetic', Signature(('p', 'w'), 'b'),
             lambda p, k: int(((p % 4 + (p % 4 ^ p // 4)) & 3) < k), ('lt', mix(L, H), B)),
        Task('mask-delta', 'arithmetic', Signature(('w', 'w', 'w'), 'w'),
             lambda a, b, c: ((b & (3 ^ a)) ^ c), x(mask(B, A), C)),
        Task('normalize-merge', 'workflow', Signature(('p', 'w'), 'p'), merge_workflow,
             pack(normalized, x(L, normalized))),
        Task('mask-and-merge', 'workflow', Signature(('p', 'w'), 'p'), staged_mask,
             pack(x(m, mask(L, B)), m)),
        Task('workflow-mark', 'workflow', Signature(('p', 'w'), 'p'),
             lambda p, k: int(p % 4 < (p // 4 ^ k)) + 4 * ((p // 4 + k) & 3),
             pack(('word', ('lt', L, x(H, B))), add(H, B))),
    )


def split():
    parts = {'teaching': teaching(), 'development': development(), 'held_out': held_out()}
    fingerprint = {k: {t.name: {'family': t.family, 'contract': t.key(), 'port_permutation': t.permutation_key()}
                       for t in tasks} for k, tasks in parts.items()}
    keys = [entry['port_permutation'] for group in fingerprint.values() for entry in group.values()]
    if len(keys) != len(set(keys)):
        raise ValueError('Contract split has a duplicate up to type-preserving port permutation')
    return fingerprint

