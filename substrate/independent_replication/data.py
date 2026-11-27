"""Frozen behavioural fixtures and read-only historical evidence adapters."""

from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
from random import Random
import subprocess
import sys

import exp006
import exp008
from substrate.computation import require
from substrate.machine import digest
from substrate.structure_discovery import authority, language, learning, search

from . import catalogue


ROOT = Path(__file__).resolve().parents[2]
FROZEN = ROOT / 'evidence-replication/frozen-001'
UPSTREAM = ROOT / 'evidence-012/held-out-002'
FREEZE_HASH = '8eeefee50f7816c66727a32bb5391e2808d747d048fde85e13758f049a9b07b4'
ARCHIVE_HASHES = {
    'exp011-reproduction-001': 'a1b87aa963c80389ae3a82305993b1af212eec048fd2655855c412ddfc6a9958',
    'development-001': '0878d47b7b6d96ef4911cc728826dac118d4fffc233315c9f21ba790f7886850',
    'held-out-001': '50e352bcd74f7fc9debc2b9e00525ae59d5d696829a4e45cec5a987e9f9bff7a',
    'held-out-002': 'f302f17909d139e40d80172deb95572e68dd9e7f06163388141d09e606e611a3',
}


@dataclass(frozen=True)
class Task:
    name: str
    family: str
    signature: language.Signature
    expected: bytes
    reference: object
    conventional: tuple

    def truth(self):
        return self.expected

    def key(self):
        return language.contract_key(self.signature, self.expected)

    def observe(self, seed):
        grid = tuple(zip(self.signature.points(), self.expected, strict=True))
        return search.Observation(self.signature, tuple(Random(seed).sample(grid, min(search.EXAMPLES, len(grid)))))

    def sketch(self):
        """The evaluator alone turns the conventional expression into an anonymized DAG."""
        nodes, indexes = [], {}

        def visit(expr):
            if expr in indexes:
                return indexes[expr]
            if expr[0] in ('arg', 'lit'):
                node = expr
            elif expr[0] in ('lo', 'hi') and expr[1][0] == 'arg':
                node = 'fixed', expr
            else:
                op = language.PRIMITIVES[expr[0]]
                node = 'node', op.inputs, op.output, tuple(visit(child) for child in expr[1:])
            indexes[expr] = len(nodes)
            nodes.append(node)
            return indexes[expr]

        root = visit(self.conventional)
        return tuple(nodes), root


def provenance(check_history=True):
    path = FROZEN / 'provenance.json'
    require(digest(path.read_bytes()) == FREEZE_HASH, 'Invalid pre-run provenance seal')
    record = exp006.read(path)
    for name, key in record['sources'].items():
        require(digest((ROOT / name).read_bytes()) == key, f'Frozen source changed: {name}')
    for name, key in record['files'].items():
        require(digest((FROZEN / name).read_bytes()) == key, f'Frozen file changed: {name}')
    regenerated = subprocess.check_output([sys.executable, '-B', record['generator_command'][2]], cwd=ROOT, timeout=15)
    require(regenerated == (FROZEN / 'catalogue.json').read_bytes(), 'Standalone generation differs')
    if check_history:
        preserved = exp006.read(FROZEN / 'historical-files.json')
        require(len(preserved) == record['historical_count'], 'Wrong historical inventory size')
        for name, key in preserved.items():
            require(digest((ROOT / name).read_bytes()) == key, f'Historical artifact changed: {name}')
    return record


def load():
    references = {row[0]: row[5] for row in catalogue.catalogue()}
    return {r['id']: Task(r['id'], r['family'], language.Signature(tuple(r['inputs']), r['output']),
                          bytes.fromhex(r['truth']), references[r['id']], language.tree(r['conventional']))
            for r in exp006.read(FROZEN / 'catalogue.json')['tasks']}


def separation(tasks):
    archive = {}
    for name, key in ARCHIVE_HASHES.items():
        path = UPSTREAM.parent / name
        manifest = path / 'manifest.json'
        require(digest(manifest.read_bytes()) == key and exp006.directory_manifest(path) == exp006.read(manifest),
                f'Historical manifest changed: {name}')
        archive[name] = key
    old = {row['port_permutation']: name for entries in exp006.read(UPSTREAM / 'split.json').values()
           for name, row in entries.items()}
    current = {}
    for label, task in tasks.items():
        signature, truth = task.signature, task.expected
        key = learning.permuted_key(signature, truth)
        require(key not in old and key not in current, f'Duplicate relation through typed permutation: {label}')
        current[key] = label
        proof, witness = authority.Authority().root(signature, language.artifact(signature, task.conventional,
                                                                               task.key()), truth)
        require(proof and witness is None, f'Conventional/reference mismatch for {label}: {witness}')
        require(truth == bytes(task.reference(*point) for point in signature.points()), 'Reference mismatch')
    counts = Counter(task.family for task in tasks.values())
    require(len(counts) == 7 and set(counts.values()) == {3}, 'Unexpected catalogue balance')
    return {'archive_manifests': archive, 'prior_contracts': len(old), 'frozen_contracts': len(current),
            'overlaps': 0, 'typed_permutation_keys': current, 'verification_points': sum(t.signature.size
                                                                                        for t in tasks.values())}


def legacy_components():
    selected = exp006.read(UPSTREAM / 'episodes-3011.json.gz')['rows']
    inventory = {}
    for episode in selected:
        record = episode['arms']['structural']['retention']
        if record is None:
            continue
        if record['evicted']:
            del inventory[record['evicted']]
        key = record['leaf']['artifact']
        sig, output = record['signature']
        inventory[key] = {'key': key, 'signature': language.Signature(tuple(sig), output),
                          'truth': bytes.fromhex(record['truth']), 'blob': exp008.read_object(UPSTREAM, key),
                          'origin_task': episode['task'], 'origin_family': episode['family'],
                          'origin_root': record['origin'], 'origin_episode': episode['episode'], 'proof': record['leaf']}
    return inventory


def baseline():
    summary = exp006.read(UPSTREAM / 'discovery-summary.json')
    audit = exp006.read(UPSTREAM / 'independent-audit.json')
    ledger = exp006.read(UPSTREAM / 'lifecycle.json.gz')
    first = {arm: sum(r['solved'] for r in rows) for arm, rows in summary['first'].items()}
    losses = [r for r in audit['first_linked'] if r['arm'] == 'structural' and not r['removed_solved']]
    profiles = {mode: ledger[f'1x-{mode}']['prefixes']['120']['effects'][pair] for mode, pair in (
        ('local', 'structural/complete'), ('modeled-link', 'structural/conventional'))}
    counts = Counter()
    parity = 0
    for seed in exp006.read(UPSTREAM / 'environment.json')['seeds']:
        block = exp006.read(UPSTREAM / f'episodes-{seed}.json.gz')
        for ep in block['rows']:
            for arm, row in ep['arms'].items():
                if row['proof']:
                    require(row['compiled'] == block['physical'][ep['task']]['compiled'], 'Archived parity mismatch')
                    parity += 1
                if ep['first'] and ep['family'] in ('arithmetic', 'workflow') and arm in ('blind', 'complete',
                                                                                         'structural', 'combined'):
                    counts[ep['family'], arm, bool(row['proof'])] += 1
    require((first['structural'], first['complete'], first['blind'], len(losses)) == (55, 48, 48, 7) and
            sum(r['cases'] for r in summary['first']['structural']) == 120, 'Baseline coverage differs')
    require([(mode, round(effect['percent']['mean'], 2)) for mode, effect in profiles.items()] ==
            [('local', 18.8), ('modeled-link', 54.21)], 'Baseline lifecycle discrepancy')
    require(all(not solved and count == 24 for (_, _, solved), count in counts.items()) and len(counts) == 8,
            'Baseline arithmetic or workflow solved count differs')
    return {'first_solved': first, 'first_cases': 120, 'seven_removal_losses': losses, 'lifecycle': profiles,
            'exact_root_points': audit['root_points'], 'exact_leaf_points': audit['component_points'],
            'parity_accepts': parity, 'hard_family_counts': [{'family': family, 'arm': arm, 'solved': solved,
                                                              'cases': count}
                  for (family, arm, solved), count in sorted(counts.items())]}
