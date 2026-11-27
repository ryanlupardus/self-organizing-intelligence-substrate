"""Sketch ablation with fixed example, proposal and exact-check budgets."""

from collections import Counter
from itertools import product
from random import Random

import exp006

from ..bounded_contracts import Mismatch
from ..bounded_ir import Program
from ..computation import require
from ..lifecycle import Cost
from ..machine import canonical_json, digest
from .discovery import LEVELS, POLICIES, Solver, catalogue, learn_inventory, observe
from .verification import FactorAuthority, FactorProof


def run(seed, pilot=False):
    rng = Random(seed ^ 0xD0207)
    initial = list(catalogue(pilot))
    rng.shuffle(initial)
    tasks = initial + rng.choices(initial, k=3 if pilot else 53)
    curriculum, training = learn_inventory()
    arms = list(product(LEVELS, POLICIES))
    solvers = {(level, policy): Solver(policy, curriculum) for level, policy in arms}
    authorities = {(level, policy): FactorAuthority() for level, policy in arms}
    rows = []
    seen = set()
    for i, contract in enumerate(tasks):
        sample_seed = rng.randrange(2**32)
        opaque = digest(canonical_json((seed ^ 0x04A1, initial.index(contract))))
        rng.shuffle(arms)
        result = {'task': contract.identifier, 'first': contract not in seen, 'example_seed': sample_seed,
                  'order': [f'{a}/{b}' for a, b in arms], 'arms': {}}
        for level, policy in arms:
            timer = Cost()
            public = timer.measure('observations', observe, contract, level, sample_seed)
            internal = Cost()

            def check(body, dependencies):
                blob = timer.measure('root_serialization', Program(contract.key, body).serialize)
                try:
                    proof = timer.measure('independent_proof', authorities[level, policy].prove, contract,
                                          blob, dependencies.__getitem__, internal)
                except Mismatch as exc:
                    return False, (exc.point, exc.expected, exc.actual)
                if isinstance(proof, FactorProof):
                    accepted.append(proof.evidence())
                else:
                    accepted.append(proof)
                return True, None

            accepted = []
            row = solvers[level, policy].solve(public, opaque, check, timer)
            require(len(accepted) == int(row['body'] is not None), 'Admission and discovery differ')
            result['arms'][f'{level}/{policy}'] = {**row, 'admission': accepted[0] if accepted else None,
                                                   'wall': timer.wall, 'cpu': timer.cpu}
        seen.add(contract)
        rows.append(result)
    return {'seed': seed, 'rows': rows, 'training_wall': training.wall, 'training_cpu': training.cpu}


def semantic(block):
    return {'seed': block['seed'], 'rows': [{**r, 'arms': {
        k: {x: v for x, v in row.items() if x not in ('wall', 'cpu')} for k, row in r['arms'].items()}}
                                            for r in block['rows']]}


def summarize(blocks):
    def in_cohort(row, cohort):
        if cohort == 'all':
            return True
        if cohort in ('first', 'repeat'):
            return row['first'] == (cohort == 'first')
        target = row['task'][2] in ('clip', 'distance')
        return row['first'] and target == (cohort == 'first-target')

    result = {}
    for cohort in ('all', 'first', 'first-target', 'first-other', 'repeat'):
        groups = [[r for r in b['rows'] if in_cohort(r, cohort)] for b in blocks]
        result[cohort] = {}
        for level in LEVELS:
            details = {}
            for arm in POLICIES:
                key = f'{level}/{arm}'
                sums = []
                for block, rows in zip(blocks, groups, strict=True):
                    phases = Counter()
                    for row in rows:
                        phases.update(row['arms'][key]['wall'])
                    runs = [r['arms'][key] for r in rows]
                    training = sum(block['training_wall'].values()) if arm in ('structural', 'combined') else 0
                    sums.append({'cases': len(rows), 'solved': sum(r['body'] is not None for r in runs),
                                 'linked': sum(r['linked'] for r in runs), 'attempts': sum(r['attempts'] for r in runs),
                                 'complete_hits': sum(r['complete_hit'] for r in runs),
                                 'exact_rejections': sum(len(r['exact_rejections']) for r in runs),
                                 'phases_ns': dict(phases), 'wall_ns': sum(phases.values()),
                                 'wall_with_curriculum_ns': sum(phases.values()) + training})
                details[arm] = sums
            result[cohort][level] = {'details': details, 'effects': {
                f'{a}/{b}': {k: exp006.paired([r[k] for r in details[a]], [r[k] for r in details[b]])
                            for k in ('solved', 'attempts', 'wall_with_curriculum_ns')}
                for a, b in (('structural', 'fresh'), ('complete', 'fresh'), ('combined', 'complete'))}}
    return result
