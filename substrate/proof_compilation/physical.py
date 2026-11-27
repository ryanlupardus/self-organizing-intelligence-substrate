"""Matched source admission, destination activation, and fixed-kernel execution."""

from random import Random
from statistics import median

import exp006
from exp007 import _wire

from .. import bounded_ir as ir
from ..bounded_contracts import Authority, unpack_leaf, verify_root
from ..bounded_native import RULES, portable
from ..bounded_search import Problem, search
from ..bounded_study import activate, admit
from ..computation import require
from ..lifecycle import Cost
from ..machine import canonical_json, digest
from ..mobility import decode_wire
from .discovery import learn_inventory
from .lowering import activate_verified, compile_factor, descriptor
from .verification import FactorAuthority, FactorProof, verify_derivative


MODES = ('indexed', 'linked', 'factor', 'compiled', 'native')
SYNTH = MODES[1:4]
TRACE_LENGTH = 4096
SEEDS = (2003, 2011, 2017, 2027, 2029, 2039, 2053, 2063)


def proof_artifact(proof):
    return proof.evidence() if isinstance(proof, FactorProof) else proof


def full(authority, contract, wire, key, deps, timer):
    blob = timer.measure('root_wire_decode', decode_wire, wire, key)
    proofs, fetched = [], {}
    for child in ir.read(blob)['deps']:
        leaf = deps[child]
        proof, _ = timer.measure('leaf_verification', authority.leaf, child, leaf)
        proofs.append(proof)
        fetched[child] = leaf.blob
    return timer.measure('root_exhaustion', verify_root, contract, blob, fetched.__getitem__, portable, proofs)


def compiled_admit(contract, wire, key, timer):
    blob = timer.measure('root_wire_decode', decode_wire, wire, key)
    return timer.measure('compiled_obligation', verify_derivative, contract, blob)


def encode_leaves(deps):
    return {key: (digest(data), _wire(data)) for key, leaf in deps.items() for data in (leaf.serialize(),)}


def decode_leaves(envelopes):
    return {key: unpack_leaf(decode_wire(data, identity)) for key, (identity, data) in envelopes.items()}


def known_factor(contract, native):
    """A standing conventional provider using the same compact backend and trust rule."""
    operation = RULES[contract.rule]
    table = bytes(operation(a, b) for a in range(4) for b in range(4))
    return descriptor(contract.key, digest(native), contract.family, contract.layout, table)


def matched_mode(mode, contract, records, deps, curriculum, seed, trace, expected, source, destination, cache):
    clocks, proof_phases = Cost(), Cost()
    linked = records['linked']
    src = None
    proposals = 0
    if mode in SYNTH:
        examples = clocks.measure('observations', contract.examples, seed)
        problem = Problem(contract.key, contract.family, contract.layout, examples)
        solutions, stats = clocks.measure('discovery', search, problem, 'structural', curriculum)
        require(solutions and solutions[0][1] == linked, 'Did not re-synthesize the matched linked executable')
        proposals = stats['attempts']
        source_wire = clocks.measure('source_serialization', _wire, linked)
        if mode == 'linked':
            src = clocks.measure('source_proof', full, source, contract, source_wire, digest(linked), deps, proof_phases)
        else:
            src = clocks.measure('source_proof', source.admit, contract, source_wire, digest(linked),
                                 deps.__getitem__, proof_phases, False)
    blob = records.get(mode, linked)
    if mode == 'compiled':
        blob = clocks.measure('lowering', compile_factor, src)
    if mode in SYNTH:
        def retain():
            cache[contract.key] = (blob, canonical_json(proof_artifact(src)))
        clocks.measure('retention', retain)
        require(clocks.measure('lookup', cache.__getitem__, contract.key)[0] == blob, 'Retention mismatch')
    else:
        clocks.measure('lookup', records.__getitem__, mode)
    key = digest(blob)
    wire = clocks.measure('serialization', _wire, blob)
    dest_phases = Cost()
    envelopes = (clocks.measure('leaf_serialization', encode_leaves, deps)
                 if mode in ('linked', 'factor') else {})
    received = clocks.measure('leaf_wire_decode', decode_leaves, envelopes) if envelopes else {}
    if mode == 'compiled':
        installed = clocks.measure('destination_proof', compiled_admit, contract, wire, key, dest_phases)
        fn = clocks.measure('activation', activate_verified, contract, blob)
    elif mode == 'factor':
        installed = clocks.measure('destination_proof', destination.admit, contract, wire, key,
                                   received.__getitem__, dest_phases, False)
        fn = clocks.measure('activation', activate, contract, blob, received)
    else:
        installed = clocks.measure('destination_proof', full, destination, contract, wire, key, received, dest_phases)
        fn = clocks.measure('activation', activate, contract, blob, received)
    first = clocks.measure('first_request', fn, *trace[0])
    observed = clocks.measure('execution', lambda: tuple(fn(*p) for p in trace))
    require(first == expected[0] and observed == expected, 'Physical result incorrect')
    leaf_bytes = sum(len(leaf.serialize()) for leaf in deps.values()) if mode in ('linked', 'factor') else 0
    leaf_wire = sum(len(data) for _, data in envelopes.values())
    proof_bytes = len(canonical_json(proof_artifact(src))) if src is not None else 0
    return {'root': key, 'source_proof': proof_artifact(src), 'destination_proof': proof_artifact(installed),
            'wall': clocks.wall, 'cpu': clocks.cpu, 'leaf_and_root_source': proof_phases.wall,
            'leaf_and_root_destination': dest_phases.wall, 'proposals': proposals,
            'artifact_bytes': len(blob), 'package_bytes': len(blob) + leaf_bytes,
            'root_wire': len(wire), 'leaf_wire': leaf_wire, 'source_proof_bytes': proof_bytes,
            'dependency_keys': tuple(deps) if leaf_bytes else (), 'result': digest(canonical_json(observed))}, blob


def workload(fixtures, seed):
    generator = Random(seed)
    suite = list(fixtures)
    generator.shuffle(suite)
    for contract, records, deps in suite:
        order = list(MODES)
        generator.shuffle(order)
        trace = tuple(generator.choices(tuple(contract.points()), k=TRACE_LENGTH))
        yield contract, records, deps, order, trace


def trial(fixtures, seed, store):
    inventory, training = learn_inventory()
    authorities = {mode: (FactorAuthority(), FactorAuthority()) if mode in ('factor', 'compiled')
                   else (Authority(), Authority()) for mode in MODES}
    caches = {mode: {} for mode in MODES}
    rows = []
    for contract, records, deps, order, trace in workload(fixtures, seed):
        expected = tuple(contract.reference(*p) for p in trace)
        modes = {}
        for mode in order:
            modes[mode], blob = matched_mode(mode, contract, records, deps, inventory, seed, trace, expected,
                                             *authorities[mode], caches[mode])
            require(store(blob) == modes[mode]['root'], 'Artifact address changed')
        known = known_factor(contract, records['native'])
        verify_derivative(contract, known)
        require(modes['compiled']['root_wire'] == len(_wire(known)), 'Parity wire size differs')
        require(store(known) == digest(known), 'Conventional factor address changed')
        rows.append({'task': contract.identifier, 'order': order, 'trace': digest(canonical_json(trace)),
                     'requests': len(trace), 'arms': modes, 'known_factor': digest(known)})
    return {'seed': seed, 'rows': rows, 'training_wall': training.wall, 'training_cpu': training.cpu,
            'curriculum_bytes': sum(len(leaf.serialize()) for leaf in inventory.values())}


def audit(fixtures, block, load, checked):
    for recorded, fixture in zip(block['rows'], workload(fixtures, block['seed']), strict=True):
        contract, records, deps, order, trace = fixture
        require(recorded['task'] == list(contract.identifier) and recorded['order'] == order and
                recorded['trace'] == digest(canonical_json(trace)) and recorded['requests'] == len(trace),
                'Matched trace metadata changed')
        outcome = digest(canonical_json(tuple(contract.reference(*p) for p in trace)))
        known_key = recorded['known_factor']
        if ('known-factor', known_key) not in checked:
            known = load(known_key)
            require(known == known_factor(contract, records['native']), 'Conventional factor artifact changed')
            verify_derivative(contract, known)
            fn_known = activate_verified(contract, known)
            require(all(fn_known(*p) == contract.reference(*p) for p in contract.points()), 'Known factor differs')
            checked.add(('known-factor', known_key))
        for mode, row in recorded['arms'].items():
            blob = load(row['root'])
            require(digest(blob) == row['root'] and row['result'] == outcome and
                    row['root_wire'] == len(_wire(blob)) and row['artifact_bytes'] == len(blob),
                    'Measured executable mismatch')
            require(all(v >= 0 for phase in ('wall', 'cpu') for v in row[phase].values()), 'Invalid clock')
            if (mode, row['root']) in checked:
                continue
            checked.add((mode, row['root']))
            root = records.get(mode, records['linked'])
            if mode in ('factor', 'compiled'):
                src = FactorAuthority().prove(contract, root, deps.__getitem__, Cost(), False)
                require(canonical_json(src.evidence()) == canonical_json(row['source_proof']), 'Source proof differs')
                if mode == 'compiled':
                    require(compile_factor(src) == blob, 'Deterministic lowering differs')
                    verify_derivative(contract, blob, src)
                    require(verify_derivative(contract, blob) == row['destination_proof'], 'Compiled proof differs')
                    run = activate_verified(contract, blob)
                else:
                    require(src.evidence() == {**row['destination_proof'], 'dependencies': src.dependencies},
                            'Destination factor proof differs')
            if mode != 'compiled':
                require(root == blob, 'Source executable differs')
                used = deps if mode in ('factor', 'linked') else {}
                proof = admit(contract, blob, used, _wire)
                if mode != 'factor':
                    require(proof == row['destination_proof'], 'Independent exhaustive replay differs')
                    if mode == 'linked':
                        require(proof == row['source_proof'], 'Exhaustive source proof differs')
                run = activate(contract, blob, used)
            require(all(run(*p) == contract.reference(*p) for p in contract.points()), 'Exact service differs')


def summarize(blocks):
    def vectors(selected, mode, metric, unit=1):
        return [sum(r['arms'][mode]['wall'][metric] / unit for r in group) / len(group) for group in selected]

    summary = {}
    for family in ('all', 'stream', 'record'):
        selected = [[r for r in b['rows'] if family in ('all', r['task'][0])] for b in blocks]
        contrasts = (('compiled', 'indexed'), ('compiled', 'linked'), ('factor', 'linked'), ('compiled', 'factor'))
        cells = [r for group in selected for r in group]
        summary[family] = {
            'requests_per_arm': sum(r['requests'] for r in cells),
            'execution_ns_per_request': {a: median(vectors(selected, a, 'execution', TRACE_LENGTH)) for a in MODES},
            'execution_cpu_pooled_ns_per_request': {a: sum(r['arms'][a]['cpu']['execution'] for r in cells) /
                                                       sum(r['requests'] for r in cells) for a in MODES},
            'activation_ns': {a: median(vectors(selected, a, 'activation')) for a in MODES},
            'wire_bytes': {a: median(r['arms'][a]['root_wire'] + r['arms'][a]['leaf_wire'] for r in cells) for a in MODES},
            'physical_effects': {f'{a}/{b}': exp006.paired(vectors(selected, a, 'execution', TRACE_LENGTH),
                                                                vectors(selected, b, 'execution', TRACE_LENGTH))
                                 for a, b in contrasts},
            'source_proof_effect': exp006.paired(vectors(selected, 'factor', 'source_proof'),
                                                 vectors(selected, 'linked', 'source_proof')),
            'source_plus_destination_proof_ns': {a: median(sum(r['arms'][a]['wall'].get(k, 0) for k in
                                                            ('source_proof', 'destination_proof')) for r in cells)
                                                 for a in MODES},
            'lowering_ns': median(r['arms']['compiled']['wall']['lowering'] for r in cells),
        }
    return summary
