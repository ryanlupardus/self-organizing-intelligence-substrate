"""Project local measurements through fixed, paired workload and transfer schedules."""

from collections import Counter, OrderedDict
from dataclasses import replace
from math import floor
from random import Random

import exp006

from ..bounded_study import FRAME, stream
from ..mobility import (EXISTING, REMOTE, RUNTIME_BYTES, Artifact, Plan, local_cost, remote_cost, total)
from .physical import MODES, SYNTH, TRACE_LENGTH


ARMS = ('conventional', 'conventional-parity', *SYNTH, 'compile-on-cold')
HORIZONS = (12, 36, 72, 120)
ACQUISITION = ('observations', 'discovery', 'source_serialization', 'source_proof', 'lowering',
               'retention', 'serialization', 'leaf_serialization')


def artifact(name, row):
    wall, cpu = row['wall'], row['cpu']
    return Artifact(row['root'], name, row['root_wire'] + row['leaf_wire'], row['package_bytes'],
                    wall['destination_proof'] + wall.get('leaf_wire_decode', 0),
                    wall['activation'], wall['execution'] // TRACE_LENGTH, cpu['execution'] // TRACE_LENGTH,
                    admission_cpu=cpu['destination_proof'] + cpu.get('leaf_wire_decode', 0),
                    activation_cpu=cpu['activation'])


def keep(residents, item, limit):
    removed = 0
    if item.key in residents:
        residents.move_to_end(item.key)
        return removed
    while sum(residents.values()) + item.expanded > limit:
        residents.popitem(last=False)
        removed += 1
    residents[item.key] = item.expanded
    return removed


def source_cost(source, mode, field='wall'):
    return sum(source[field].get(name, 0) for name in ACQUISITION
               if mode != 'compile-on-cold' or name not in ('lowering', 'serialization'))


def episode_route(case, known, extra, residents, materialize):
    # The derivative competes for transfer and gains no assumed capability at the origin.
    fastest = min(known, key=lambda art: art.request)
    offers = [(Plan(REMOTE, fastest), remote_cost(case.work, case.link, fastest))]
    for item in (*known, *extra):
        if item.expanded > case.resources.storage or item.working + RUNTIME_BYTES > case.resources.memory:
            continue
        plan = Plan(EXISTING, item, item.key in residents)
        cost = local_cost(case.work, case.link, case.resources, plan)
        if not plan.cached and item.kind == 'compiled' and materialize:
            cost['management'] = materialize
        offers.append((plan, cost))
    return min(offers, key=lambda pair: total(pair[1]))


def lifecycle_block(block, scale):
    seed = block['seed']
    rnd = Random(seed ^ 0xBB701)
    profiles = {tuple(row['task']): row for row in block['rows']}
    catalogue = sorted(profiles)
    useful = tuple(stream(seed ^ 0xFF91, HORIZONS[-1]))
    states = {arm: (set(), OrderedDict()) for arm in ARMS}
    stored = {arm: 0 for arm in ARMS}
    curriculum = sum(block['training_wall'].values())
    results = []
    for i, schedule in enumerate(useful):
        # A common stream with a rotating hot set. Contracts have verified, matched
        # physical timings, and the original bandwidth and route resources shift.
        hot = catalogue[(i // 10 + i % 3) % len(catalogue)]
        task = rnd.choice(catalogue) if rnd.randrange(4) == 0 else hot
        measured = profiles[task]
        sample = measured['arms']
        in_bytes, out_bytes = FRAME[task[0]]
        case = replace(schedule, task=task, work=replace(schedule.work, requests=scale * schedule.work.requests,
                                                        input_bytes=in_bytes, output_bytes=out_bytes))
        known = [artifact(mode, sample[mode]) for mode in ('indexed', 'native')]
        results.append({'task': task, 'requests': case.work.requests, 'context': case.context,
                        'restart': case.reboot, 'arms': {}})
        for arm in ARMS:
            acquired, resident = states[arm]
            invalidated = len(resident) if case.reboot else 0
            if invalidated:
                resident.clear()
            mode = 'compiled' if arm == 'compile-on-cold' else arm
            extra = [artifact(mode, sample[mode])] if mode in SYNTH else []
            acquired_extra = bool(extra)
            offerings = known
            if arm == 'conventional-parity':
                offerings = [*known, replace(artifact('compiled', sample['compiled']), key=measured['known_factor'])]
            cost, cpu, cold = 0, 0, False
            if acquired_extra:
                cost += sample[mode]['wall']['lookup']
                cpu += sample[mode]['cpu']['lookup']
                if task not in acquired:
                    cold = True
                    cost += source_cost(sample[mode], arm)
                    cpu += source_cost(sample[mode], arm, 'cpu')
                    if not acquired:
                        stored[arm] += block['curriculum_bytes']
                    if arm == 'compile-on-cold':
                        stored[arm] += sample['factor']['artifact_bytes'] + sample['factor']['source_proof_bytes']
                    else:
                        stored[arm] += sample[mode]['artifact_bytes'] + sample[mode]['source_proof_bytes']
                    acquired.add(task)
            price = (lambda field: sum(sample['compiled'][field][phase] for phase in ('lowering', 'serialization')))
            plan, ledger = episode_route(case, offerings, extra, resident,
                                         price('wall') if arm == 'compile-on-cold' else 0)
            ledger['discovery'] = cost + (curriculum if i == 0 and acquired_extra else 0)
            ledger['acquisition_cpu'] = cpu + (sum(block['training_cpu'].values()) if i == 0 and acquired_extra else 0)
            if ledger.get('management'):
                ledger['acquisition_cpu'] += price('cpu')
            evicted = (keep(resident, plan.artifact, case.resources.storage) if plan.strategy == EXISTING else 0)
            results[-1]['arms'][arm] = {'ledger': ledger, 'total': total(ledger), 'source_cold': cold,
                                       'source_bytes': stored[arm], 'destination_bytes': sum(resident.values()),
                                       'invalidated': invalidated, 'evicted': evicted,
                                       'route': (plan.strategy, plan.artifact.kind, plan.cached)}
    return results


def crossover(left, right):
    margin = 0
    trajectory = []
    for a, b in zip(left, right, strict=True):
        margin += a - b
        trajectory.append(margin)
    if trajectory[-1] >= 0:
        return None
    return 2 + max((i for i, value in enumerate(trajectory) if value >= 0), default=-1)


def break_even(credit, slope):
    """First count with strict positive savings in a constant-rate comparison."""
    return 0 if credit > 0 else (floor(-credit / slope) + 1 if slope > 0 else None)


def derive(blocks):
    runs, summary, thresholds = {}, {}, []
    for scale in (1, 32):
        sets = [lifecycle_block(b, scale) for b in blocks]
        runs[str(scale)] = sets
        summary[str(scale)] = {'prefixes': {}, 'crossover': {}}
        for horizon in HORIZONS:
            detail = {arm: [] for arm in ARMS}
            for trace in sets:
                for arm in ARMS:
                    cells = [r['arms'][arm] for r in trace[:horizon]]
                    accumulator = Counter()
                    for c in cells:
                        accumulator.update(c['ledger'])
                    detail[arm].append({'total': sum(c['total'] for c in cells), 'phases': dict(accumulator),
                                        'source_bytes': cells[-1]['source_bytes'],
                                        'peak_destination_bytes': max(c['destination_bytes'] for c in cells),
                                        'invalidations': sum(c['invalidated'] for c in cells),
                                        'evictions': sum(c['evicted'] for c in cells),
                                        'compiled_routes': sum(c['route'][1] == 'compiled' for c in cells)})
            summary[str(scale)]['prefixes'][str(horizon)] = {
                'details': detail, 'requests': [sum(r['requests'] for r in trace[:horizon]) for trace in sets],
                'effects': {f'{a}/{b}': exp006.paired([c['total'] for c in detail[a]], [c['total'] for c in detail[b]])
                            for a, b in (('factor', 'linked'), ('compiled', 'linked'), ('compiled', 'factor'),
                                         ('compiled', 'conventional'), ('compiled', 'conventional-parity'),
                                         ('conventional-parity', 'conventional'), ('factor', 'conventional'),
                                         ('compile-on-cold', 'compiled'))}}
        for a, b in (('factor', 'linked'), ('compiled', 'conventional'), ('compiled', 'conventional-parity'),
                     ('compiled', 'linked')):
            summary[str(scale)]['crossover'][f'{a}/{b}'] = [crossover(
                [r['arms'][a]['total'] for r in trace], [r['arms'][b]['total'] for r in trace]) for trace in sets]
    # Fixed destination, cold start for each arm. The conventional selector in the
    # episode ledger can also remain at origin, so these thresholds are sensitivity only.
    for retained in blocks:
        for row in retained['rows']:
            for other in ('indexed', 'native', 'factor'):
                a, b = (artifact(k, row['arms'][k]) for k in ('compiled', other))
                fixed_a = source_cost(row['arms']['compiled'], 'compiled') + a.admission + a.activation
                fixed_b = (source_cost(row['arms'][other], other) if other in SYNTH else 0) + b.admission + b.activation
                slope = b.request - a.request
                for bw in (6_000, 260_000, 20_000_000):
                    credit = fixed_b - fixed_a + (b.wire - a.wire) * 10**9 // bw
                    thresholds.append({'seed': retained['seed'], 'task': row['task'], 'versus': other,
                                       'bytes_per_second': bw, 'cold_credit_ns': credit, 'per_request_saving_ns': slope,
                                       'first_saving_request_count': break_even(credit, slope),
                                       'last_saving_request_count': max(0, (credit - 1) // -slope)
                                       if credit > 0 and slope < 0 else None})
    return {'streams': runs, 'summary': summary, 'cold_thresholds': thresholds}
