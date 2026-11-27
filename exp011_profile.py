"""Measure the original Experiment 010 path without editing its source."""

import argparse
import cProfile
from collections import defaultdict
from pathlib import Path
import pstats
from random import Random
from statistics import median
from time import perf_counter_ns, process_time_ns
import tracemalloc

import exp006
import exp010
from exp007 import _wire
from exp010_runtime import fixtures
from substrate import bounded_ir as ir
from substrate.bounded_contracts import Authority, verify_root
from substrate.bounded_native import portable
from substrate.bounded_search import Problem, search
from substrate.bounded_study import activate, admit
from substrate.computation import require
from substrate.machine import canonical_json, digest
from substrate.measurement_host import affinity, host_info, memory, set_affinity


ROOT = Path(__file__).resolve().parent
UPSTREAM = ROOT / 'exp010-evidence/held-out-001'
ARCHIVES = {
    'baseline-001': '27facc60bb84c2db05e3842baf22aa56d0672cc000680ebbbdaab4ab5354264e',
    'held-out-001': '6c7d809dbbd6a3acda47159d76c8f37e1d7d52e1c2d72e6eb799cbb0f5d77d04',
    'analysis-001': 'd9a243c1160cbf301747a9e46bf751799017e1458e21ef3e22613cb179585f01',
    'runtime-001': 'ce13f224a1d630556085b049dc76c44492d95ba1e00c15a90c2bf8dbfcaFE98F'.lower(),
}


def history():
    files = [path for directory in [ROOT / 'evidence', *ROOT.glob('exp0[01][0-9]-evidence')]
             if directory.name != 'exp011-evidence' for path in directory.rglob('*') if path.is_file()]
    files += [path for pattern in ('EXP00*.md', 'EXP010*.md', 'exp00*.py', 'exp010*.py',
                                  'benchmark.py', 'candidate_worker.py', 'model_*.py', 'VALIDATION_REPORT.md')
              for path in ROOT.glob(pattern)]
    files += [path for directory in ('substrate', 'tests') for path in (ROOT / directory).glob('*.py')]
    items = {path.relative_to(ROOT).as_posix(): digest(path.read_bytes()) for path in files}
    return {'files': len(items), 'sha256': digest(canonical_json(items))}


def baseline():
    for name, key in ARCHIVES.items():
        path = UPSTREAM.parent / name
        require(digest((path / 'manifest.json').read_bytes()) == key and
                exp006.directory_manifest(path) == exp006.read(path / 'manifest.json'),
                'Previous evidence changed')
    for path in UPSTREAM.parent.iterdir():
        if path.is_dir():
            require(exp006.directory_manifest(path) == exp006.read(path / 'manifest.json'),
                    'An Experiment 010 archive has changed')
    require(exp010.source() == exp006.read(UPSTREAM / 'environment.json')['source'],
            'Previous source changed')
    prior = exp006.read(UPSTREAM / 'summary.json')['prefixes']['120']
    detail = prior['detail']
    effects = exp006.paired([r['combined']['total']['all_ns'] for r in detail],
                            [r['conventional']['total']['all_ns'] for r in detail])
    root_proof = exp006.read(UPSTREAM.parent / 'runtime-001/summary.json')['both']
    return {'archives': ARCHIVES, 'history': history(), 'combined_vs_conventional': effects,
            'conventional_wins': sum(r['combined']['total']['all_ns'] > r['conventional']['total']['all_ns']
                                     for r in detail), 'previous_runtime': root_proof,
            'distinct_linked_roots': len(fixtures(UPSTREAM))}


def profile_rows(fn):
    profiler = cProfile.Profile()
    profiler.runcall(fn)
    rows = []
    for (file, line, name), (primitive, calls, self_s, total_s, _) in pstats.Stats(profiler).stats.items():
        rows.append({'file': Path(file).name, 'line': line, 'name': name, 'calls': calls,
                     'primitive_calls': primitive, 'self_s': self_s, 'inclusive_s': total_s})
    return sorted(rows, key=lambda row: (-row['self_s'], row['file'], row['line'], row['name']))


def timing(fn, repeats, trials=5):
    wall, cpu = [], []
    for _ in range(trials):
        start, start_cpu = perf_counter_ns(), process_time_ns()
        for _ in range(repeats):
            fn()
        wall.append(perf_counter_ns() - start)
        cpu.append(process_time_ns() - start_cpu)
    return {'wall_ns': wall, 'cpu_ns': cpu, 'repeats': repeats,
            'median_wall_ns_per_repeat': median(wall) / repeats}


def profile(catalog):
    rows = []
    rng = Random(71013)
    for contract, programs, leaves in catalog:
        key, leaf = next(iter(leaves.items()))
        linked, indexed = programs['linked'], programs['indexed']
        problem = Problem(contract.key, contract.family, contract.layout, contract.examples(71013))
        current = activate(contract, linked, leaves)
        baseline_run = activate(contract, indexed, {})
        trace = tuple(rng.choices(tuple(contract.points()), k=1024))
        expected = tuple(contract.reference(*p) for p in trace)
        require(tuple(current(*p) for p in trace) == tuple(baseline_run(*p) for p in trace) == expected,
                'Profile workload changed')
        parsed = ir.read(linked)['body']
        scalar = ir.scalar(leaf.blob)
        _, raw = ir.Compiler({key: scalar}).build(parsed, contract.signature[0])
        kernel = ir.scan if contract.family == 'stream' else ir.record
        checks = Authority(8)
        checks.leaf(key, leaf)
        operations = {
            'fresh_synthesis': (lambda: search(problem, 'classical', {}), 8),
            'retained_synthesis': (lambda: search(problem, 'structural', leaves), 64),
            'leaf_verification': (lambda: Authority(0).leaf(key, leaf), 192),
            'leaf_certificate_hit': (lambda: checks.leaf(key, leaf), 2048),
            'root_verification': (lambda: verify_root(contract, linked, lambda k: leaves[k].blob, portable), 5),
            'full_admission': (lambda: admit(contract, linked, leaves, _wire), 5),
            'composition_serialize': (lambda: problem.root(('ref', key)), 1024),
            'dependency_link': (lambda: ir.Compiler({key: scalar}).build(parsed, contract.signature[0]), 1024),
            'activation': (lambda: activate(contract, linked, leaves), 512),
            'library_lookup': (lambda: leaves[key], 65_536),
            'leaf_transition': (lambda: scalar((2, 3)), 8192),
            'root_kernel_trace': (lambda: [kernel(scalar, *p, contract.layout) for p in trace], 12),
            'raw_dispatch_trace': (lambda: [raw(p) for p in trace], 12),
            'checked_dispatch_trace': (lambda: [current(*p) for p in trace], 12),
            'indexed_dispatch_trace': (lambda: [baseline_run(*p) for p in trace], 12),
        }
        order = list(operations)
        rng.shuffle(order)
        clocks = {name: timing(*operations[name]) for name in order}
        calls = {name: profile_rows(operations[name][0]) for name in
                 ('fresh_synthesis', 'root_verification', 'checked_dispatch_trace', 'indexed_dispatch_trace')}
        heap = {}
        for name, run in (('linked', current), ('indexed', baseline_run)):
            tracemalloc.start()
            start = tracemalloc.get_traced_memory()[0]
            for p in trace:
                run(*p)
            current_heap, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            heap[name] = {'end_delta': current_heap - start, 'peak_delta': peak - start}
        rows.append({'task': contract.identifier, 'order': order, 'trace_requests': len(trace),
                     'timings': clocks, 'profiler': calls, 'heap_loop': heap})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    args.output.mkdir()
    before = baseline()
    exp006.write(args.output / 'baseline.json', before)
    host = host_info()
    set_affinity([affinity()[0]])
    rows = profile(fixtures(UPSTREAM))
    exp006.write(args.output / 'profiles.json.gz', rows)
    exp006.write(args.output / 'environment.json', {'host': host, 'final_memory': memory(),
                                                  'source': digest(Path(__file__).read_bytes())})
    require(history() == before['history'], 'Historical evidence changed during profiling')
    exp006.write(args.output / 'manifest.json', exp006.directory_manifest(args.output))
    print(f'Profiled {len(rows)} original linked roots and matched indexed executions.', flush=True)


if __name__ == '__main__':
    main()
