"""Re-execute a bounded study with fresh clocks and write to a new directory."""
from argparse import ArgumentParser
from pathlib import Path

import exp005
import exp006
from substrate.independent_replication import data, study as replication
from substrate.machine import digest
from substrate.structure_discovery import study


def measure_adaptation(out, all_seeds):
    config = exp005.read(Path('exp005-evidence/held-out-001/environment.json'))
    fixtures = {seed: exp005.fixture(seed) for seed in exp005.FIXTURES}
    cpus = exp005.affinity()
    cpu = cpus[-1]
    exp006.write(out / 'environment.json', {'host': exp005.host_info(), 'cpu': cpu,
                                           'design': 'public remeasurement of retained Experiment 005 blocks'})
    blocks = []
    exp005.set_affinity([cpu])
    try:
        for index, seed in enumerate(config['seeds'] if all_seeds else config['seeds'][:1]):
            levels = list(config['levels'])
            exp005.random.Random(f'exp005-load-order:{seed}').shuffle(levels)
            for level in levels:
                background = []
                with exp005.contention(exp005.ROOT / 'exp005.py', cpu, level, background):
                    selected = exp005.FIXTURES[index % len(exp005.FIXTURES)]
                    block = exp005.block_run(out, seed, level, selected, index, fixtures)
                block['background'] = background[0]
                exp006.write(out / f'fresh-{seed}-{level}.json.gz', block)
                blocks.append(block)
                print(f'Measured seed {seed}, load {level}', flush=True)
    finally:
        exp005.set_affinity(cpus)
    exp006.write(out / 'summary.json', exp005.summarize(blocks))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('study', choices=('005','012','replication'))
    parser.add_argument('output', type=Path)
    parser.add_argument('--all-seeds', action='store_true')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    if args.study == '005':
        measure_adaptation(args.output, args.all_seeds)
        exp006.write(args.output / 'manifest.json', exp006.directory_manifest(args.output))
        return
    env_path = ('evidence-012/held-out-002/environment.json' if args.study == '012'
                else 'evidence-replication/paired-001/environment.json')
    env = exp006.read(Path(env_path))
    for seed in env['seeds'][:None if args.all_seeds else 1]:
        if args.study == '012':
            block = study.run(seed, digest, env['pilot'], timing=True)
        else:
            block = replication.run(data.load(), data.legacy_components(), seed, max(env['horizons']), timing=True)
        exp006.write(args.output / f'fresh-{seed}.json.gz', block)
        print(f'Measured seed {seed}', flush=True)
    exp006.write(args.output / 'manifest.json', exp006.directory_manifest(args.output))


if __name__ == '__main__':
    main()
