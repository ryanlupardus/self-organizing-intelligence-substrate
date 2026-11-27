"""Recompute Experiment 011 claims and rerun its original matched timing cells."""

from pathlib import Path

import exp006
import exp011
from exp010_runtime import fixtures
from substrate.computation import require
from substrate.machine import digest
from substrate.proof_compilation import ablation, economics, physical


ROOT = exp011.ROOT
UPSTREAM = ROOT / 'exp011-evidence'
ANCHORS = {
    'bottleneck-001': '0b2e9fec18eacfe2b3b04b91f29ec00739038fff8c5d831c29cc1077d2570123',
    'development-001': '6b1c2f7f5502b3cc199845d047fe7d6d7085b66cda9006f7d978d8d8c1ce39ec',
    'held-out-001': '56ff094cf8f44a90a96c730d6a8f03310de2abd7ed6ee9d3586ef41d0e8b8eb2',
    'independent-001': 'c401ee255439dc348c7e13c651b747b3d2f44c192632be716473a8e23a9adf39',
}


def preserved_paths():
    base = exp011.history()
    extra = [p for parent in ('exp011-evidence', 'substrate/proof_compilation', 'tests/proof_compilation')
             for p in (ROOT / parent).rglob('*') if p.is_file() and '__pycache__' not in p.parts]
    extra += list(ROOT.glob('exp011*.py')) + list(ROOT.glob('EXP011*.md'))
    items = {p.relative_to(ROOT).as_posix(): digest(p.read_bytes()) for p in extra}
    from substrate.machine import canonical_json
    return {'experiments_001_to_010': base, 'experiment_011': {'files': len(items),
                                                            'sha256': digest(canonical_json(items))}}


def archive():
    for name, checksum in ANCHORS.items():
        directory = UPSTREAM / name
        path = directory / 'manifest.json'
        require(digest(path.read_bytes()) == checksum and exp006.directory_manifest(directory) == exp006.read(path),
                f'Experiment 011 archive changed: {name}')
    exp011.archive_inputs()
    final = UPSTREAM / 'held-out-001'
    blocks = [exp006.read(final / f'physical-{s}.json.gz') for s in physical.SEEDS]
    ablations = [exp006.read(final / f'discovery-{s}.json.gz') for s in physical.SEEDS]
    costs = acquisition_effect(blocks)
    search = ablation.summarize(ablations)['first']['behavior']['details']
    model = economics.derive(blocks)['summary']['1']['prefixes']['120']
    details = model['details']
    negatives = exp011.negative_cases(fixtures(exp011.UPSTREAM))
    return {'archives': ANCHORS, 'preserved': preserved_paths(),
            'acquisition': costs, 'warm': physical.summarize(blocks)['all']['physical_effects']['compiled/linked'],
            'first_encounters': {arm: {'solved': sum(r['solved'] for r in rows),
                                      'cases': sum(r['cases'] for r in rows)} for arm, rows in search.items()},
            'parity': model['effects']['compiled/conventional-parity'],
            'parity_wins': sum(x['total'] < y['total'] for x, y in zip(details['conventional-parity'],
                                                                     details['compiled'], strict=True)),
            'factor_and_fallback': negatives}


def acquisition_effect(blocks):
    return exp006.paired(*[[sum(economics.source_cost(r['arms'][arm], arm) for r in b['rows']) / len(b['rows'])
                            for b in blocks] for arm in ('factor', 'linked')])


def retime(path: Path):
    path.mkdir()
    exp006.write(path / 'archive.json', archive())
    from substrate.measurement_host import affinity, host_info, set_affinity
    exp006.write(path / 'host.json', host_info())
    set_affinity([affinity()[0]])
    suite = fixtures(exp011.UPSTREAM)
    blocks = []
    for seed in physical.SEEDS:
        row = physical.trial(suite, seed, digest)
        blocks.append(row)
        exp006.write(path / f'physical-{seed}.json.gz', row)
        print(f'Retimed Experiment 011 seed {seed}.', flush=True)
    exp006.write(path / 'retiming.json', {'acquisition': acquisition_effect(blocks),
                                        'physical': physical.summarize(blocks)})
    exp006.write(path / 'manifest.json', exp006.directory_manifest(path))

