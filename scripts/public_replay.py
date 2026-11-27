"""Verify a released run, then replay semantic outcomes using the public inputs."""
from argparse import ArgumentParser
from pathlib import Path
import subprocess
import sys

import exp005
import exp006
import exp012
import independent_replication
from substrate.computation import require
from substrate.independent_replication import data, study as replication
from substrate.machine import canonical_json, digest
from substrate.structure_discovery import audit, study


def checked_manifest(folder):
    require(exp006.directory_manifest(folder) == exp006.read(folder / 'manifest.json'),
            'The retained run differs from its original complete run manifest.')
    return exp006.read(folder / 'environment.json')


def check_results(folder, results):
    for name, value in results.items():
        require(canonical_json(value) == canonical_json(exp006.read(folder / name)), f'{name} differs')


def adaptation(seed_limit):
    folder = Path('exp005-evidence/held-out-001')
    config = exp005.read(folder / 'environment.json')
    retained_pins = config['source_files']
    observed_pins = {}
    for name in retained_pins:
        path = folder / 'source-measurement.py.snapshot' if name == 'exp005.py' else Path(name)
        observed_pins[name] = digest(path.read_bytes())
    require(retained_pins == observed_pins, 'Adaptation historical measurement source pins differ')
    fixtures = {seed: exp005.fixture(seed) for seed in exp005.FIXTURES}
    blocks = []
    for seed in config['seeds'][:seed_limit]:
        for level in config['levels']:
            block = exp005.read(folder / f'{seed}-{level}.json.gz')
            registry, keys, machines = fixtures[block['fixture']]
            for case in block['cases']:
                jobs = exp005.workload(seed, case['dwell'], keys)
                expected = [exp005.reference(machines[key], trace) for key, trace in jobs]
                require(case['trace_sha256'] == digest(canonical_json(jobs)), 'Adaptation workload changed')
                for mode, stored in case['arms'].items():
                    observed = exp005.trial(registry, keys, jobs, mode, case['profile'], block['calibration'], expected)
                    keys_to_compare = ('requests', 'rare_completed', 'schedule', 'fast_requests', 'legacy_units', 'result_hash')
                    require(all(canonical_json(stored[k]) == canonical_json(observed[k]) for k in keys_to_compare),
                            f'Adaptation outcomes differ for {seed} {level} {mode}')
            blocks.append(block)
        print(f'Experiment 005 replayed seed {seed}', flush=True)
    if len(blocks) == len(config['seeds']) * len(config['levels']):
        check_results(folder, {'summary.json': exp005.summarize(blocks)})


def original(seed_limit):
    folder = Path('evidence-012/held-out-002')
    env = checked_manifest(folder)
    require(env['sources'] == exp012.sources(), 'Experiment 012 source pin mismatch')
    blocks = []
    for seed in env['seeds'][:seed_limit]:
        saved = exp006.read(folder / f'episodes-{seed}.json.gz')
        fresh = study.run(seed, digest, env['pilot'], timing=False)
        require(canonical_json(study.semantic(saved)) == canonical_json(study.semantic(fresh)),
                f'Experiment 012 deterministic outcomes differ for seed {seed}')
        blocks.append(saved)
        print(f'Experiment 012 replayed seed {seed}', flush=True)
    if len(blocks) == len(env['seeds']):
        check_results(folder, exp012.results(folder, blocks))
        result = audit.replay(blocks, lambda key: (folder / 'objects' / key).read_bytes(), env['pilot'])
        require(canonical_json(result) == canonical_json(exp006.read(folder / 'independent-audit.json')),
                'Experiment 012 independent proof replay differs')


def frozen(seed_limit):
    folder = Path('evidence-replication/paired-001')
    env = checked_manifest(folder)
    require(env['sources'] == independent_replication.source_hashes(), 'Replication source pin mismatch')
    generated = subprocess.check_output([sys.executable, '-B', 'substrate/independent_replication/catalogue.py'])
    require(generated == (data.FROZEN / 'catalogue.json').read_bytes(), 'Catalogue regeneration differs')
    tasks, legacy = data.load(), data.legacy_components()
    blocks = []
    for seed in env['seeds'][:seed_limit]:
        saved = exp006.read(folder / f'episodes-{seed}.json.gz')
        fresh = replication.run(tasks, legacy, seed, max(env['horizons']), timing=False)
        require(canonical_json(replication.semantic(saved)) == canonical_json(replication.semantic(fresh)),
                f'Replication deterministic outcomes differ for seed {seed}')
        blocks.append(saved)
        print(f'Frozen catalogue replayed seed {seed}', flush=True)
    if len(blocks) == len(env['seeds']):
        check_results(folder, independent_replication.outputs(blocks, env['horizons']))
        check_results(folder, {'baseline.json': data.baseline(), 'separation.json': data.separation(tasks)})


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('study', choices=('005', '012', 'replication'))
    parser.add_argument('--seed-limit', type=int, choices=range(1, 10))
    args = parser.parse_args()
    {'005': adaptation, '012': original, 'replication': frozen}[args.study](args.seed_limit)
