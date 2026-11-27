"""Build and test bounded typed proposals against public examples only."""

from dataclasses import dataclass
from itertools import islice, product

from . import bounded_ir as ir
from .bounded_contracts import Leaf, SCALAR_NAMES, SIGNATURES, prove_component, semantic_key
from .bounded_native import RULES
from .machine import digest

BUDGET = 96
A, B, C = (("arg", i) for i in range(3))
INITIAL = (A, B, *(("literal", i) for i in range(4)),
           *(ir.term(op, A, B) for op in ("max", "min", "xor", "and", "or", "sub")),
           ir.term("sub", B, A), ir.term("inv", A), ir.term("inv", B))


@dataclass(frozen=True)
class Problem:
    key: str
    family: str
    layout: int
    examples: tuple

    def structure(self, component):
        if self.family == "numeric":
            return component
        return ("scan" if self.family == "stream" else "record", self.layout, component, A, B, C)

    def root(self, component):
        return ir.Program(self.key, self.structure(component)).serialize()


def edits(rule):
    """Known semantics-preserving conversion from a conventional scalar to lookup."""
    evaluate = RULES[rule]
    return ("table2", "".join(str(evaluate(a, b)) for a, b in product(range(4), repeat=2)))


def syntax(operation):
    """Finite grammar with a shallow, type-driven expansion frontier."""
    if operation in ("cap", "low"):
        for wide in ("sum", "mul"):
            for args in ((A, B), (A, A), (B, B), (A, ("literal", 1)), (B, ("literal", 1))):
                yield ir.term(operation, ir.term(wide, *args))
        return
    if operation == "inv":
        for arg in INITIAL[6:]:
            yield ir.term(operation, arg)
        return
    atoms = (A, B, ir.term("max", A, B), ir.term("min", A, B),
             ir.term("xor", A, B), ir.term("and", A, B))
    for left, right in product(atoms, repeat=2):
        if left != right:
            yield ir.term(operation, left, right)


ORDERS = {
    "generic": ("inv", "low", "sub", "cap", "min", "max", "xor"),
    "compact": ("cap", "sub", "low", "min", "max", "inv", "xor"),
    "throughput": ("low", "min", "max", "cap", "sub", "inv", "xor"),
}


def proposals(problem, policy, inventory, prior=None, profile="generic"):
    if problem.family == "graph":
        if policy in ("fixed", "transform"):
            yield ("graph", "rows" if policy == "transform" else "edges", 2, A, B, C), None
            return
        modes = ("rows", "edges") if profile == "throughput" else ("edges", "rows")
        yield from ((("graph", mode, distance, A, B, C), None)
                    for distance in range(4) for mode in modes)
        return
    if policy == "transform":
        yield from ((edits(rule), None) for rule in SCALAR_NAMES)
        return
    if policy == "structural":
        yield from ((("ref", key), leaf) for key, leaf in inventory.items())
    yield from ((body, None) for body in INITIAL)
    if policy == "fixed":
        return
    order = ORDERS[profile]
    if prior in order:
        order = (prior, *(op for op in order if op != prior))
    # Interleave typed expansion branches so one prolific operator cannot exhaust the cap.
    branches = [iter(syntax(op)) for op in order]
    while branches:
        next_round = []
        for iterator in branches:
            body = next(iterator, None)
            if body is not None:
                yield body, None
                next_round.append(iterator)
        branches = next_round


def match(problem, body, leaf):
    deps = {} if leaf is None else {digest(leaf.blob): ir.scalar(leaf.blob)}
    form = body if problem.family == "graph" else problem.structure(body)
    form = ir.read(ir.component(form))["body"]
    inputs, output = SIGNATURES[problem.family]
    expected_type, execute = ir.Compiler(deps).build(form, inputs)
    if output != expected_type:
        raise ValueError("Search offered an ill-typed root")
    for point, truth in problem.examples:
        candidate = execute(point)
        if candidate != truth:
            return [point, truth, candidate]
    return None


class Enumerator:
    def __init__(self, problem, policy, inventory, prior=None, profile="generic", budget=BUDGET):
        self.problem = problem
        self.todo = islice(proposals(problem, policy, inventory, prior, profile), budget)
        self.tested = set()
        self.stats = {"attempts": 0, "unique": 0, "matches": 0, "refutations": []}

    def following(self):
        for body, leaf in self.todo:
            self.stats["attempts"] += 1
            if body in self.tested:
                continue
            self.tested.add(body)
            self.stats["unique"] += 1
            witness = match(self.problem, body, leaf)
            if witness is not None:
                if len(self.stats["refutations"]) < 4:
                    self.stats["refutations"].append([body, witness])
                continue
            self.stats["matches"] += 1
            if self.problem.family == "graph":
                return body, ir.Program(self.problem.key, body).serialize()
            return body, self.problem.root(body)
        return None


def search(problem, policy, inventory, prior=None, profile="generic", keep=1, budget=BUDGET):
    queue = Enumerator(problem, policy, inventory, prior, profile, budget)
    matches = []
    for _ in range(keep):
        result = queue.following()
        if result is None:
            break
        matches.append(result)
    return matches, queue.stats


def census(body, truth):
    blob = ir.component(body)
    proof = prove_component(blob, truth)
    baseline = {}
    for initial in INITIAL:
        fn = ir.scalar(ir.component(initial))
        prior = bytes(fn(p) for p in product(range(4), repeat=2))
        baseline[initial] = semantic_key(prior)
    equivalent_conventional = [rule for rule, fn in RULES.items()
                               if semantic_key(bytes(fn(*p) for p in product(range(4), repeat=2))) == proof["semantic"]]
    return Leaf(blob, truth), proof, {
        "structural_library_match": body in baseline,
        "semantic_library_match": proof["semantic"] in baseline.values(),
        "equivalent_conventional": equivalent_conventional,
    }
