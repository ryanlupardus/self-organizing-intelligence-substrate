"""Exhaustively audit ablation solutions and repeat compiled admission in a fresh process."""

import argparse
from pathlib import Path
from random import Random
import subprocess
import sys

import exp006
import exp008
from exp007 import _wire
from substrate.bounded_contracts import Contract, verify_root
from substrate.bounded_ir import Program, wire_dependencies
from substrate.bounded_native import portable
from substrate.computation import require
from substrate.lifecycle import Cost
from substrate.machine import canonical_json, digest
from substrate.proof_compilation.discovery import learn_inventory
from substrate.proof_compilation.lowering import activate_verified
from substrate.proof_compilation.physical import compiled_admit


def audit_discovery(study, store):
    environment = exp006.read(study / 'environment.json')
    inventory, _ = learn_inventory()
    leaf_envelopes = {key: store(leaf.serialize()) for key, leaf in inventory.items()}
    candidates = {}
    accepted = failures = 0
    for seed in environment['seeds']:
        for row in exp006.read(study / f'discovery-{seed}.json.gz')['rows']:
            contract = Contract(*row['task'])
            for arm in row['arms'].values():
                if arm['body'] is None:
                    failures += 1
                    continue
                accepted += 1
                body = arm['body']
                blob = Program(contract.key, body).serialize()
                key = digest(blob)
                require(arm['admission']['artifact'] == key, 'Discovery admission refers to other bytes')
                if key not in candidates:
                    require(store(blob) == key, 'Discovery archive address differs')
                    proof = verify_root(contract, blob, lambda child: inventory[child].blob, portable)
                    candidates[key] = {'contract': contract.identifier, 'full_proof': proof,
                                       'dependencies': {child: leaf_envelopes[child] for child in wire_dependencies(body)}}
    return {'accepted': accepted, 'unsolved': failures, 'distinct': len(candidates),
            'points': sum(row['full_proof']['points'] for row in candidates.values()), 'programs': candidates}


def receive(rows):
    require(len(rows) == 13, 'Unexpected audit workload')
    observed = []
    for row in rows:
        contract = Contract(*row['task'])
        wire = bytes.fromhex(row['wire'])
        try:
            checked = compiled_admit(contract, wire, row['artifact'], Cost())
        except ValueError as exc:
            observed.append({'artifact': row['artifact'], 'rejected': str(exc)})
            continue
        # Use the same verified wire bytes for activation; proof concerns the exact hash.
        from substrate.mobility import decode_wire
        evaluate = activate_verified(contract, decode_wire(wire, row['artifact']))
        trace = Random(row['seed']).choices(tuple(contract.points()), k=96)
        results = tuple(evaluate(*point) for point in trace)
        require(results == tuple(contract.reference(*point) for point in trace), 'Fresh-process output differs')
        observed.append({'artifact': row['artifact'], 'proof': checked, 'requests': len(trace),
                         'result': digest(canonical_json(results))})
    return observed


def separate_process(study):
    seed = exp006.read(study / 'environment.json')['seeds'][0]
    rows = []
    for i, row in enumerate(exp006.read(study / f'physical-{seed}.json.gz')['rows']):
        key = row['arms']['compiled']['root']
        blob = exp008.read_object(study, key)
        rows.append({'wire': _wire(blob).hex(), 'artifact': key, 'task': row['task'], 'seed': seed + i})
    corrupt = blob[:-1] + bytes((blob[-1] ^ 1,))
    rows.append({**rows[-1], 'wire': _wire(corrupt).hex(), 'artifact': digest(corrupt)})
    completed = subprocess.run([sys.executable, '-B', str(Path(__file__).resolve()), 'receiver'],
                               input=canonical_json(rows), capture_output=True, timeout=25, check=True)
    import json
    observed = json.loads(completed.stdout)
    require(all('proof' in r for r in observed[:-1]) and 'rejected' in observed[-1], 'Fresh admission differed')
    return {'received': rows, 'outputs': observed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('run', 'verify', 'receiver'))
    parser.add_argument('target', type=Path, nargs='?')
    parser.add_argument('study', type=Path, nargs='?')
    args = parser.parse_args()
    if args.command == 'receiver':
        import json
        print(json.dumps(receive(json.load(sys.stdin))))
        return
    study, target = args.study, args.target
    require(exp006.directory_manifest(study) == exp006.read(study / 'manifest.json'), 'Study archive mismatch')
    identity = {'study': digest((study / 'manifest.json').read_bytes()),
                'source': digest(Path(__file__).read_bytes())}
    if args.command == 'run':
        target.mkdir()
        (target / 'objects').mkdir()
        checks = audit_discovery(study, lambda blob: exp008.store(target, blob))
        exp006.write(target / 'discovery-exact.json.gz', checks)
        exp006.write(target / 'fresh-destination.json', separate_process(study))
        exp006.write(target / 'environment.json', identity)
        exp006.write(target / 'manifest.json', exp006.directory_manifest(target))
    else:
        require(exp006.directory_manifest(target) == exp006.read(target / 'manifest.json') and
                exp006.read(target / 'environment.json') == identity, 'Independent audit archive mismatch')

        def existing(blob):
            key = digest(blob)
            require(exp008.read_object(target, key) == blob, 'Independent object differs')
            return key

        checks = audit_discovery(study, existing)
        require(canonical_json(checks) == canonical_json(exp006.read(target / 'discovery-exact.json.gz')) and
                separate_process(study) == exp006.read(target / 'fresh-destination.json'), 'Independent audit differs')
    print(f"Exhausted {checks['distinct']} distinct discovered programs on {checks['points']} inputs.")


if __name__ == '__main__':
    main()
