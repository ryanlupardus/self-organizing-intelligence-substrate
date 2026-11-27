"""Matched replication episodes and read-only counterfactual reruns."""

from random import Random
from time import perf_counter_ns, process_time_ns

from substrate.computation import require
from substrate.lifecycle import Cost
from substrate.machine import digest
from substrate.measurement_host import memory
from substrate.structure_discovery import authority, language, learning, search, study as original

from . import data


ARMS = original.ARMS
STRUCTURAL = original.STRUCTURAL


def plan(tasks, seed, horizon):
    rng = Random(seed ^ 0x73D1)
    initial = list(tasks.values())
    rng.shuffle(initial)
    order = list(initial)
    for episode in range(len(initial), horizon):
        families = ('atomic', 'boolean', 'stream') if episode < 48 else (
            ('workflow', 'arithmetic', 'cross-family') if episode < 84 else ('record', 'cross-family', 'stream'))
        common = [task for task in initial if task.family in families]
        order.append(rng.choice(common if rng.randrange(5) else initial))
    for episode, task in enumerate(order):
        arms = list(ARMS[1:])
        rng.shuffle(arms)
        yield {'episode': episode, 'task': task.name, 'family': task.family, 'first': episode < len(initial),
               'sample_seed': rng.randrange(2**32), 'requests': rng.choice((8, 32, 128, 512, 2048)),
               'order': arms, 'restart': rng.randrange(8) == 0,
               'bandwidth': rng.choice((6000, 260_000, 20_000_000)),
               'rtt_ns': rng.choice((200_000, 2_000_000, 30_000_000)),
               'cache_bytes': rng.choice((256, 512, 1536))}, task


def open_library(arm, legacy, store, timer):
    library, checker = learning.Library(), authority.Authority()

    def load():
        for key, source in legacy.items():
            require(store(source['blob']) == key, 'Legacy component store mismatch')
            component = checker.certify(source['signature'], source['blob'], source['truth'])
            require(component.evidence() == source['proof'], 'Reissued component proof differs')
            library.keep(component, checker)

    if arm in STRUCTURAL:
        timer.measure('historical_component_admission', load)
    return library, checker


def conventional_identity(task, store):
    blob = language.parity_blob(task.signature, task.key(), task.expected)
    proof, _ = authority.Authority().root(task.signature, language.artifact(task.signature, task.conventional,
                                                                            task.key()), task.expected)
    return {'compiled': store(blob), 'proof': proof}


def counterfactual(public, expected, key, certificates, history):
    sig = public.signature
    checker = authority.Authority()
    checker.leaves = dict(certificates)
    macros = tuple(search.Macro(c.key, c.signature, c.truth) for c in checker.leaves.values())

    def approve(expr):
        return checker.root(sig, language.artifact(sig, expr, key), expected)

    t, cpu = perf_counter_ns(), process_time_ns()
    result = search.solve(public, approve, macros=macros, history=history)
    total_cpu, total = process_time_ns() - cpu, perf_counter_ns() - t
    return {**result, 'wall_ns': total, 'cpu_ns': total_cpu}


def knockout(specs, legacy, public, expected, key):
    reruns = {}
    for arm, (row, inventory, history) in specs.items():
        used = tuple(row['proof']['dependencies']) if row['proof'] else ()
        remove = {'called': set(used), **{f'dependency:{k}': {k} for k in used}} if used else {}
        if arm == 'structural':
            remove['without_historical'] = set(legacy)
        variants = {name: ({k: v for k, v in inventory.items() if k not in keys}, history)
                    for name, keys in remove.items()}
        if arm == 'combined':
            variants['without_history'] = inventory, ()
        reruns[arm] = {name: counterfactual(public, expected, key, items, order)
                      for name, (items, order) in variants.items()}
    reruns['frozen_historical_only'] = counterfactual(public, expected, key, legacy, ())
    return reruns


def run(tasks, legacy_components, seed, horizon, store=digest, timing=True, ablations=True):
    process_start = memory()
    setup, libraries, checkers = {}, {}, {}
    for arm in ARMS[1:]:
        clock = Cost()
        libraries[arm], checkers[arm] = open_library(arm, legacy_components, store, clock)
        setup[arm] = {'wall': clock.wall, 'cpu': clock.cpu}
    legacy = dict(libraries['structural'].components)
    rows, physical, timings = [], {}, []
    for meta, task in plan(tasks, seed, horizon):
        truth, key = task.expected, task.key()
        if task.name not in physical:
            physical[task.name] = original.service(task, seed, store) if timing else conventional_identity(task, store)
        arms, specs = {}, {}
        for arm in meta['order']:
            library = libraries[arm]
            snapshot = dict(library.components) if ablations and meta['first'] and arm in STRUCTURAL else None
            history = library.recent_ops
            timer = Cost()
            public = timer.measure('observations', task.observe, meta['sample_seed'])
            result = original.acquisition(task, truth, key, public, arm, library, checkers[arm], store, timer)
            require(not result['proof'] or result['compiled'] == physical[task.name]['compiled'],
                    'Synthesized derivative differs from conventional bytes')
            require(not meta['first'] or not result['reused_root_proof'], 'Leaked whole-program solution')
            if snapshot is not None:
                specs[arm] = result, snapshot, history
            arms[arm] = result
        rows.append({**meta, 'arms': arms})
        if ablations and meta['first']:
            timings.append((meta, specs))
    # Run diagnostic measurements away from the timed arm ordering.
    for meta, specs in timings:
        task = tasks[meta['task']]
        public = task.observe(meta['sample_seed'])
        rows[meta['episode']]['ablations'] = knockout(specs, legacy, public, task.expected, task.key())
    return {'seed': seed, 'rows': rows, 'physical': physical, 'setup': setup, 'process_start': process_start,
            'process_end': memory()}


def semantic(block):
    def purge(row):
        if type(row) is list:
            return [purge(v) for v in row]
        if type(row) is dict:
            return {k: purge(v) for k, v in row.items() if k not in ('wall', 'cpu', 'wall_ns', 'cpu_ns')}
        return row

    return purge(block['rows'])


def process_library(arm, seed, horizon):
    tasks, legacy = data.load(), data.legacy_components()
    checker_store = {}
    library, checker = open_library(arm, legacy, digest, Cost())
    start = memory()
    for metadata, task in plan(tasks, seed, horizon):
        key = task.key()
        if arm == 'conventional':
            if key not in checker_store:
                blob = language.parity_blob(task.signature, key, task.expected)
                checker_store[key] = blob, checker.derivative(task.signature, key, blob, task.expected)
        else:
            original.acquisition(task, task.expected, key, task.observe(metadata['sample_seed']), arm,
                                 library, checker, digest, Cost())
    return {'arm': arm, 'seed': seed, 'before': start, 'after': memory(), 'retained_bytes': library.sizes(),
            'components': len(library.components), 'complete': len(library.complete),
            'portfolio_bytes': sum(len(blob) for blob, _ in checker_store.values())}
