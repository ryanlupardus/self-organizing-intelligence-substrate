"""Independent proof rules for the recognized SOIS-010 scan and record contexts."""

from dataclasses import dataclass
from itertools import product

from .. import bounded_ir as ir
from ..bounded_contracts import Authority, math_reference, prove_component, verify_root
from ..bounded_native import portable
from ..computation import require
from ..machine import canonical_json, digest
from ..mobility import decode_wire


SYSTEM = 'sois-011-factor-proof-v1'
ARGUMENTS = [['arg', 0], ['arg', 1], ['arg', 2]]
MAGIC = b'S11\x01'
DERIVATIVE_SIZE = 4 + 32 + 32 + 2 + 16
FORM = {'stream': 1, 'record': 2}


def obligation(contract):
    """Project the independently defined contract onto all transition inputs."""
    return bytes(math_reference(contract.rule, a, b) for a, b in product(range(4), repeat=2))


@dataclass(frozen=True)
class FactorProof:
    contract: str
    root: str
    family: str
    layout: int
    table: bytes
    dependencies: tuple
    point_count: int

    def evidence(self):
        return {'backend': SYSTEM, 'contract': self.contract, 'artifact': self.root,
                'family': self.family, 'layout': self.layout, 'factor_truth': digest(self.table),
                'dependencies': self.dependencies, 'covered_root_points': self.point_count}


class FactorAuthority:
    def __init__(self, capacity=8):
        self.leaves = Authority(capacity)

    def admit(self, contract, wire, key, fetch, timer, allow_fallback=True):
        blob = timer.measure('root_wire_decode', decode_wire, wire, key)
        return self.prove(contract, blob, fetch, timer, allow_fallback)

    def prove(self, contract, blob, fetch, timer, allow_fallback=True):
        item, leaf, child = timer.measure('root_structure', inspect, contract, blob, fetch)
        table = timer.measure('root_obligation', obligation, contract) if item else None
        if item and (leaf is None or leaf.truth == table):
            if leaf is None:
                timer.measure('leaf_verification', prove_component, ir.component(item[2]), table)
            else:
                timer.measure('leaf_verification', self.leaves.leaf, child, leaf)
            return FactorProof(contract.key, digest(blob), contract.family, contract.layout, table,
                               () if child is None else ((child, digest(leaf.truth)),),
                               2048 if contract.family == 'stream' else 512)
        require(allow_fallback, 'No factor proof for this root context or leaf truth')
        def checked_leaf(key):
            leaf = fetch(key)
            timer.measure('leaf_verification', self.leaves.leaf, key, leaf)
            return leaf.blob
        return verify_root(contract, blob, checked_leaf, portable)


def inspect(contract, blob, fetch):
    header = ir.read(blob)
    require(set(header) == {'schema', 'contract', 'deps', 'body'} and
            header['schema'] == 'sois-010-program' and header['contract'] == contract.key and
            canonical_json(header) == blob, 'Noncanonical or mismatched root')
    expr = header['body']
    keys = ir.wire_dependencies(expr)
    require(header['deps'] == list(keys) and len(keys) <= ir.MAX_DEPS, 'Dependency manifest mismatch')
    heads = {'stream': 'scan', 'record': 'record'}
    if (contract.family not in heads or type(expr) is not list or len(expr) != 6 or
            expr[0] != heads[contract.family] or not ir.literal(expr[1], 4) or
            expr[1] != contract.layout or canonical_json(expr[3:]) != canonical_json(ARGUMENTS) or
            type(expr[2]) is not list or not expr[2]):
        return None, None, None
    if expr[2][0] != 'ref':
        if keys:
            return None, None, None
        return expr, None, None
    child, = keys
    leaf = fetch(child)
    require(digest(leaf.blob) == child, 'Dependency content mismatch')
    return expr, leaf, child


def verify_derivative(contract, blob, source=None):
    """Receiver checks the entire template descriptor against its own contract.

    Without a source proof the origin root field is an unendorsed provenance claim.
    It has no influence on derivative semantics; an optional local proof binds it.
    """
    require(type(blob) is bytes and len(blob) == DERIVATIVE_SIZE and blob[:4] == MAGIC and
            blob[4:36].hex() == contract.key, 'Invalid compiled contract envelope')
    root, family, layout, table = blob[36:68].hex(), blob[68], blob[69], blob[70:]
    require(contract.family in FORM and (family, layout) == (FORM[contract.family], contract.layout),
            'Compiled template or parameter mismatch')
    require(table == obligation(contract), 'Compiled factor violates its independent contract')
    if source is not None:
        require(isinstance(source, FactorProof) and
                (source.contract, source.root, source.family, source.layout, source.table) ==
                (contract.key, root, contract.family, layout, table), 'Compilation lineage mismatch')
    return {'backend': SYSTEM, 'artifact': digest(blob), 'contract': contract.key,
            'factor_truth': digest(table), 'declared_root': root,
            'verified_source_binding': source is not None, 'covered_root_points':
                2048 if contract.family == 'stream' else 512}
