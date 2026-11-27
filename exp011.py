"""Run and independently replay proof-carrying compilation and sketch ablation."""

import argparse
import gc
import json
from pathlib import Path
import subprocess
import sys

import exp006
import exp008
from exp007 import _wire
from exp010_runtime import fixtures
from exp011_profile import ROOT, UPSTREAM, baseline, history
from substrate import bounded_ir as ir
from substrate.bounded_contracts import Contract, Leaf, Mismatch
from substrate.bounded_study import activate
from substrate.computation import require
from substrate.lifecycle import Cost
from substrate.machine import canonical_json, digest
from substrate.measurement_host import affinity, host_info, memory, set_affinity
from substrate.proof_compilation import ablation, discovery, economics, physical
from substrate.proof_compilation.lowering import activate_verified, compile_factor
from substrate.proof_compilation.verification import FactorAuthority, verify_derivative


BASELINE_PROFILE = ROOT / 'exp011-evidence/bottleneck-001'
SOURCE_FILES = [ROOT / 'exp011.py', ROOT / 'exp011_profile.py', ROOT / 'EXP011_RESEARCH_DESIGN.md',
                *(ROOT / 'substrate/proof_compilation').glob('*.py'), *(ROOT / 'tests/proof_compilation').glob('*.py')]


def source():
    entries = {p.relative_to(ROOT).as_posix(): digest(p.read_bytes()) for p in SOURCE_FILES}
    return {'files': entries, 'sha256': digest(canonical_json(entries))}


def negative_cases(fixtures_):
    contract, variants, deps = next(f for f in fixtures_ if f[0].family == 'record')
    linked = variants['linked']
    key, leaf = next(iter(deps.items()))
    folder = FactorAuthority()
    valid = folder.prove(contract, linked, deps.__getitem__, Cost(), False)
    compiled = compile_factor(valid)

    def altered(change):
        header = ir.read(linked)
        change(header)
        return canonical_json(header)

    def check(blob, children=deps):
        return folder.admit(contract, _wire(blob), digest(blob), children.__getitem__, Cost())

    def replace_arg(header, index, replacement):
        header['body'][index] = replacement

    other_tree = ir.component(('literal', 0))
    other_key = digest(other_tree)
    false_root = ir.Program(contract.key, ('record', contract.layout, ('ref', other_key),
                                           ('arg', 0), ('arg', 1), ('arg', 2))).serialize()
    wrong_table = bytes((compiled[-1] ^ 1,))
    mistyped = altered(lambda item: replace_arg(item, 5, ['arg', True]))
    swapped = altered(lambda item: item['body'].__setitem__(slice(3, 5),
                                                            list(reversed(item['body'][3:5]))))
    wrong_layout = altered(lambda item: replace_arg(item, 1, contract.layout ^ 1))
    graph = Contract('graph', 2, 'reach')
    graph_program = ir.Program(graph.key, ('graph', 'rows', 2, ('arg', 0), ('arg', 1), ('arg', 2))).serialize()
    failures = {'wrong_leaf_semantics': lambda: check(false_root, {other_key: Leaf(other_tree, bytes(16))}),
                'forged_leaf_truth': lambda: check(false_root, {other_key: Leaf(other_tree, valid.table)}),
                'wrong_dependency_bytes': lambda: check(linked, {key: Leaf(other_tree, leaf.truth)}),
                'omitted_dependency_manifest': lambda: check(altered(lambda item: item.update(deps=[]))),
                'wrong_interface_type': lambda: check(mistyped),
                'wrong_composition_order': lambda: check(swapped),
                'wrong_composition_parameter': lambda: check(wrong_layout),
                'compiled_wrong_factor_with_fresh_address': lambda: physical.compiled_admit(
                    contract, _wire(compiled[:-1] + wrong_table), digest(compiled[:-1] + wrong_table), Cost()),
                'compiled_wrong_template': lambda: verify_derivative(contract, compiled[:68] + b'\x01' + compiled[69:]),
                'compiled_wrong_source_binding': lambda: verify_derivative(
                    contract, compiled[:36] + bytes(32) + compiled[68:], valid),
                'compiled_wrong_contract': lambda: verify_derivative(graph, compiled)}
    traces = {}
    for name, attempt in failures.items():
        try:
            attempt()
        except Mismatch as exc:
            traces[name] = {'rejected': True, 'witness': (exc.point, exc.expected, exc.actual)}
        except ValueError as exc:
            traces[name] = {'rejected': True, 'reason': str(exc)}
        else:
            raise AssertionError(f'Invalid composition accepted: {name}')
    proof = folder.prove(graph, graph_program, {}.__getitem__, Cost())
    require(proof['points'] == 1024, 'Unsupported valid graph must verify in full')
    return {'rejected': traces, 'valid_full_fallback': proof}


def memory_worker(mode):
    suite = fixtures(UPSTREAM)
    rows = []
    for contract, variants, deps in suite:
        if mode == 'compiled':
            proof = FactorAuthority().prove(contract, variants['linked'], deps.__getitem__, Cost(), False)
            blob = compile_factor(proof)
            verify_derivative(contract, blob, proof)
        else:
            blob = variants[mode]
        rows.append((contract, blob, deps))
    gc.collect()
    before = memory()
    live = []
    for repetition in range(64):
        for contract, blob, deps in rows:
            fn = activate_verified(contract, blob) if mode == 'compiled' else activate(
                contract, blob, deps if mode == 'linked' else {})
            live.append(fn)
            p = next(contract.points())
            require(fn(*p) == contract.reference(*p), 'Invalid resident kernel')
        if repetition == 0:
            initial = memory()
    return {'mode': mode, 'original_process': before, 'after_12': initial,
            'after_768': memory(), 'retained_functions': len(live)}


def isolated_memory():
    rows = []
    for seed in physical.SEEDS[:3]:
        from random import Random
        order = ['compiled', 'linked', 'indexed']
        Random(seed).shuffle(order)
        for arm in order:
            result = subprocess.run([sys.executable, '-B', __file__, 'memory', arm], check=True,
                                    capture_output=True, text=True, timeout=25, cwd=ROOT)
            rows.append({'seed': seed, **json.loads(result.stdout)})
    return rows


def archive_inputs():
    require(exp006.directory_manifest(BASELINE_PROFILE) == exp006.read(BASELINE_PROFILE / 'manifest.json'),
            'Bottleneck evidence integrity failure')
    profile_env = exp006.read(BASELINE_PROFILE / 'environment.json')
    require(digest((ROOT / 'exp011_profile.py').read_bytes()) == profile_env['source'],
            'Profile source identity mismatch')
    before = baseline()
    require(canonical_json(before) == canonical_json(exp006.read(BASELINE_PROFILE / 'baseline.json')),
            'Baseline profile inputs differ')
    return before


def run(path, pilot):
    path.mkdir()
    (path / 'objects').mkdir()
    before = archive_inputs()
    host = host_info()
    set_affinity([affinity()[0]])
    suite = fixtures(UPSTREAM)
    seeds = (1999,) if pilot else physical.SEEDS
    env = {'source': source(), 'host': host, 'cpu': affinity(), 'pilot': pilot, 'seeds': seeds,
           'history': before['history'], 'profile': digest((BASELINE_PROFILE / 'manifest.json').read_bytes()),
           'model_calls': 0}
    exp006.write(path / 'environment.json', env)
    exp006.write(path / 'split.json', discovery.split())
    exp006.write(path / 'negative-cases.json', negative_cases(suite))
    physical_blocks, search_blocks = [], []
    for seed in seeds:
        physical_blocks.append(physical.trial(suite, seed, lambda blob: exp008.store(path, blob)))
        exp006.write(path / f'physical-{seed}.json.gz', physical_blocks[-1])
        print(f'Matched measurements completed for seed {seed}.', flush=True)
    for seed in seeds:
        search_blocks.append(ablation.run(seed, pilot))
        exp006.write(path / f'discovery-{seed}.json.gz', search_blocks[-1])
        print(f'Sketch ablation completed for seed {seed}.', flush=True)
    exp006.write(path / 'physical-summary.json', physical.summarize(physical_blocks))
    exp006.write(path / 'discovery-summary.json', ablation.summarize(search_blocks))
    lifecycle = economics.derive(physical_blocks)
    exp006.write(path / 'lifecycle.json.gz', lifecycle)
    exp006.write(path / 'lifecycle-summary.json', lifecycle['summary'])
    if not pilot:
        exp006.write(path / 'process-memory.json', isolated_memory())
    require(history() == before['history'], 'Historical material changed during the experiment')
    exp006.write(path / 'manifest.json', exp006.directory_manifest(path))
    print('Evidence sealed.', flush=True)


def replay(path):
    require(exp006.directory_manifest(path) == exp006.read(path / 'manifest.json'), 'Evidence files changed')
    before = archive_inputs()
    env = exp006.read(path / 'environment.json')
    require(env['history'] == before['history'] and env['source'] == source() and
            env['profile'] == digest((BASELINE_PROFILE / 'manifest.json').read_bytes()), 'Evidence inputs changed')
    require(discovery.split() == exp006.read(path / 'split.json'), 'Contract split changed')
    suite = fixtures(UPSTREAM)
    require(canonical_json(negative_cases(suite)) == canonical_json(exp006.read(path / 'negative-cases.json')),
            'Counterexamples changed')
    checked, physical_blocks, search_blocks = set(), [], []
    for seed in env['seeds']:
        block = exp006.read(path / f'physical-{seed}.json.gz')
        physical.audit(suite, block, lambda key: exp008.read_object(path, key), checked)
        physical_blocks.append(block)
        recorded = exp006.read(path / f'discovery-{seed}.json.gz')
        require(canonical_json(ablation.semantic(ablation.run(seed, env['pilot']))) ==
                canonical_json(ablation.semantic(recorded)), 'Deterministic discovery changed')
        search_blocks.append(recorded)
        print(f'Replayed {seed}.', flush=True)
    for name, value in (('physical-summary.json', physical.summarize(physical_blocks)),
                        ('discovery-summary.json', ablation.summarize(search_blocks)),
                        ('lifecycle.json.gz', economics.derive(physical_blocks))):
        require(canonical_json(value) == canonical_json(exp006.read(path / name)), f'Aggregation differs: {name}')
    require({p.stem for p in (path / 'objects').glob('*')} == {key for _, key in checked}, 'Unreplayed artifact')
    print(f'Replayed {len(checked)} mode/artifact proofs and {sum(len(b["rows"]) for b in search_blocks)} episodes.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('run', 'pilot', 'verify', 'memory'))
    parser.add_argument('target')
    args = parser.parse_args()
    if args.command == 'memory':
        print(json.dumps(memory_worker(args.target)))
    elif args.command == 'verify':
        replay(Path(args.target))
    else:
        run(Path(args.target), args.command == 'pilot')


if __name__ == '__main__':
    main()
