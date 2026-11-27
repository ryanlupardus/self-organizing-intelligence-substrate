"""Synthesis sees observations, generic types and admitted components only."""

from collections import defaultdict, deque
from dataclasses import dataclass
from itertools import product

from .language import CONSTANTS, PRIMITIVES, WIDTH, Signature, children


BUDGET = 2400
PROOFS = 4
EXAMPLES = 14
MAX_LEVEL = 5
BANK = 320
ROOT_CACHE = 24
LIBRARY = 6


@dataclass(frozen=True)
class Observation:
    signature: Signature
    examples: tuple


@dataclass(frozen=True)
class Macro:
    key: str
    signature: Signature
    truth: bytes


@dataclass
class Term:
    body: tuple
    values: tuple
    rank: int


def split(total, arity):
    if arity == 0:
        if total == 0:
            yield ()
        return
    for cost in range(total + 1):
        for suffix in split(total - cost, arity - 1):
            yield (cost, *suffix)


def round_robin(sources):
    queue = deque(sources)
    while queue:
        source = queue.popleft()
        item = next(source, None)
        if item is not None:
            yield item
            queue.append(source)


def evaluator(observation, macros):
    points = tuple(x for x, _ in observation.examples)
    by_key = {item.key: item for item in macros}

    def evaluate(expr):
        op = expr[0]
        if op == 'arg':
            return tuple(p[expr[1]] for p in points)
        if op == 'lit':
            return (expr[2],) * len(points)
        if op == 'call':
            apply = macro_function(by_key[expr[1]])
        else:
            apply = PRIMITIVES[op].apply
        return tuple(map(apply, *(evaluate(sub) for sub in children(expr))))

    return evaluate


def macro_function(macro):
    widths = tuple(WIDTH[t] for t in macro.signature.inputs)

    def apply(*values):
        index = 0
        for width, value in zip(widths, values):
            index = (index << width) | value
        return macro.truth[index]

    return apply


def hinted(shape):
    """Only the supplied-boundary control receives this anonymized typed DAG."""
    nodes, root = shape
    choices = []
    for node in nodes:
        if node[0] != 'node':
            choices.append((node,))
        else:
            _, inputs, output, edges = node
            choices.append(tuple((name, edges) for name, op in PRIMITIVES.items()
                                 if (op.inputs, op.output) == (inputs, output)))
    for choice in product(*choices):
        built = []
        for value in choice:
            if value[0] in ('arg', 'lit'):
                built.append(value)
            elif value[0] == 'fixed':
                built.append(value[1])
            else:
                built.append((value[0], *(built[i] for i in value[1])))
        yield built[root]


def solve(observation, approve, *, factor=True, cached=None, macros=(), history=(), shape=None, budget=BUDGET):
    """Count constructed terms; independently prove every proposed matching root."""
    sig = observation.signature
    expected = tuple(y for _, y in observation.examples)
    evaluate = evaluator(observation, macros)
    banks = defaultdict(list)
    observed = {t: {} for t in WIDTH}
    guesses, counterexamples = [], []
    attempted = proofs = 0
    accepted = None
    sample_mismatch = None

    def candidate(kind, expr, values, level):
        nonlocal attempted, proofs, accepted, sample_mismatch
        attempted += 1
        if kind == sig.output:
            if values == expected:
                if expr not in guesses:
                    guesses.append(expr)
                    proofs += 1
                    proof, witness = approve(expr)
                    if proof:
                        accepted = expr
                    else:
                        counterexamples.append({'body': expr, 'witness': witness})
            elif sample_mismatch is None:
                for (point, want), got in zip(observation.examples, values):
                    if want != got:
                        sample_mismatch = {'body': expr, 'witness': (point, want, got)}
                        break
        if kind == 'w' and channels and accepted is None and attempted < budget and proofs < PROOFS:
            if values in channels:
                alternatives = goal_hits.setdefault(values, [])
                if expr not in alternatives and len(alternatives) < PROOFS:
                    alternatives.append(expr)
                    for low, high in product(*(goal_hits.get(y, ()) for y in channels)):
                        composite = ('pack', low, high)
                        if not available():
                            break
                        if composite not in assembled:
                            assembled.add(composite)
                            candidate('p', composite, expected, level + 1)
        if values not in observed[kind] and len(banks[kind, level]) < BANK:
            term = Term(expr, values, len(observed[kind]))
            observed[kind][values] = term
            banks[kind, level].append(term)

    channels = (tuple(y & 3 for y in expected), tuple(y >> 2 for y in expected)) if factor and sig.output == 'p' else ()
    goal_hits, assembled = {}, set()

    def available():
        return accepted is None and attempted < budget and proofs < PROOFS

    if cached is not None:
        candidate(sig.output, cached, evaluate(cached), 0)
    if shape is not None:
        for expr in hinted(shape):
            if not available():
                break
            candidate(sig.output, expr, evaluate(expr), 0)
    atoms = [(kind, ('arg', i)) for i, kind in enumerate(sig.inputs)]
    for i, kind in enumerate(sig.inputs):
        if kind == 'p':
            atoms.extend((('w', (name, ('arg', i))) for name in ('lo', 'hi')))
    atoms.extend((expr[1], expr) for expr in CONSTANTS)
    for kind, expr in atoms:
        if not available():
            break
        candidate(kind, expr, evaluate(expr), 0)

    ops = [(('call', m.key), m.signature.inputs, m.signature.output, macro_function(m), False)
           for m in macros]
    ordering = {op: i for i, op in enumerate(history)}
    primitives = sorted(PRIMITIVES, key=lambda op: ordering.get(op, len(history)))
    ops += [((name,), PRIMITIVES[name].inputs, PRIMITIVES[name].output,
             PRIMITIVES[name].apply, PRIMITIVES[name].unordered) for name in primitives]

    def terms(op, level):
        token, inputs, output, apply, unordered = op
        for parts in split(level - 1, len(inputs)):
            for args in product(*(banks[ty, cost] for ty, cost in zip(inputs, parts))):
                if unordered and args[0].rank > args[1].rank:
                    continue
                yield output, (*token, *(a.body for a in args)), tuple(map(apply, *(a.values for a in args)))

    for level in range(1, MAX_LEVEL + 1):
        if not available():
            break
        for kind, expr, values in round_robin(terms(op, level) for op in ops):
            candidate(kind, expr, values, level)
            if not available():
                break
    failure = None
    if accepted is None:
        failure = 'proof_budget' if proofs == PROOFS else 'construct_budget' if attempted == budget else 'exhausted'
    return {'body': accepted, 'failure': failure, 'attempts': attempted, 'proofs': proofs,
            'sample_witness': sample_mismatch,
            'exact_rejections': counterexamples, 'cache_hit': accepted is not None and accepted == cached,
            'inventory': tuple(m.key for m in macros), 'history': history}

