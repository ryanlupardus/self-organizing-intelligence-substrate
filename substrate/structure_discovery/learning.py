"""Bounded retention of independently checked, parameterized interior relations."""

from collections import Counter
from itertools import permutations

from . import search
from .language import PRIMITIVES, Signature, WIDTH, artifact, body_size, children, contract_key
from ..computation import require
from ..machine import digest


def walk(expr):
    yield expr
    for child in children(expr):
        yield from walk(child)


def infer(expr, signature, leaves):
    op = expr[0]
    if op == 'arg':
        return signature.inputs[expr[1]]
    if op == 'lit':
        return expr[1]
    if op == 'call':
        return leaves[expr[1]].signature.output
    return PRIMITIVES[op].output


def cuts(expr):
    """Ordered deterministic cuts, including field ports and computed child ports."""
    def ports(node, stop):
        if node in stop or node[0] == 'arg':
            return (node,)
        return tuple(port for child in children(node) for port in ports(child, stop))

    computed = tuple(c for c in children(expr) if len(children(c)) > 0)
    for stop in (tuple(n for n in walk(expr) if n[0] in ('lo', 'hi') and n[1][0] == 'arg'),
                 (), *((n,) for n in computed)):
        found = tuple(dict.fromkeys(ports(expr, stop)))
        if 2 <= len(found) <= 3:
            yield found


def normalized(expr, ports):
    if expr in ports:
        return 'arg', ports.index(expr)
    if expr[0] == 'lit':
        return expr
    return expr[0], *(normalized(c, ports) for c in children(expr))


def operations(expr):
    return sum(n[0] not in ('arg', 'lit') for n in walk(expr))


def equivalent_primitive(signature, truth):
    for op in PRIMITIVES.values():
        if op.output != signature.output or len(op.inputs) != len(signature.inputs):
            continue
        for order in permutations(range(len(op.inputs))):
            if tuple(signature.inputs[i] for i in order) == op.inputs and truth == bytes(
                    op.apply(*(p[i] for i in order)) for p in signature.points()):
                return True
    return False


def essential(signature, truth):
    rows = tuple(zip(signature.points(), truth, strict=True))
    for omitted in range(len(signature.inputs)):
        seen = {}
        for point, value in rows:
            projected = point[:omitted] + point[omitted + 1:]
            if projected in seen and seen[projected] != value:
                break
            seen[projected] = value
        else:
            return False
    return True


def permuted_key(signature, truth):
    points = tuple(signature.points())
    values = dict(zip(points, truth, strict=True))
    encodings = [bytes(values[tuple(p[i] for i in order)] for p in points)
                 for order in permutations(range(len(signature.inputs)))
                 if tuple(signature.inputs[i] for i in order) == signature.inputs]
    return contract_key(signature, min(encodings))


def extract(signature, expr, root_proof, checker, current):
    """Learn from proper interior cuts with independent extensional port contracts."""
    require(digest(artifact(signature, expr, root_proof['contract'])) == root_proof['artifact'],
            'Extraction root does not match admission')
    subtrees = Counter(node for child in children(expr) for node in walk(child)
                       if node[0] not in ('arg', 'lit', 'call'))
    ranked = []
    for node, repetitions in subtrees.items():
        for ports in dict.fromkeys(cuts(node)):
            # Older dependencies remain proof-reusable at roots. This library admits
            # standalone portable fragments, so extraction does not nest dependencies.
            if any(n[0] == 'call' and n not in ports for n in walk(node)):
                continue
            fragment = normalized(node, ports)
            length = operations(fragment)
            if not 2 <= length <= 5 or any(n[0] == 'call' for n in walk(fragment)):
                continue
            types = tuple(infer(p, signature, checker.leaves) for p in ports)
            cardinality = 1 << sum(WIDTH[t] for t in types)
            if cardinality > 64:
                continue
            output = infer(node, signature, checker.leaves)
            rank = (-(length - 1) * repetitions, body_size(fragment))
            ranked.append((rank, node, ports, Signature(types, output), fragment))
    already = {permuted_key(c.signature, c.truth) for c in current}
    for _, node, ports, sig, fragment in sorted(ranked, key=lambda item: item[0])[:12]:
        truth = checker.subrelation(root_proof, (node, ports), sig)
        identity = permuted_key(sig, truth)
        if identity in already or not essential(sig, truth) or equivalent_primitive(sig, truth):
            continue
        blob = artifact(sig, fragment, contract_key(sig, truth))
        certificate = checker.certify(sig, blob, truth)
        return certificate, {'origin': root_proof['artifact'], 'subtree': node, 'ports': ports,
                             'primitive_operations': operations(fragment),
                             'relations_without_port_order': identity, 'leaf': certificate.evidence(),
                             'signature': sig.wire(), 'truth': truth.hex()}
    return None


class Library:
    def __init__(self):
        self.components = {}
        self.complete = {}
        self.recent_ops = ()

    def macros(self):
        return tuple(search.Macro(item.key, item.signature, item.truth) for item in self.components.values())

    def keep(self, certificate, checker):
        self.components[certificate.key] = certificate
        evicted = None
        if len(self.components) > search.LIBRARY:
            evicted = next(iter(self.components))
            del self.components[evicted]
            del checker.leaves[evicted]
        return evicted

    def complete_keep(self, token, entry):
        self.complete[token] = entry
        if len(self.complete) > search.ROOT_CACHE:
            del self.complete[next(iter(self.complete))]

    def update_order(self, expr):
        heads = Counter(n[0] for n in walk(expr) if n[0] in PRIMITIVES)
        self.recent_ops = tuple(n for n, _ in heads.most_common(4))

    def sizes(self):
        return (sum(len(c.blob) + len(c.truth) for c in self.components.values()) +
                sum(len(record['root']) + len(record['compiled']) for record in self.complete.values()))

