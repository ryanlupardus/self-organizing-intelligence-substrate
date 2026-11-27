"""Matched episodes, service calibration, cost ledgers and exact audit hooks."""

from collections import Counter
from random import Random
from statistics import median
from time import perf_counter_ns, process_time_ns

import exp006
from . import authority, language, learning, search, tasks
from ..computation import require
from ..lifecycle import Cost, Demand, accounted
from ..machine import canonical_json, digest
from ..measurement_host import memory


ARMS = ('conventional', 'monolithic', 'supplied', 'blind', 'complete', 'structural', 'combined')
STRUCTURAL = ('structural', 'combined')
SEEDS = (3011, 3023, 3037, 3041, 3053, 3067, 3079, 3089)
HORIZONS = (12, 36, 72, 120)
SERVICE_TRACE = 2048
ACQUISITION = ('observations', 'sketch', 'lookup', 'enumeration', 'serialization', 'root_proof',
               'reuse_binding', 'compilation', 'compiled_proof', 'complete_retention',
               'extraction_and_leaf_proof', 'structural_retention', 'history_retention')


def plan(seed, pilot=False):
    rng = Random(seed ^ 0x120C)
    initial = list(tasks.development() if pilot else tasks.held_out())
    rng.shuffle(initial)
    total = 8 if pilot else HORIZONS[-1]
    episodes = list(tasks.teaching())
    episodes.extend(initial)
    for i in range(len(episodes), total):
        families = ('event', 'record', 'transform') if i < 36 else (
            ('arithmetic', 'workflow') if i < 72 else ('workflow', 'record', 'event'))
        frequent = [t for t in initial if t.family in families] or initial
        episodes.append(rng.choice(frequent if rng.randrange(5) else initial))
    seen = set()
    for i, task in enumerate(episodes):
        arms = list(ARMS)
        rng.shuffle(arms)
        demand = rng.choice((8, 32, 128, 512, 2048))
        yield {'episode': i, 'task': task.name, 'family': task.family,
               'teaching': i < len(tasks.teaching()), 'first': task.name not in seen,
               'sample_seed': rng.randrange(2**32), 'requests': demand, 'order': arms,
               'restart': rng.randrange(8) == 0, 'bandwidth': rng.choice((6000, 260_000, 20_000_000)),
               'rtt_ns': rng.choice((200_000, 2_000_000, 30_000_000)),
               'cache_bytes': rng.choice((256, 512, 1536))}, task
        seen.add(task.name)


def guarded_native(task):
    limits = tuple(1 << language.WIDTH[t] for t in task.signature.inputs)
    reference = task.reference

    def execute(values):
        require(type(values) is tuple and len(values) == len(limits), 'Wrong native request shape')
        for value, bound in zip(values, limits):
            require(type(value) is int and 0 <= value < bound, 'Wrong native request value')
        return reference(*values)

    return execute


def service(task, seed, store):
    """Same checked backend and traces for conventional and synthesized byte-identical tables."""
    rng = Random(seed ^ int(task.key()[:8], 16))
    sig, key, expected = task.signature, task.key(), task.truth()
    timer, checker = Cost(), authority.Authority()
    conventional = language.artifact(sig, task.conventional, key)
    proof, mismatch = timer.measure('conventional_ir_proof', checker.root, sig, conventional, expected)
    require(proof and mismatch is None, 'Conventional and reference programs disagree')
    points = tuple(sig.points())

    def direct():
        return language.parity_blob(sig, key, bytes(task.reference(*p) for p in points))

    blob = timer.measure('conventional_table_emit', direct)
    timer.measure('conventional_table_proof', checker.derivative, sig, key, blob, expected)
    store(conventional)
    compiled_key = store(blob)
    trace = tuple(rng.choices(points, k=SERVICE_TRACE))
    want = bytes(task.reference(*p) for p in trace)
    activation = []
    for _ in range(24):
        stamp = perf_counter_ns()
        table = language.activate(sig, key, blob)
        activation.append(perf_counter_ns() - stamp)
    destination = []
    for _ in range(5):
        stamp = perf_counter_ns()
        checker.derivative(sig, key, blob, expected)
        destination.append(perf_counter_ns() - stamp)
    kernels = {'table': table, 'native': guarded_native(task)}
    runs = {mode: {'wall': [], 'cpu': []} for mode in kernels}
    for _ in range(3):
        modes = list(kernels)
        rng.shuffle(modes)
        for mode in modes:
            call = kernels[mode]
            now, cpu = perf_counter_ns(), process_time_ns()
            got = bytes(map(call, trace))
            runs[mode]['cpu'].append(process_time_ns() - cpu)
            runs[mode]['wall'].append(perf_counter_ns() - now)
            require(got == want, 'Warm service diverged')
    return {'proof': proof, 'compiled': compiled_key, 'bytes': len(blob), 'wire_bytes': len(blob) + 32,
            'request_bytes': 16 + (sum(language.WIDTH[t] for t in sig.inputs) + 7) // 8,
            'response_bytes': 17, 'trace': digest(canonical_json(trace)), 'trace_requests': len(trace),
            'execution': runs, 'activation_ns': int(median(activation)),
            'destination_proof_ns': int(median(destination)), 'source_wall': timer.wall, 'source_cpu': timer.cpu}


def acquisition(task, truth, key, public, arm, library, checker, store, timer):
    sig = task.signature
    cached = timer.measure('lookup', library.complete.get, key) if arm == 'complete' else None
    macros = timer.measure('lookup', library.macros) if arm in STRUCTURAL else ()
    accepted = None
    accepted_blob = None
    cached_proof = False

    def approve(expr):
        nonlocal accepted, accepted_blob, cached_proof
        blob = timer.measure('serialization', language.artifact, sig, expr, key)
        if cached is not None and timer.measure('reuse_binding', matches, cached, blob, key):
            proof, mismatch, cached_proof = cached['proof'], None, True
        else:
            proof, mismatch = timer.measure('root_proof', checker.root, sig, blob, truth)
        if proof:
            accepted, accepted_blob = proof, blob
        return proof, mismatch

    shape = timer.measure('sketch', task.sketch) if arm == 'supplied' else None
    outer = ('serialization', 'root_proof', 'reuse_binding')
    before = {part: sum(getattr(timer, part).get(k, 0) for k in outer) for part in ('wall', 'cpu')}
    row = timer.measure('enumeration', synthesize, public, approve, arm, cached, macros, library.recent_ops, shape)
    for part in before:
        elapsed = getattr(timer, part)
        elapsed['enumeration'] = max(0, elapsed['enumeration'] - sum(elapsed.get(k, 0) for k in outer) + before[part])
    expr = row['body']
    evidence = None
    if expr is not None:
        require(accepted is not None and store(accepted_blob) == accepted['artifact'], 'Root store mismatch')
        if cached_proof:
            compact = cached['compiled']
        else:
            compact = timer.measure('compilation', authority.compile_table, sig, key, expr, checker.leaves)
            timer.measure('compiled_proof', checker.derivative, sig, key, compact, truth)
        row['compiled'] = store(compact)
        if arm == 'complete' and not cached_proof:
            entry = {'root': accepted_blob, 'body': expr, 'proof': accepted, 'compiled': compact}
            timer.measure('complete_retention', library.complete_keep, key, entry)
        if arm in STRUCTURAL and row['attempts'] >= 120:
            leaf = timer.measure('extraction_and_leaf_proof', learning.extract, sig, expr, accepted,
                                 checker, tuple(library.components.values()))
            if leaf is not None:
                certificate, evidence = leaf
                require(store(certificate.blob) == certificate.key, 'Component store mismatch')
                evidence['evicted'] = timer.measure('structural_retention', library.keep, certificate, checker)
        if arm == 'combined':
            timer.measure('history_retention', library.update_order, expr)
    return {**row, 'proof': accepted, 'artifact_bytes': len(accepted_blob or b''), 'retention': evidence,
            'library_bytes': library.sizes(), 'components': len(library.components),
            'reused_root_proof': cached_proof, 'wall': timer.wall, 'cpu': timer.cpu}


def matches(cached, blob, key):
    return blob == cached['root'] and digest(blob) == cached['proof']['artifact'] and key == cached['proof']['contract']


def synthesize(public, approve, arm, cached, macros, recent, shape):
    return search.solve(public, approve, factor=arm != 'monolithic', cached=cached['body'] if cached else None,
                        macros=macros, history=recent, shape=shape)


def run(seed, store, pilot=False, timing=True):
    libraries = {name: learning.Library() for name in ARMS[1:]}
    checkers = {name: authority.Authority() for name in ARMS[1:]}
    rows, physical, references = [], {}, {}
    start = memory()
    for meta, task in plan(seed, pilot):
        if task.name not in physical:
            physical[task.name] = service(task, seed, store) if timing else {}
            truth = task.truth()
            references[task.name] = (truth, language.contract_key(task.signature, truth))
        truth, key = references[task.name]
        arms = {}
        for arm in meta['order']:
            if arm == 'conventional':
                continue
            timer = Cost()
            public = timer.measure('observations', task.observe, meta['sample_seed'])
            arms[arm] = acquisition(task, truth, key, public, arm, libraries[arm], checkers[arm], store, timer)
        if timing:
            for row in arms.values():
                if row['proof']:
                    require(row['compiled'] == physical[task.name]['compiled'], 'Compiler parity violation')
        rows.append({**meta, 'arms': arms})
    return {'seed': seed, 'rows': rows, 'physical': physical, 'process_start': start, 'process_end': memory()}


def semantic(block):
    return [{**row, 'arms': {arm: {k: v for k, v in item.items() if k not in ('wall', 'cpu')}
                             for arm, item in row['arms'].items()}} for row in block['rows']]


def amortize(block, scale, network):
    """Verified work is identical. Search failures fall back to the standing portfolio."""
    ledger, resident, previous = [], {}, {}
    for episode in block['rows']:
        name = episode['task']
        measures = block['physical'][name]
        demand = episode['requests'] * scale
        if episode['restart']:
            resident.clear()
        all_bytes = sum(item for item in resident.values())
        while all_bytes > episode['cache_bytes']:
            _, size = evict(resident)
            all_bytes -= size
        copies = int(name not in resident and network)
        cold = int(name not in resident)
        starts = cold
        bandwidth = episode['bandwidth']
        rtt = episode['rtt_ns'] if network else 0
        fixed = (measures['activation_ns'] + measures['destination_proof_ns']) if cold else 0
        table_rate, native_rate = (int(median(measures['execution'][k]['wall']) / SERVICE_TRACE)
                                   for k in ('table', 'native'))
        table = accounted(0, measures['wire_bytes'], fixed, table_rate,
                          Demand(demand, starts, copies, bandwidth, rtt, episode['cache_bytes'], 0))
        native = accounted(0, measures['request_bytes'] + measures['response_bytes'], 0, native_rate,
                           Demand(demand, 0, demand if network else 0, bandwidth, rtt, 0, 0))
        choice, shared = ('table', table) if table['total_ns'] <= native['total_ns'] else ('native', native)
        if choice == 'table':
            resident.pop(name, None)
            resident[name] = measures['wire_bytes']
            while sum(resident.values()) > episode['cache_bytes']:
                evict(resident)
        row = {'episode': episode['episode'], 'task': name, 'work': demand, 'route': choice,
               'shared': shared, 'resident_bytes': sum(resident.values()), 'arms': {}}
        for arm in ARMS:
            prior = previous.get(arm, 0)
            observed = episode['arms'].get(arm, {})
            acquisition_ns = sum(observed.get('wall', {}).get(k, 0) for k in ACQUISITION)
            cost_ns = shared['total_ns'] + acquisition_ns
            row['arms'][arm] = {'total_ns': cost_ns, 'acquisition_ns': acquisition_ns,
                                'local_ns': shared['activation_ns'] + shared['execution_ns'] + acquisition_ns,
                                'cumulative_ns': prior + cost_ns}
            previous[arm] = prior + cost_ns
        ledger.append(row)
    return ledger


def evict(cache):
    key = next(iter(cache))
    return key, cache.pop(key)


def summary(blocks):
    summary = {}
    for cohort in ('first', 'held-out', 'teaching', 'all', 'ambiguous', *(t for t in
                   ('event', 'record', 'transform', 'arithmetic', 'workflow'))):
        ambiguous = {t.name for t in tasks.held_out() if t.ambiguous}

        def select(row):
            if cohort == 'first':
                return row['first'] and not row['teaching']
            if cohort == 'held-out':
                return not row['teaching']
            if cohort == 'teaching':
                return row['teaching']
            if cohort == 'ambiguous':
                return row['first'] and row['task'] in ambiguous
            return cohort == 'all' or row['family'] == cohort and row['first']

        cells = {name: [] for name in ARMS}
        for block in blocks:
            cases = [r for r in block['rows'] if select(r)]
            for arm in ARMS:
                rows = [r['arms'][arm] for r in cases if arm in r['arms']]
                phases, cpu = Counter(), Counter()
                for row in rows:
                    phases.update(row['wall'])
                    cpu.update(row['cpu'])
                cells[arm].append({'cases': len(cases), 'solved': sum(r['proof'] is not None for r in rows)
                                   if arm != 'conventional' else len(cases),
                                   'attempts': sum(r['attempts'] for r in rows), 'exact_queries': sum(r['proofs'] for r in rows),
                                   'refuted': sum(len(r['exact_rejections']) for r in rows),
                                   'cache_hits': sum(r['cache_hit'] for r in rows),
                                   'linked': sum(bool(r['proof'] and r['proof']['dependencies']) for r in rows),
                                   'retained': sum(r['retention'] is not None for r in rows),
                                   'median_root_bytes': median([r['artifact_bytes'] for r in rows
                                                                if r['artifact_bytes']] or [0]),
                                   'max_library_bytes': max([r['library_bytes'] for r in rows] or [0]),
                                   'wall': dict(phases), 'cpu': dict(cpu), 'acquisition_ns': sum(phases.values())})
        summary[cohort] = cells
    return summary


def economics(blocks):
    profiles = {}
    for scale, network in ((1, False), (1, True), (32, False), (32, True)):
        key = f'{scale}x-{"modeled-link" if network else "local"}'
        streams = [amortize(b, scale, network) for b in blocks]
        prefixes = {}
        for horizon in HORIZONS:
            if horizon > len(streams[0]):
                continue
            detail = {arm: [stream[horizon - 1]['arms'][arm]['cumulative_ns'] for stream in streams] for arm in ARMS}
            prefixes[str(horizon)] = {'total_ns': detail,
                                      'requests': [sum(c['work'] for c in s[:horizon]) for s in streams],
                                      'effects': {f'{a}/{b}': exp006.paired(detail[a], detail[b])
                                                  for a, b in (('structural', 'blind'), ('combined', 'blind'),
                                                               ('structural', 'complete'), ('combined', 'complete'),
                                                               ('structural', 'monolithic'), ('combined', 'conventional'),
                                                               ('structural', 'conventional'))}}
        profiles[key] = {'prefixes': prefixes, 'streams': streams}
    return profiles

