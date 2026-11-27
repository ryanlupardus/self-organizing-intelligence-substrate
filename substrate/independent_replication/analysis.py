"""Deterministic summaries of acquisition, service and paired ablations."""

from collections import Counter
from statistics import median

import exp006
from substrate.structure_discovery import study as original

from .study import ARMS, STRUCTURAL


def arm_cells(rows):
    entries = {arm: [r['arms'][arm] for r in rows] for arm in ARMS[1:]}
    result = {'conventional': {'solved': len(rows), 'cases': len(rows)}}
    for arm, cells in entries.items():
        wall, cpu = Counter(), Counter()
        for row in cells:
            wall.update(row['wall'])
            cpu.update(row['cpu'])
        good = [row for row in cells if row['proof']]
        result[arm] = {'solved': len(good), 'cases': len(cells), 'constructions': sum(r['attempts'] for r in cells),
                       'exact_queries': sum(r['proofs'] for r in cells), 'linked': sum(bool(r['proof']['dependencies'])
                                                                                    for r in good),
                       'complete_hits': sum(r['reused_root_proof'] for r in cells),
                       'root_bytes_median': median([r['artifact_bytes'] for r in good]) if good else None,
                       'retention_events': sum(bool(r['retention']) for r in cells),
                       'max_retained_bytes': max(r['library_bytes'] for r in cells),
                       'wall_ns': sum(wall.values()), 'phases_wall_ns': wall, 'phases_cpu_ns': cpu,
                       'failure_types': Counter(r['failure'] for r in cells if r['failure'])}
    return result


def ablations(blocks):
    effects = []
    for block in blocks:
        for row in block['rows']:
            if not row['first']:
                continue
            base = row['arms']
            for arm in STRUCTURAL:
                main = base[arm]
                for variant, alternate in row['ablations'][arm].items():
                    effects.append({'seed': block['seed'], 'task': row['task'], 'family': row['family'], 'arm': arm,
                                    'variant': variant, 'solved': bool(main['proof']),
                                    'solved_after': alternate['body'] is not None, 'constructions': main['attempts'],
                                    'constructions_after': alternate['attempts'],
                                    'dependencies': main['proof']['dependencies'] if main['proof'] else []})
            old = row['ablations']['frozen_historical_only']
            effects.append({'seed': block['seed'], 'task': row['task'], 'family': row['family'], 'arm': 'blind',
                            'variant': 'add_only_historical', 'solved': bool(base['blind']['proof']),
                            'solved_after': old['body'] is not None, 'constructions': base['blind']['attempts'],
                            'constructions_after': old['attempts']})
    return effects


def discovery(blocks):
    first = [r for b in blocks for r in b['rows'] if r['first']]
    first_seed = {b['seed']: arm_cells([r for r in b['rows'] if r['first']]) for b in blocks}
    all_rows = [r for b in blocks for r in b['rows']]
    tasks = {name: arm_cells([r for r in first if r['task'] == name]) for name in sorted({r['task'] for r in first})}
    families = {name: arm_cells([r for r in first if r['family'] == name]) for name in
                sorted({r['family'] for r in first})}
    effects = {}
    for arm, control in (('structural', 'complete'), ('structural', 'blind'), ('structural', 'monolithic'),
                         ('combined', 'complete'), ('combined', 'structural'), ('blind', 'monolithic')):
        def differences(by):
            return exp006.intervals([100 * (r[arm]['solved'] - r[control]['solved']) / r[arm]['cases']
                                     for r in by.values()])

        effects[f'{arm}/{control}'] = {'seed_resample_percentage_points': differences(first_seed),
                                      'contract_resample_percentage_points': differences(tasks),
                                      'first_wall': exp006.paired([r[arm]['wall_ns'] for r in first_seed.values()],
                                                                  [r[control]['wall_ns'] for r in first_seed.values()]),
                                      'first_constructions': exp006.paired(
                                          [r[arm]['constructions'] for r in first_seed.values()],
                                          [r[control]['constructions'] for r in first_seed.values()]),
                                      'new': [{'task': r['task'], 'sample_seed': r['sample_seed']} for r in first
                                              if r['arms'][arm]['proof'] and not r['arms'][control]['proof']],
                                      'lost': [{'task': r['task'], 'sample_seed': r['sample_seed']} for r in first
                                               if r['arms'][control]['proof'] and not r['arms'][arm]['proof']]}
    return {'first': arm_cells(first), 'full': arm_cells(all_rows), 'first_by_family': families,
            'first_by_task': tasks, 'first_by_seed': first_seed, 'effects': effects,
            'ablations': ablations(blocks)}


def ledger(block, scale, network):
    service = original.amortize(block, scale, network)
    for cell, episode in zip(service, block['rows'], strict=True):
        for arm, values in cell['arms'].items():
            setup = sum(block['setup'].get(arm, {}).get('wall', {}).values())
            one_time = setup if not episode['episode'] else 0
            values['startup_admission_ns'] = one_time
            values['acquisition_ns'] += one_time
            values['total_ns'] += one_time
            values['local_ns'] += one_time
            values['cumulative_ns'] += setup
    return service


def economics(blocks, horizons):
    pairs = (('structural', 'complete'), ('structural', 'blind'), ('structural', 'monolithic'),
             ('combined', 'structural'), ('combined', 'complete'), ('combined', 'conventional'),
             ('complete', 'conventional'), ('structural', 'conventional'))
    profiles = {}
    for scale in (1, 32):
        for network in (False, True):
            streams = [ledger(b, scale, network) for b in blocks]
            prefixes = {}
            for horizon in horizons:
                detail = {arm: [s[horizon - 1]['arms'][arm]['cumulative_ns'] for s in streams] for arm in ARMS}
                prefixes[str(horizon)] = {'effects': {f'{a}/{b}': exp006.paired(detail[a], detail[b]) for a, b in pairs},
                                          'total_ns': detail, 'requests': [sum(r['work'] for r in s[:horizon])
                                                                           for s in streams],
                                          'shared_network_ns': [sum(r['shared']['network_ns'] for r in s[:horizon])
                                                                for s in streams],
                                          'shared_transfer_bytes': [sum(r['shared']['transfer_bytes'] for r in
                                                                        s[:horizon]) for s in streams]}
            profiles[f'{scale}x-{"modeled-link" if network else "local"}'] = {'prefixes': prefixes, 'streams': streams}
    return profiles
