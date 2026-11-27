"""Separate-process exact admission and evidence replay without the proposer."""

import argparse
from collections import Counter
from pathlib import Path

import exp006
import exp008
from substrate.computation import require
from substrate.machine import canonical_json, digest
from substrate.structure_discovery import authority, language


ROOT = Path(__file__).resolve().parents[2]
FROZEN = ROOT / 'evidence-replication/frozen-001'
UPSTREAM = ROOT / 'evidence-012/held-out-002'


def contracts():
    return {row['id']: (language.Signature(tuple(row['inputs']), row['output']), bytes.fromhex(row['truth']))
            for row in exp006.read(FROZEN / 'catalogue.json')['tasks']}


def initial(load):
    checker = authority.Authority()
    for ep in exp006.read(UPSTREAM / 'episodes-3011.json.gz')['rows']:
        item = ep['arms']['structural']['retention']
        if item:
            key = item['leaf']['artifact']
            blob = load(key)
            expected = bytes.fromhex(item['truth'])
            inputs, output = item['signature']
            leaf = checker.certify(language.Signature(tuple(inputs), output), blob, expected)
            require(leaf.evidence() == item['leaf'], 'Historical leaf proof mismatch')
            if item['evicted']:
                del checker.leaves[item['evicted']]
    return checker.leaves


def walk(expr):
    for branch in language.children(expr):
        yield branch
        yield from walk(branch)


def check_trace(checker, row, sig, truth, key, counts):
    for item in row['exact_rejections']:
        expr = language.tree(item['body'])
        proof, witness = checker.root(sig, language.artifact(sig, expr, key), truth)
        require(proof is None and canonical_json(witness) == canonical_json(item['witness']),
                'Recorded exact counterexample differs')
        counts['rechecked_exact_rejections'] += 1
    if (failure := row['sample_witness']) is not None:
        point, wanted, got = failure['witness']
        expr = checker.bind(sig, language.artifact(sig, language.tree(failure['body']), key), key)
        require(wanted != got and wanted == authority.select(point, sig, truth) and
                got == checker.output(expr, tuple(point)), 'Recorded sample mismatch differs')
        counts['rechecked_sample_mismatches'] += 1


def recheck_ablation(checker, row, signature, truth, key, counts):
    limited = authority.Authority()
    limited.leaves = {name: checker[name] for name in row['inventory']}
    check_trace(limited, row, signature, truth, key, counts)
    counts['ablation_episodes'] += 1
    if row['body'] is None:
        require(bool(row['failure']), 'Missing ablation failure')
        counts['ablation_failed'] += 1
        return
    blob = language.artifact(signature, language.tree(row['body']), key)
    proof, witness = limited.root(signature, blob, truth)
    require(proof and witness is None, 'Ablation program is not exact')
    counts['ablation_root_points'] += signature.size
    counts['ablation_accepted'] += 1


def recheck_source(checker, row, sig, truth, key, compact, load, unique, frontier, counts):
    require(row['inventory'] == list(checker.leaves), 'Unexpected authority inventory at proposal time')
    check_trace(checker, row, sig, truth, key, counts)
    if (accepted := row['proof']) is None:
        require(row['body'] is None and bool(row['failure']) and 'compiled' not in row, 'Invalid failure record')
        counts['failed_search_episodes'] += 1
        return
    blob = load(accepted['artifact'])
    body = language.tree(row['body'])
    require(language.artifact(sig, body, key) == blob and row['compiled'] == compact, 'Source/derivative changed')
    proof, witness = checker.root(sig, blob, truth)
    require(proof == accepted and witness is None, 'Source root proof changed')
    packed = authority.compile_table(sig, key, body, checker.leaves)
    require(packed == load(compact), 'Compiled bytes differ from exact conventional backend')
    unique['roots'][accepted['artifact']] = sig.size
    counts['search_root_points_including_repeats'] += sig.size
    counts['accepted_search_episodes'] += 1
    if row['reused_root_proof']:
        require(frontier.get(key) == accepted['artifact'], 'Cache reuse has no earlier binding')
        counts['complete_root_reuses'] += 1
    frontier[key] = accepted['artifact']
    retained = row['retention']
    if retained is None:
        return
    require(retained['origin'] == proof['artifact'], 'Leaf extraction is bound to the wrong root')
    subtree, ports = language.tree(retained['subtree']), language.tree(retained['ports'])
    require(subtree in set(walk(body)) and set(ports) <= set(walk(subtree)), 'Claimed interior cut is absent')
    types, output = retained['signature']
    signature = language.Signature(tuple(types), output)
    expected = bytes.fromhex(retained['truth'])
    require(expected == checker.subrelation(proof, (subtree, ports), signature), 'Interior contract was altered')
    new = checker.certify(signature, load(retained['leaf']['artifact']), expected)
    require(new.evidence() == retained['leaf'], 'Leaf proof differs')
    unique['leaves'][new.key] = signature.size
    counts['new_leaf_admissions'] += 1
    if retained['evicted']:
        del checker.leaves[retained['evicted']]


def negative_cases(suite, historical):
    checker = authority.Authority()
    checker.leaves.update(historical)
    sig, truth = suite['n03']
    key = language.contract_key(sig, truth)
    binary = next(iter(historical))
    a, b = ('arg', 0), ('arg', 1)
    wrong = ('call', binary, a, b)
    proof, witness = checker.root(sig, language.artifact(sig, wrong, key), truth)
    require(proof is None and witness, 'Incorrect certified substitution accepted')
    cases = {'valid_leaf_wrong_relation': witness}
    invalid = {'wrong_types': ('lo', a), 'uncertified_leaf': ('call', '0' * 64, a, b),
               'invalid_port': ('sub', ('arg', 2), b)}
    for tag, body in invalid.items():
        try:
            checker.root(sig, language.artifact(sig, body, key), truth)
        except ValueError as error:
            cases[tag] = str(error)
        else:
            raise ValueError(f'Malformed challenge accepted: {tag}')
    compiled = language.parity_blob(sig, key, truth)
    corrupted = compiled[:-1] + bytes((compiled[-1] ^ 1,))
    try:
        authority.Authority().derivative(sig, key, corrupted, truth)
    except ValueError as error:
        cases['mutated_table_fresh_hash'] = {'artifact': digest(corrupted), 'error': str(error), 'blob': corrupted.hex()}
    else:
        raise ValueError('Fresh authority accepted a rehashed corrupt artifact')
    return cases


def independent(path):
    manifest = path / 'manifest.json'
    require(exp006.directory_manifest(path) == exp006.read(manifest), 'Measurement manifest differs')
    suite = contracts()
    seen, unique = set(), {'roots': {}, 'leaves': {}, 'derivatives': {}, 'conventional': {}}
    counts = Counter()

    def load(key):
        seen.add(key)
        return exp008.read_object(path, key)

    historical = initial(load)
    unique['leaves'].update({name: leaf.signature.size for name, leaf in historical.items()})
    environment = exp006.read(path / 'environment.json')
    for seed in environment['seeds']:
        block = exp006.read(path / f'episodes-{seed}.json.gz')
        require(set(block['physical']) == set(suite), 'Incomplete conventional portfolio')
        for task, measures in block['physical'].items():
            sig, truth = suite[task]
            key = language.contract_key(sig, truth)
            checker, compact = authority.Authority(), measures['compiled']
            if compact not in unique['derivatives']:
                checker.derivative(sig, key, load(compact), truth)
                unique['derivatives'][compact] = sig.size
            accepted = measures['proof']
            if accepted['artifact'] not in unique['conventional']:
                proof, witness = checker.root(sig, load(accepted['artifact']), truth)
                require(proof == accepted and witness is None, 'Conventional source mismatch')
                unique['conventional'][proof['artifact']] = sig.size
        checkers, prior = {}, {}
        for ep in block['rows']:
            task = ep['task']
            sig, truth = suite[task]
            key = language.contract_key(sig, truth)
            compact = block['physical'][task]['compiled']
            if ep['first']:
                variants = ep['ablations']
                recheck_ablation(historical, variants['frozen_historical_only'], sig, truth, key, counts)
            for arm in ep['order']:
                if arm not in checkers:
                    checkers[arm] = authority.Authority()
                    if arm in ('combined', 'structural'):
                        checkers[arm].leaves.update(historical)
                    prior[arm] = {}
                checker = checkers[arm]
                if ep['first']:
                    for alternate in variants.get(arm, {}).values():
                        recheck_ablation(checker.leaves, alternate, sig, truth, key, counts)
                recheck_source(checker, ep['arms'][arm], sig, truth, key, compact, load, unique, prior[arm], counts)
    require(seen == {p.name for p in (path / 'objects').iterdir()}, 'Unvisited content-addressed objects')
    return {'measurement_manifest_hash': digest(manifest.read_bytes()), 'counts': counts,
            'proofs': {name: {'artifacts': len(entries), 'exact_points': sum(entries.values()), 'objects': entries}
                       for name, entries in unique.items()}, 'challenges': negative_cases(suite, historical),
            'source': digest(Path(__file__).read_bytes()), 'objects_checked': len(seen)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('measurements', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    result = independent(args.measurements)
    if args.output.exists():
        require(canonical_json(result) == canonical_json(exp006.read(args.output)), 'Independent replay differs')
    else:
        exp006.write(args.output, result)
    print(f'Checked {result["objects_checked"]} objects and {result["counts"]["accepted_search_episodes"]} admissions.')


if __name__ == '__main__':
    main()
