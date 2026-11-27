"""Bounded word-expression synthesis from logical transitions alone."""

from dataclasses import dataclass, field
from functools import cached_property
from itertools import chain, combinations, combinations_with_replacement, product
from time import perf_counter_ns

from .computation import Component, Program, children, dependencies, expand, node, verify_component
from .machine import digest


BUDGET = 3200
MAX_TREE = 7
MAX_LIBRARY = 24
CONSTANTS = (0, 1, 3, 7, 8, 15)
ORDERS = {
    "generic": ("and", "or", "xor", "add"),
    "compact": ("xor", "add", "and", "or"),
    "compute": ("or", "and", "add", "xor"),
}


@dataclass(frozen=True)
class Lanes:
    """A separate SIMD-style integer semantics for the search oracle."""
    count: int

    @cached_property
    def low(self):
        return int.from_bytes(b"\x0f" * self.count, "little")

    @cached_property
    def ones(self):
        return self.low // 15

    def pack(self, values):
        return int.from_bytes(bytes(values), "little")

    def literal(self, value):
        return self.ones * value

    def apply(self, op, args):
        if op == "rot":
            a = args[0]
            return ((a << 1) & self.low) | ((a & self.literal(8)) >> 3)
        a, b = args[:2]
        if op == "add":
            return (a + b) & self.low
        if op == "xor":
            return a ^ b
        if op == "and":
            return a & b
        if op == "or":
            return a | b
        if op == "eq":
            high = self.ones << 4
            return ((~((high | (a ^ b)) - self.ones) & high) >> 4) * 15
        if op == "if":
            return (a & b) | ((a ^ self.low) & args[2])
        raise ValueError(f"Unknown search operation {op}")

    def calculate(self, expr, arguments):
        op = expr[0]
        if op == "arg":
            return arguments[expr[1]]
        if op == "lit":
            return self.literal(expr[1])
        args = tuple(self.calculate(c, arguments) for c in children(expr))
        if op == "table":
            data = tuple(int(c, 16) for c in expr[1])
            columns = [a.to_bytes(self.count, "little") for a in args]
            output = []
            for values in zip(*columns):
                index = 0
                for value in values:
                    index = 16 * index + value
                output.append(data[index])
            return self.pack(output)
        return self.apply(op, args)


def truth_body(expr, arity):
    points = tuple(product(range(16), repeat=arity))
    lanes = Lanes(len(points))
    return lanes.calculate(expr, tuple(lanes.pack(col) for col in zip(*points))).to_bytes(len(points), "little")


def initial_library():
    a, b = ("arg", 0), ("arg", 1)
    terms = [Component(2, expr) for expr in (a, b, *(("lit", k) for k in range(16)),
                                             node("rot", a), node("rot", b),
                                             *(node(op, a, b) for op in ORDERS["generic"]))]
    terms.extend(Component(1, expr) for expr in (a, node("rot", a), *(("lit", k) for k in range(16))))
    return tuple(terms)


def equivalence_key(arity, truth):
    """Compare typed total functions exactly, also identifying parameter swaps."""
    if arity == 2:
        transposed = bytes(truth[16 * b + a] for a, b in product(range(16), repeat=2))
        truth = min(truth, transposed)
    return arity, digest(truth)


def novelty(component, truth, library):
    structural = any(component == item for item in library)
    semantic = any(equivalence_key(item.arity, truth_body(item.expression, item.arity))
                   == equivalence_key(component.arity, truth) for item in library)
    return {"level": "C" if not (structural or semantic) else "B",
            "structural_sha256": digest(component.serialize()), "semantic_sha256": equivalence_key(component.arity, truth)[1],
            "structural_initial_match": structural, "semantic_initial_match": semantic}


@dataclass
class Library:
    """Local bounded inventory with independently verified component insertion."""
    entries: dict = field(default_factory=dict)
    solutions: dict = field(default_factory=dict)
    ordering: dict = field(default_factory=dict)

    def admit(self, component, truth, provenance):
        proof = verify_component(component.serialize(), truth)
        assessment = novelty(component, truth, initial_library())
        if assessment["level"] != "C" or len(self.entries) >= MAX_LIBRARY:
            return None
        if any(entry["novelty"]["semantic_sha256"] == assessment["semantic_sha256"] and
               entry["component"].arity == component.arity for entry in self.entries.values()):
            return None
        self.entries[component.key] = {"component": component, "truth": truth, "provenance": provenance,
                                       "proof": proof, "novelty": assessment}
        return component.key

    def fetch(self, key):
        item = self.entries[key]
        return item["component"].serialize(), item["truth"]


def observations(contract):
    machine = contract.machine
    columns = {symbol: i for i, symbol in enumerate(machine.outputs)}
    points, fields = [], [[], [], []]
    for state, row in enumerate(machine.rows):
        for column, (target, output) in enumerate(row):
            points.append((state & 15, column, state >> 4))
            for target_column, value in zip(fields, (target & 15, target >> 4, columns[output])):
                target_column.append(value)
    return points, fields


def projected_table(points, target):
    """Determine the smallest coordinate support that specifies every observation."""
    for arity in range(4):
        for indices in combinations(range(3), arity):
            values = {}
            for point, value in zip(points, target):
                key = tuple(point[index] for index in indices)
                if values.setdefault(key, value) != value:
                    break
            else:
                if not indices:
                    return ("lit", target[0]), indices, 1
                domain = product(range(16), repeat=arity)
                return ("table", "".join(format(values.get(key, 0), "x") for key in domain),
                        *(("arg", i) for i in indices)), indices, len(values)
    raise AssertionError("Transition contract is not a function")


def factored(contract):
    points, fields = observations(contract)
    return Program(contract.key, tuple(projected_table(points, target)[0] for target in fields))


def _offer_macro(lanes, terminal, available):
    for key, expr, arity in available:
        for indices in product(range(len(terminal)), repeat=arity):
            values = tuple(terminal[index][0] for index in indices)
            args = tuple(terminal[index][1] for index in indices)
            yield lanes.calculate(expr, values), ("call", key, *args)


def _proposals(levels, size, lanes, operators):
    for value, expr in levels.get(size - 1, ()):
        yield lanes.apply("rot", (value,)), node("rot", expr)
    for left_size in range(1, (size + 1) // 2):
        right_size = size - 1 - left_size
        left, right = levels.get(left_size, ()), levels.get(right_size, ())
        pairs = combinations_with_replacement(left, 2) if left_size == right_size else product(left, right)
        for (a, first), (b, second) in pairs:
            for op in operators:
                yield lanes.apply(op, (a, b)), node(op, first, second)
    # Restricted conditional enumeration over terminal guards and small branches.
    # The IR admits other typed conditionals as well.
    if size == 6:
        atoms = levels[1][:6]
        for (a, first), (b, second) in combinations(atoms, 2):
            mask = lanes.apply("eq", (a, b))
            for (x, yes), (y, no) in product(atoms, repeat=2):
                value = lanes.apply("if", (mask, x, y))
                yield value, node("if", node("eq", first, second), yes, no)


def solve_field(points, target, available, profile, budget, prior=None):
    lanes = Lanes(len(points))
    goal = lanes.pack(target)
    variables = [(lanes.pack(column), ("arg", i)) for i, column in enumerate(zip(*points))]
    literals = [(lanes.literal(value), ("lit", value)) for value in CONSTANTS]
    levels, seen = {}, set()
    attempts = duplicates = macro_attempts = 0
    operators = ORDERS[profile]
    if prior in operators:
        operators = (prior, *(op for op in operators if op != prior))

    def outcome(expr, reason):
        return expr, {"queries": attempts, "unique": len(seen), "duplicates": duplicates,
                      "macro_queries": macro_attempts, "termination": reason}

    for size in range(1, MAX_TREE + 1):
        keep = levels[size] = []
        if size == 1:
            candidates = chain(variables, literals, _offer_macro(lanes, variables, available))
        else:
            candidates = _proposals(levels, size, lanes, operators)
            if size == 2 and available:
                intermediate = [term for term in levels[1] if term[1][0] == "call"]
                pairs = product(variables + literals, intermediate)
                nested = ((lanes.calculate(expr, args), ("call", key, *forms))
                          for left, right in pairs
                          for first, second in ((left, right), (right, left))
                          for args, forms in [((first[0], second[0]), (first[1], second[1]))]
                          for key, expr, arity in available if arity == 2)
                candidates = chain(nested, candidates)
        for value, expr in candidates:
            if attempts >= budget:
                return outcome(None, "query-cap")
            attempts += 1
            macro_attempts += expr[0] == "call"
            if value in seen:
                duplicates += 1
                continue
            seen.add(value)
            if value == goal:
                return outcome(expr, "exact-field-match")
            keep.append((value, expr))
    return outcome(None, "tree-cap")


def _walk(expr):
    yield expr
    for child in children(expr):
        yield from _walk(child)


def _remap(expr, indices):
    if expr[0] == "arg":
        return "arg", indices.index(expr[1])
    sub = children(expr)
    if not sub:
        return expr
    return node(*expr[:-len(sub)], *(_remap(c, indices) for c in sub))


def extraction(points, program, library):
    """Extract arithmetic subtrees with a fully exercised two-parameter domain."""
    available = {key: item["component"] for key, item in library.entries.items()}
    proposals = {}
    rejected_boundaries = 0
    for expr in program.fields:
        for sub in _walk(expand(expr, available)):
            if sub[0] not in ORDERS["generic"] + ("rot", "if"):
                continue
            nodes = tuple(_walk(sub))
            indices = sorted({value for op, *rest in nodes if op == "arg" for value in rest})
            if len(nodes) < 4 or len(indices) != 2:
                continue
            domain = {(point[indices[0]], point[indices[1]]) for point in points}
            if len(domain) != 256:
                rejected_boundaries += 1
                continue
            component = Component(2, _remap(sub, indices))
            proposals[component.key] = component
    return tuple(proposals.values()), rejected_boundaries


def discover(contract, library, profile="generic", budget=BUDGET, use_macros=True):
    points, fields = observations(contract)
    available = [(key, entry["component"].expression, entry["component"].arity)
                 for key, entry in library.entries.items()] if use_macros else []
    results, metrics = [], []
    started = perf_counter_ns()
    for index, target in enumerate(fields):
        projected, support, covered = projected_table(points, target)
        expression, stats = solve_field(points, target, available, profile, budget, library.ordering.get(index))
        if expression is None:
            expression = projected
        if profile == "compute" and projected[0] == "table" and len(support) == 1:
            expression = projected
        results.append(expression)
        metrics.append({**stats, "position": index, "projection": list(support), "covered": covered,
                        "lowering": expression[0]})
    program = Program(contract.key, tuple(results))
    return program, {"elapsed_ns": perf_counter_ns() - started, "fields": metrics,
                     "dependencies": list(dependencies(program.fields)), "profile": profile, "budget": budget}


def inline_program(program, library):
    components = {key: item["component"] for key, item in library.entries.items()}
    return Program(program.contract_key, tuple(expand(expr, components) for expr in program.fields))
