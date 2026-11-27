"""Independent artifact, port-contract, failure and transfer replay."""

import json

from . import authority, language, learning, search, study, tasks
from ..computation import require
from ..machine import canonical_json, digest


def replay(blocks, load, pilot=False):
    checked_roots, checked_leaves, compiled, transfers = {}, {}, {}, []
    accepted = failed = refuted = 0
    for block in blocks:
        checkers = {a: authority.Authority() for a in study.ARMS[1:]}
        origins = {a: {} for a in study.STRUCTURAL}
        for meta, task in study.plan(block['seed'], pilot):
            row = block['rows'][meta['episode']]
            require(all(row[k] == value for k, value in meta.items()), 'Episode schedule changed')
            sig, desired, key = task.signature, task.truth(), task.key()
            physical = block['physical'][task.name]
            if physical['compiled'] not in compiled:
                blob = load(physical['compiled'])
                authority.Authority().derivative(sig, key, blob, desired)
                compiled[physical['compiled']] = (task.name, sig.size)
                known = load(physical['proof']['artifact'])
                proof, _ = authority.Authority().root(sig, known, desired)
                require(proof == physical['proof'], 'Conventional-IR evidence changed')
            for arm in sorted(row['arms']):
                attempt = row['arms'][arm]
                checker = checkers[arm]
                require(tuple(attempt['inventory']) == tuple(checker.leaves), 'Learner inventory changed')
                for item in attempt['exact_rejections']:
                    blob = language.artifact(sig, language.tree(item['body']), key)
                    proof, witness = checker.root(sig, blob, desired)
                    require(proof is None and canonical_json(witness) == canonical_json(item['witness']),
                            'Rejected root witness was not reproducible')
                    refuted += 1
                admission = attempt['proof']
                if admission is None:
                    require(attempt['body'] is None and attempt['failure'] in
                            ('construct_budget', 'proof_budget', 'exhausted'), 'Missing failure')
                    failed += 1
                    continue
                accepted += 1
                body = language.tree(attempt['body'])
                root = load(admission['artifact'])
                require(root == language.artifact(sig, body, key) and len(root) == attempt['artifact_bytes'],
                        'Source artifact binding changed')
                require(attempt['compiled'] == physical['compiled'] and attempt['failure'] is None,
                        'Compiled parity or outcome changed')
                if admission['artifact'] not in checked_roots:
                    proof, witness = checker.root(sig, root, desired)
                    require(witness is None and proof == admission, 'Independent root proof changed')
                    executable = authority.compile_table(sig, key, body, checker.leaves)
                    require(executable == load(attempt['compiled']), 'Compiler output changed')
                    checked_roots[admission['artifact']] = (task.name, sig.size)
                elif admission['dependencies']:
                    checker.bind(sig, root, key)
                if admission['dependencies'] and meta['first'] and not meta['teaching']:
                    require(arm in study.STRUCTURAL, 'Unregistered retention arm')
                    source = {k: origins[arm][k] for k in admission['dependencies']}
                    public = task.observe(meta['sample_seed'])
                    baseline = remove_components(public, task, checker, admission['dependencies'], attempt['history'])
                    transfers.append({'seed': block['seed'], 'arm': arm, 'task': task.name, 'family': task.family,
                                      'attempts': attempt['attempts'], 'source': source,
                                      'wiring': tuple(n for n in learning.walk(body) if n[0] == 'call'),
                                      'removed_attempts': baseline['attempts'],
                                      'removed_solved': baseline['body'] is not None})
                retained = attempt['retention']
                if retained is None:
                    continue
                require(retained['origin'] == admission['artifact'], 'Retention has unproved ancestry')
                subtree, ports = language.tree(retained['subtree']), language.tree(retained['ports'])
                require(subtree in tuple(learning.walk(body))[1:] and ports in tuple(learning.cuts(subtree)),
                        'Component is outside the nominated interior cut')
                inputs, result = retained['signature']
                leaf_sig = language.Signature(tuple(inputs), result)
                require((tuple(learning.infer(p, sig, checker.leaves) for p in ports),
                         learning.infer(subtree, sig, checker.leaves)) == (leaf_sig.inputs, leaf_sig.output),
                        'Component port types differ')
                truth = checker.subrelation(admission, (subtree, ports), leaf_sig)
                leaf_blob = load(retained['leaf']['artifact'])
                fragment = learning.normalized(subtree, ports)
                require(truth.hex() == retained['truth'] and
                        learning.permuted_key(leaf_sig, truth) == retained['relations_without_port_order'] and
                        learning.operations(fragment) == retained['primitive_operations'] and
                        leaf_blob == language.artifact(leaf_sig, fragment, language.contract_key(leaf_sig, truth)) and
                        learning.essential(leaf_sig, truth) and not learning.equivalent_primitive(leaf_sig, truth),
                        'Retained behavior, novelty, or parameterization differs')
                cert = checker.certify(leaf_sig, leaf_blob, truth)
                require(cert.evidence() == retained['leaf'], 'Leaf certificate changed')
                checked_leaves[cert.key] = cert.signature.size
                origins[arm][cert.key] = {'task': task.name, 'family': task.family, 'episode': meta['episode']}
                if retained['evicted'] is not None:
                    del checker.leaves[retained['evicted']]
                    del origins[arm][retained['evicted']]
    return {'roots': checked_roots, 'root_points': sum(n for _, n in checked_roots.values()),
            'components': checked_leaves, 'component_points': sum(checked_leaves.values()),
            'compiled': compiled, 'compiled_points': sum(n for _, n in compiled.values()),
            'accepted_episodes': accepted, 'failed_episodes': failed, 'rejected_exact_proposals': refuted,
            'first_linked': transfers}


def remove_components(public, task, checker, removed, order):
    counterfactual = authority.Authority()
    counterfactual.leaves = {k: v for k, v in checker.leaves.items() if k not in removed}
    macros = tuple(search.Macro(v.key, v.signature, v.truth) for v in counterfactual.leaves.values())
    truth, key = task.truth(), task.key()

    def test(body):
        return counterfactual.root(task.signature, language.artifact(task.signature, body, key), truth)

    return search.solve(public, test, macros=macros, history=tuple(order))


def challenges():
    """Correctly typed wrong state, malformed wiring and verified wrong-leaf substitution."""
    check = authority.Authority()
    scalar = language.Signature(('w', 'w'), 'w')
    bodies = [('add', tasks.A, tasks.B), ('xor', tasks.A, tasks.B)]
    leaves = []
    for body, op in zip(bodies, ('add', 'xor'), strict=True):
        truth = bytes(authority.independent(op, p) for p in scalar.points())
        leaves.append(check.certify(scalar, language.artifact(scalar, body, language.contract_key(scalar, truth)), truth))
    cases = {}

    def root_case(name, sig, truth, candidate):
        key = language.contract_key(sig, truth)
        blob = language.artifact(sig, candidate, key)
        try:
            proof, mismatch = check.root(sig, blob, truth)
        except ValueError as error:
            cases[name] = {'artifact': digest(blob), 'blob': blob.hex(), 'error': str(error)}
        else:
            require(proof is None and mismatch is not None, 'Deliberate root unexpectedly admitted')
            cases[name] = {'artifact': digest(blob), 'blob': blob.hex(), 'witness': mismatch}

    first, second = leaves
    root_case('substitution_of_independently_verified_same_type_leaf', scalar, first.truth,
              ('call', second.key, tasks.A, tasks.B))
    root_case('wrong_arity', scalar, first.truth, ('call', first.key, tasks.A))
    root_case('distinct_port_types', scalar, first.truth, ('call', first.key, ('lit', 'b', 0), tasks.B))
    root_case('boolean_index', scalar, first.truth, ('call', first.key, ('arg', True), tasks.B))
    root_case('unknown_dependency', scalar, first.truth, ('call', 'a' * 64, tasks.A, tasks.B))
    task = next(t for t in tasks.held_out() if t.name == 'reset-prefix')
    first_state = ('xor', tasks.B, tasks.L)
    root_case('drops_reset', task.signature, task.truth(), tasks.pack(first_state, tasks.add(first_state, tasks.H)))
    correct = json.loads(language.artifact(scalar, ('call', first.key, tasks.A, tasks.B),
                                           language.contract_key(scalar, first.truth)))
    correct['dependencies'] = []
    malformed = canonical_json(correct)
    try:
        check.root(scalar, malformed, first.truth)
    except ValueError as error:
        cases['unlisted_dependency'] = {'artifact': digest(malformed), 'blob': malformed.hex(), 'error': str(error)}
    else:
        raise ValueError('Missing dependency declaration was accepted')
    poisoned = language.parity_blob(scalar, first.evidence()['contract'], second.truth)
    try:
        check.derivative(scalar, first.evidence()['contract'], poisoned, first.truth)
    except ValueError as error:
        cases['wrong_table_fresh_hash'] = {'artifact': digest(poisoned), 'blob': poisoned.hex(), 'error': str(error)}
    else:
        raise ValueError('Incorrect derivative was accepted')
    return cases


def alternative_decompositions():
    candidates = {
        'sum-difference-code': tasks.pack(tasks.add(tasks.L, tasks.H),
                                         tasks.add(tasks.H, tasks.sub(tasks.ZERO, tasks.L))),
        'mixed-bit-code': tasks.pack(tasks.x(tasks.H, tasks.sub(tasks.L, tasks.H)),
                                     tasks.both(tasks.H, tasks.L)),
        'rolling-mix': tasks.pack(tasks.x(tasks.B, tasks.sub(tasks.L, tasks.B)), tasks.mix(tasks.L, tasks.H)),
    }
    checked = {}
    for task in tasks.held_out():
        if task.name in candidates:
            proof, witness = authority.Authority().root(task.signature,
                            language.artifact(task.signature, candidates[task.name], task.key()), task.truth())
            require(proof is not None and witness is None, 'Proposed distinct decomposition failed')
            checked[task.name] = {'alternative': candidates[task.name], 'authored': task.conventional, 'proof': proof}
    return checked

