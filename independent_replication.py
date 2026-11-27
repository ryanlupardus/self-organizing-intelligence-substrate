"""Run the frozen independent SOIS replication and replay retained evidence."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

import exp006
import exp008
import exp012
from substrate.computation import require
from substrate.machine import canonical_json, digest
from substrate.measurement_host import affinity, host_info, set_affinity
from substrate.structure_discovery import search

from substrate.independent_replication import analysis, data, study


SOURCE_FILES = ('independent_replication.py', 'substrate/independent_replication/analysis.py',
                'substrate/independent_replication/data.py', 'substrate/independent_replication/study.py')


def source_hashes():
    return {name: digest((data.ROOT / name).read_bytes()) for name in SOURCE_FILES}


def child(command, target):
    return json.loads(subprocess.check_output([sys.executable, '-B', __file__, command, str(target)],
                                              cwd=data.ROOT, text=True, timeout=90))


def outputs(blocks, horizons):
    return {'discovery.json': analysis.discovery(blocks), 'lifecycle.json.gz': analysis.economics(blocks, horizons),
            'service.json': exp012.physical_summary(blocks)}


def run(path):
    record = data.provenance()
    tasks = data.load()
    split, baseline, legacy = data.separation(tasks), data.baseline(), data.legacy_components()
    path.mkdir()
    (path / 'objects').mkdir()
    host = host_info()
    set_affinity([affinity()[0]])
    exp006.write(path / 'environment.json', {'freeze': data.FREEZE_HASH, 'sources': source_hashes(), 'host': host,
                                           'bound_cpu': affinity(), 'seeds': record['seeds'],
                                           'horizons': record['horizons'], 'model_calls': 0,
                                           'budget': {'terms': search.BUDGET, 'proofs': search.PROOFS,
                                                      'examples': search.EXAMPLES, 'levels': search.MAX_LEVEL,
                                                      'bank': search.BANK}})
    exp006.write(path / 'baseline.json', baseline)
    exp006.write(path / 'separation.json', split)
    blocks = []
    for seed in record['seeds']:
        block = study.run(tasks, legacy, seed, max(record['horizons']), lambda blob: exp008.store(path, blob))
        exp006.write(path / f'episodes-{seed}.json.gz', block)
        blocks.append(block)
        print(f'Completed paired seed {seed}.', flush=True)
    for name, result in outputs(blocks, record['horizons']).items():
        exp006.write(path / name, result)
    exp006.write(path / 'memory.json', [child('memory', f'{arm}:{seed}:{max(record["horizons"])}')
                                         for seed in record['seeds'][:3] for arm in study.ARMS])
    data.provenance()
    exp006.write(path / 'manifest.json', exp006.directory_manifest(path))
    print(f'Sealed measurements in {path}.', flush=True)


def verify(path):
    info = data.provenance()
    require(exp006.directory_manifest(path) == exp006.read(path / 'manifest.json'), 'Measurement manifest mismatch')
    environment = exp006.read(path / 'environment.json')
    require(environment['sources'] == source_hashes() and environment['freeze'] == data.FREEZE_HASH and
            environment['seeds'] == info['seeds'] and environment['horizons'] == info['horizons'],
            'Replication source or plan mismatch')
    tasks, legacy = data.load(), data.legacy_components()
    for name, result in (('baseline.json', data.baseline()), ('separation.json', data.separation(tasks))):
        require(canonical_json(result) == canonical_json(exp006.read(path / name)), f'{name} differs')
    blocks = []
    for seed in info['seeds']:
        saved = exp006.read(path / f'episodes-{seed}.json.gz')
        fresh = study.run(tasks, legacy, seed, max(info['horizons']), timing=False)
        require(canonical_json(study.semantic(saved)) == canonical_json(study.semantic(fresh)),
                f'Deterministic outcomes differ for {seed}')
        blocks.append(saved)
        print(f'Replayed paired seed {seed}.', flush=True)
    for name, result in outputs(blocks, info['horizons']).items():
        require(canonical_json(result) == canonical_json(exp006.read(path / name)), f'{name} differs')
    print('Recomputed measurement summaries and verified historical evidence.', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('run', 'verify', 'memory'))
    parser.add_argument('target')
    args = parser.parse_args()
    if args.command == 'memory':
        arm, seed, horizon = args.target.split(':')
        set_affinity([affinity()[0]])
        print(json.dumps(study.process_library(arm, int(seed), int(horizon))))
    elif args.command == 'run':
        run(Path(args.target))
    else:
        verify(Path(args.target))


if __name__ == '__main__':
    main()
