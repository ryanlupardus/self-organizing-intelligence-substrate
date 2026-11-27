"""Bounded typed context enumeration with explicit public information boundaries."""

from dataclasses import dataclass
from itertools import product

from .. import bounded_ir as ir
from ..bounded_contracts import Authority, Contract, Leaf, behavioral_digest
from ..bounded_search import A, B, C, BUDGET, Problem, proposals, search
from ..computation import require
from ..lifecycle import Cost
from ..machine import canonical_json, digest


LEVELS = ('sketch', 'partial', 'behavior')
POLICIES = ('fresh', 'complete', 'structural', 'combined')
PROOFS = 3
EXAMPLES = 24
CURRICULUM = ('clip', 'distance')
CONTEXTS = {
    (('vec4', 'u2', 'bit'), 'vec4'): 'scan',
    (('u4', 'u4', 'bit'), 'u4'): 'record',
    (('graph', 'set', 'bit'), 'set'): 'graph',
}


@dataclass(frozen=True)
class Observations:
    signature: tuple
    examples: tuple
    permitted_layouts: tuple


def observe(contract, level, seed):
    require(level in LEVELS, 'Unknown sketch setting')
    layouts = tuple(i for i in range(4) if level == 'behavior' or
                    (i % 2 == contract.layout % 2 if level == 'partial' else i == contract.layout))
    return Observations(contract.signature, contract.examples(seed)[:EXAMPLES], layouts)


def generate(public, cached, inventory, prior):
    context = CONTEXTS[public.signature]
    if cached is not None:
        yield cached
    if context == 'graph':
        yield from (('graph', mode, depth, A, B, C) for depth in public.permitted_layouts
                    for mode in ('edges', 'rows'))
        return
    # Reuse only the prior scalar enumeration. Every admissible root layout competes
    # for the same budget. The new generator receives no evaluator contract identifier.
    component_problem = Problem('', 'numeric', 0, ())
    policy = 'structural' if inventory else 'classical'
    for scalar, _ in proposals(component_problem, policy, inventory, prior):
        for layout in public.permitted_layouts:
            yield (context, layout, scalar, A, B, C)


def evaluate(public, body, deps):
    form = ir.read(ir.component(body))['body']
    inputs, output = public.signature
    ty, compiled = ir.Compiler(deps).build(form, inputs)
    require(ty == output, 'Search proposed an incompatible result')
    for point, expected in public.examples:
        actual = compiled(point)
        if actual != expected:
            return point, expected, actual
    return None


def learn_inventory():
    timer = Cost()
    authority = Authority()
    data = {}
    for rule in CURRICULUM:
        contract = Contract('numeric', 0, rule)
        examples = timer.measure('observations', contract.examples, 0)
        problem = Problem(contract.key, 'numeric', 0, examples)
        hits, _ = timer.measure('curriculum_search', search, problem, 'classical', {})
        body, _ = hits[0]
        leaf = Leaf(ir.component(body), bytes(y for _, y in examples))
        key = digest(leaf.blob)
        proof, _ = timer.measure('curriculum_proof', authority.leaf, key, leaf)
        timer.measure('curriculum_retention', data.__setitem__, key, leaf)
        require(proof['artifact'] == key, 'Curriculum leaf proof changed')
    return data, timer


class Solver:
    def __init__(self, policy, curriculum):
        self.policy = policy
        self.inventory = dict(curriculum) if policy in ('structural', 'combined') else {}
        self.evaluators = {key: ir.scalar(leaf.blob) for key, leaf in self.inventory.items()}
        self.roots = {}
        self.prior = None

    def solve(self, public, token, check, timer):
        cached = timer.measure('lookup', self.roots.get, token)
        iterator = generate(public, cached, self.inventory, self.prior)
        seen, refutations, rejections = set(), [], []
        accepted = None
        attempted = checked = 0
        for _ in range(BUDGET):
            body = timer.measure('enumeration', next, iterator, None)
            if body is None:
                break
            attempted += 1
            if body in seen:
                continue
            seen.add(body)
            witness = timer.measure('example_evaluation', evaluate, public, body, self.evaluators)
            if witness is not None:
                if len(refutations) < 3:
                    refutations.append((body, witness))
                continue
            checked += 1
            result, mismatch = check(body, self.inventory)
            if result:
                accepted = body
                break
            rejections.append((body, mismatch))
            if checked == PROOFS:
                break
        if accepted and self.policy in ('complete', 'combined'):
            timer.measure('complete_retention', self.retain, token, accepted)
        if accepted and self.policy == 'combined' and accepted[0] in ('scan', 'record'):
            used = accepted[2][0]
            if used == 'ref':
                used = ir.read(self.inventory[accepted[2][1]].blob)['body'][0]
            self.prior = used
        return {'body': accepted, 'attempts': attempted, 'unique': len(seen), 'proofs': checked,
                'counterexamples': refutations, 'exact_rejections': rejections,
                'complete_hit': cached is not None and accepted == cached,
                'linked': bool(accepted and accepted[0] in ('scan', 'record') and accepted[2][0] == 'ref')}

    def retain(self, token, body):
        if len(self.roots) == 32 and token not in self.roots:
            del self.roots[next(iter(self.roots))]
        self.roots[token] = body


def catalogue(pilot=False):
    if pilot:
        rows = (('stream', 2, 'max'), ('record', 2, 'max'), ('graph', 0, 'reach'))
    else:
        rows = (*((f, i, r) for f, i, r in product(('stream', 'record'), range(4),
                                                  ('clip', 'distance', 'wrap', 'product', 'xor'))),
                *(('graph', i, 'reach') for i in (1, 2, 3)))
    return tuple(Contract(*row) for row in rows)


def split():
    signatures = {name: [behavioral_digest(c) for c in contracts] for name, contracts in (
        ('curriculum', [Contract('numeric', 0, rule) for rule in CURRICULUM]),
        ('development', catalogue(True)), ('evaluation', catalogue()))}
    union = {key for group in signatures.values() for key in group}
    require(len(union) == sum(map(len, signatures.values())), 'Duplicate behavioral boundary')
    return signatures
