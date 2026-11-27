"""Fixed fused kernels. Descriptors are data and never turn into Python code."""

from .. import bounded_ir as ir
from ..computation import require
from .verification import FactorProof, FORM, MAGIC


def compile_factor(proof):
    require(isinstance(proof, FactorProof), 'Compilation requires a supported root')
    return descriptor(proof.contract, proof.root, proof.family, proof.layout, proof.table)


def descriptor(contract, root, family, layout, table):
    return MAGIC + bytes.fromhex(contract) + bytes.fromhex(root) + bytes((FORM[family], layout)) + table


def scan_kernel(table, layout):
    # Reset is specialized to one stage. With no reset, all masks preserve their input.
    shift_a, shift_b, shift_c, shift_d = (3 if i == layout else 0 for i in range(4))

    def execute(args):
        (i, j, k, l), start, reset = args
        mask = -reset
        a = table[((start & ~(mask & shift_a)) << 2) | i]
        b = table[((a & ~(mask & shift_b)) << 2) | j]
        c = table[((b & ~(mask & shift_c)) << 2) | k]
        d = table[((c & ~(mask & shift_d)) << 2) | l]
        return a, b, c, d
    return execute


def record_kernel(table, layout):
    polarity, merge = layout & 1, layout & 2

    def execute(args):
        left, right, tag = args
        if tag ^ polarity:
            right = (right >> 2) | ((right & 3) << 2)
        low = table[((left & 3) << 2) | (right & 3)]
        high = table[((left >> 2) << 2) | (right >> 2)]
        return low | ((table[(low << 2) | high] if merge else high) << 2)
    return execute


def activate_verified(contract, blob):
    """Internal activation after local verification of these exact immutable bytes."""
    factory = scan_kernel if contract.family == 'stream' else record_kernel
    return ir.checked(*contract.signature, factory(blob[70:], blob[69]))
