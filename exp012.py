"""Run and independently replay SOIS-012 under fixed resource and information budgets."""

import argparse
import gc
import json
from pathlib import Path
from statistics import median
import subprocess
import sys

import exp006
import exp008
from substrate.computation import require
from substrate.lifecycle import Cost
from substrate.machine import canonical_json, digest
from substrate.measurement_host import affinity, host_info, memory, set_affinity
from substrate.structure_discovery import audit, authority, language, learning, reproduction, search, study, tasks


ROOT = Path(__file__).resolve().parent
NAMESPACE = ROOT / 'evidence-012'
BASELINE = NAMESPACE / 'exp011-reproduction-001'


def sources():
    files = [ROOT / 'exp012.py', ROOT / 'EXP012_RESEARCH_DESIGN.md',
             *(ROOT / 'substrate/structure_discovery').glob('*.py'),
             *(ROOT / 'tests/structure_discovery').glob('*.py')]
    items = {p.relative_to(ROOT).as_posix(): digest(p.read_bytes()) for p in files}
    return {'files': items, 'sha256': digest(canonical_json(items))}


def direct_targets():
    return (*tasks.teaching(), *tasks.development(), *tasks.held_out())


def process_library(arm, seed):
    """Measure the actual final worker state with only one arm's library in memory."""
    set_affinity([affinity()[0]])
    plan = list(study.plan(seed))
    library, checker = learning.Library(), authority.Authority()
    references = {t.name: (t.truth(), t.key()) for _, t in plan}
    portfolio = {}
    gc.collect()
    start = memory()
    for meta, task in plan:
        truth, key = references[task.name]
        if arm == 'conventional':
            if key not in portfolio:
                compact = language.parity_blob(task.signature, key, truth)
                portfolio[key] = compact, checker.derivative(task.signature, key, compact, truth)
        else:
            study.acquisition(task, truth, key, task.observe(meta['sample_seed']), arm,
                              library, checker, digest, Cost())
    gc.collect()
    return {'arm': arm, 'seed': seed, 'before': start, 'after': memory(),
            'retained_payload_bytes': library.sizes(), 'leaves': len(library.components),
            'complete': len(library.complete), 'known_portfolio_payload_bytes':
            sum(len(item[0]) for item in portfolio.values())}


def fresh_destination(payload):
    results = {}
    for entry in payload:
        key, inputs, result, truth, raw = entry
        signature = language.Signature(tuple(inputs), result)
        expected = bytes.fromhex(truth)
        blob = bytes.fromhex(raw)
        contract = language.contract_key(signature, expected)
        try:
            authority.Authority().derivative(signature, contract, blob, expected)
        except ValueError as error:
            results[key] = {'rejected': str(error)}
        else:
            results[key] = {'verified': signature.size, 'artifact': digest(blob), 'contract': contract}
    return results


def child(cmd, arg, payload=None):
    result = subprocess.run([sys.executable, '-B', str(Path(__file__).resolve()), cmd, str(arg)],
                            input=payload, capture_output=True, text=True, check=True, timeout=60, cwd=ROOT)
    return json.loads(result.stdout)


def destination(blocks, load):
    by_name = {t.name: t for t in direct_targets()}
    payload = []
    for name, item in sorted(blocks[0]['physical'].items()):
        task = by_name[name]
        payload.append([name, *task.signature.wire(), task.truth().hex(), load(item['compiled']).hex()])
    name, inputs, result, truth, blob = payload[0]
    corrupted = bytearray.fromhex(blob)
    corrupted[-1] ^= 1
    payload.append(['incorrect-fresh-hash', inputs, result, truth, corrupted.hex()])
    certificates = child('receiver', '-', json.dumps(payload))
    require(sum('verified' in row for row in certificates.values()) == len(payload) - 1 and
            'rejected' in certificates['incorrect-fresh-hash'], 'Separate receiver proof differs')
    return certificates


def comparisons(summary, blocks):
    effects, shifts = {}, {}
    pairs = (('blind', 'monolithic'), ('blind', 'supplied'), ('structural', 'blind'),
             ('structural', 'complete'), ('combined', 'complete'), ('combined', 'structural'))
    for cohort in ('first', 'held-out', 'all'):
        arms = summary[cohort]
        effects[cohort] = {f'{a}/{b}': {
            k: exp006.paired([r[k] for r in arms[a]], [r[k] for r in arms[b]])
            for k in ('solved', 'attempts', 'exact_queries', 'acquisition_ns')} for a, b in pairs}
    for arm in study.STRUCTURAL:
        per_seed = []
        for block in blocks:
            cells = [r for r in block['rows'] if r['first'] and not r['teaching']]
            novel, lost, slower_equal, faster_equal = [], [], [], []
            for cell in cells:
                r, b = (cell['arms'][mode] for mode in (arm, 'blind'))
                pair = bool(r['proof']), bool(b['proof'])
                if pair == (True, False):
                    novel.append(cell['task'])
                elif pair == (False, True):
                    lost.append(cell['task'])
                elif pair == (True, True):
                    if sum(r['wall'].values()) > sum(b['wall'].values()):
                        slower_equal.append(cell['task'])
                    else:
                        faster_equal.append(cell['task'])
            per_seed.append({'seed': block['seed'], 'new_solutions': novel, 'lost_solutions': lost,
                             'both_solved_slower': slower_equal, 'both_solved_faster': faster_equal})
        shifts[arm] = per_seed
    return {'effects': effects, 'coverage_and_cost_tradeoffs': shifts}


def physical_summary(blocks):
    runs = [r for b in blocks for r in b['physical'].values()]
    return {'request_traces_per_arm': sum(r['trace_requests'] * 3 for r in runs),
            'warm_wall_ns_per_request': {m: median(median(r['execution'][m]['wall']) / r['trace_requests']
                                                  for r in runs) for m in ('native', 'table')},
            'warm_cpu_ns_per_request': {
                m: sum(sum(r['execution'][m]['cpu']) for r in runs) / sum(r['trace_requests'] * 3 for r in runs)
                for m in ('native', 'table')},
            'activation_ns': median(r['activation_ns'] for r in runs),
            'destination_proof_ns': median(r['destination_proof_ns'] for r in runs),
            'table_source_emit_ns': median(r['source_wall']['conventional_table_emit'] for r in runs),
            'table_bytes': sorted({r['bytes'] for r in runs}),
            'process_samples': [{'seed': b['seed'], 'start': b['process_start'], 'end': b['process_end']}
                                for b in blocks]}


def results(path, blocks):
    summary = study.summary(blocks)
    return {'discovery-summary.json': summary,
            'comparisons.json': comparisons(summary, blocks),
            'physical-summary.json': physical_summary(blocks),
            'lifecycle.json.gz': study.economics(blocks),
            'negative-cases.json': audit.challenges(),
            'multiple-decompositions.json': audit.alternative_decompositions(),
            'split.json': tasks.split()}


def run(path, pilot=False):
    preserved = reproduction.preserved_paths()
    require(preserved == exp006.read(BASELINE / 'archive.json')['preserved'], 'Historical files changed')
    path.mkdir()
    (path / 'objects').mkdir()
    host = host_info()
    set_affinity([affinity()[0]])
    seeds = (3001,) if pilot else study.SEEDS
    environment = {'sources': sources(), 'host': host, 'bound_cpu': affinity(), 'seeds': seeds,
                   'pilot': pilot, 'historical': preserved, 'model_calls': 0,
                   'budgets': {'observations': search.EXAMPLES, 'term_proposals': search.BUDGET,
                               'proofs': search.PROOFS, 'level': search.MAX_LEVEL,
                               'bank': search.BANK, 'components': search.LIBRARY, 'roots': search.ROOT_CACHE}}
    exp006.write(path / 'environment.json', environment)
    blocks = []
    for seed in seeds:
        block = study.run(seed, lambda blob: exp008.store(path, blob), pilot)
        exp006.write(path / f'episodes-{seed}.json.gz', block)
        blocks.append(block)
        print(f'Completed matched seed {seed}.', flush=True)
    for name, value in results(path, blocks).items():
        exp006.write(path / name, value)
    audited = audit.replay(blocks, lambda key: exp008.read_object(path, key), pilot)
    exp006.write(path / 'independent-audit.json', audited)
    exp006.write(path / 'fresh-destination.json', destination(blocks, lambda key: exp008.read_object(path, key)))
    if not pilot:
        exp006.write(path / 'isolated-memory.json', [child('memory', f'{arm}:{seed}')
                     for seed in seeds[:3] for arm in study.ARMS])
    require(reproduction.preserved_paths() == preserved, 'Historical data changed during Experiment 012')
    exp006.write(path / 'manifest.json', exp006.directory_manifest(path))
    print(f'Manifest sealed. Verified {len(audited["roots"])} distinct source roots.', flush=True)


def verify(path):
    require(exp006.directory_manifest(BASELINE) == exp006.read(BASELINE / 'manifest.json'),
            'Experiment 011 reproduction evidence changed')
    require(exp006.directory_manifest(path) == exp006.read(path / 'manifest.json'), 'Experiment 012 manifest mismatch')
    env = exp006.read(path / 'environment.json')
    require(env['sources'] == sources() and env['historical'] == reproduction.preserved_paths(),
            'Source identity or preserved history changed')
    blocks = []
    for seed in env['seeds']:
        recorded = exp006.read(path / f'episodes-{seed}.json.gz')
        replayed = study.run(seed, digest, env['pilot'], timing=False)
        require(canonical_json(study.semantic(recorded)) == canonical_json(study.semantic(replayed)),
                'Search or request schedule changed')
        blocks.append(recorded)
        print(f'Replayed seed {seed}.', flush=True)
    for name, data in results(path, blocks).items():
        require(canonical_json(data) == canonical_json(exp006.read(path / name)), f'Replay differs: {name}')
    seen = set()

    def load(key):
        seen.add(key)
        return exp008.read_object(path, key)

    checked = audit.replay(blocks, load, env['pilot'])
    require(canonical_json(checked) == canonical_json(exp006.read(path / 'independent-audit.json')), 'Audit changed')
    require(seen == {p.stem for p in (path / 'objects').iterdir()}, 'Evidence contains unchecked objects')
    require(destination(blocks, load) == exp006.read(path / 'fresh-destination.json'), 'Fresh destination changed')
    print(f'Replayed {checked["root_points"]} exact root points and {checked["component_points"]} leaf points.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('pilot', 'run', 'verify', 'memory', 'receiver'))
    parser.add_argument('target')
    args = parser.parse_args()
    if args.command == 'memory':
        arm, seed = args.target.split(':')
        print(json.dumps(process_library(arm, int(seed))))
    elif args.command == 'receiver':
        print(json.dumps(fresh_destination(json.load(sys.stdin))))
    elif args.command == 'verify':
        verify(Path(args.target))
    else:
        run(Path(args.target), args.command == 'pilot')


if __name__ == '__main__':
    main()

