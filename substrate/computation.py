"""Typed, finite expression artifacts and an independent exact admission gate."""

from dataclasses import dataclass
from itertools import product
import json
import operator

from .machine import Machine, canonical_json, digest, equivalent


WORD = 16
MAX_BYTES = 32_768
MAX_NODES = 256
MAX_DEPTH = 16
MAX_DEPS = 12
COMMUTATIVE = frozenset(("and", "or", "xor", "add", "eq"))
OPS = {
    "and": (("W", "W"), "W", operator.and_),
    "or": (("W", "W"), "W", operator.or_),
    "xor": (("W", "W"), "W", operator.xor),
    "add": (("W", "W"), "W", lambda a, b: (a + b) & 15),
    "rot": (("W",), "W", lambda a: ((a << 1) | (a >> 3)) & 15),
    "eq": (("W", "W"), "B", operator.eq),
    "if": (("B", "W", "W"), "W", lambda test, a, b: a if test else b),
}


def node(op, *args):
    if op in COMMUTATIVE:
        args = tuple(sorted(args))
    return (op, *args)


def address(value):
    return type(value) is str and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _typed(raw, arity, components, limits, depth=0):
    limits[0] += 1
    require(depth <= MAX_DEPTH and limits[0] <= MAX_NODES, "Expression exceeds bounds")
    require(type(raw) is list and raw and type(raw[0]) is str, "Expression must be an opcode array")
    op, *args = raw
    if op in ("arg", "lit"):
        limit = arity if op == "arg" else WORD
        require(len(args) == 1 and type(args[0]) is int and 0 <= args[0] < limit, "Invalid operand")
        return (op, args[0]), "W"
    if op == "table":
        require(len(args) >= 2 and len(args) <= 4 and type(args[0]) is str, "Invalid lookup shape")
        require(len(args[0]) == WORD ** (len(args) - 1) and
                all(c in "0123456789abcdef" for c in args[0]), "Invalid lookup data")
        prefix, children, signatures, result = (args[0],), args[1:], ("W",) * (len(args) - 1), "W"
    elif op == "call":
        require(args and address(args[0]) and args[0] in components, "Unknown component")
        prefix, children, signatures, result = (args[0],), args[1:], ("W",) * components[args[0]].arity, "W"
    else:
        require(op in OPS, "Unknown opcode")
        signatures, result, _ = OPS[op]
        prefix, children = (), args
    require(len(children) == len(signatures), "Incorrect operand count")
    terms = []
    for child, signature in zip(children, signatures):
        expression, found = _typed(child, arity, components, limits, depth + 1)
        require(found == signature, "Incorrect operand type")
        terms.append(expression)
    return node(op, *prefix, *terms), result


def _decode(blob):
    require(type(blob) is bytes and len(blob) <= MAX_BYTES, "Artifact exceeds byte budget")
    try:
        record = json.loads(blob)
    except (ValueError, RecursionError) as error:
        raise ValueError("Invalid artifact JSON") from error
    require(type(record) is dict, "Invalid artifact record")
    return record


def children(expr):
    return expr[2:] if expr[0] in ("call", "table") else expr[1:] if expr[0] in OPS else ()


def dependencies(expressions):
    result = set()
    stack = list(expressions)
    while stack:
        item = stack.pop()
        if item[0] == "call":
            result.add(item[1])
        stack.extend(children(item))
    return tuple(sorted(result))


def substitute(expr, args):
    if expr[0] == "arg":
        return args[expr[1]]
    if not children(expr):
        return expr
    return node(*expr[:len(expr) - len(children(expr))], *(substitute(c, args) for c in children(expr)))


def expand(expr, components):
    if expr[0] == "call":
        args = tuple(expand(c, components) for c in children(expr))
        return substitute(components[expr[1]].expression, args)
    if not children(expr):
        return expr
    return node(*expr[:len(expr) - len(children(expr))], *(expand(c, components) for c in children(expr)))


@dataclass(frozen=True)
class Component:
    arity: int
    expression: tuple

    def serialize(self):
        return canonical_json({"schema": "sois007-function-v1", "arity": self.arity, "body": self.expression})

    @classmethod
    def load(cls, blob):
        record = _decode(blob)
        require(set(record) == {"schema", "arity", "body"} and record["schema"] == "sois007-function-v1",
                "Invalid function schema")
        arity = record["arity"]
        require(type(arity) is int and 1 <= arity <= 2, "Invalid parameter domain")
        expression, kind = _typed(record["body"], arity, {}, [0])
        component = cls(arity, expression)
        require(kind == "W" and component.serialize() == blob, "Noncanonical function")
        return component

    @property
    def key(self):
        return digest(self.serialize())


@dataclass(frozen=True)
class Program:
    contract_key: str
    fields: tuple

    def serialize(self):
        return canonical_json({"schema": "sois007-transition-v1", "contract": self.contract_key,
                               "fields": self.fields})

    @classmethod
    def load(cls, blob, components):
        record = _decode(blob)
        require(set(record) == {"schema", "contract", "fields"} and record["schema"] == "sois007-transition-v1"
                and address(record["contract"]), "Invalid transition program schema")
        require(type(record["fields"]) is list and len(record["fields"]) == 3, "Expected low/high/output fields")
        bounds = [0]
        fields = []
        for raw in record["fields"]:
            expr, kind = _typed(raw, 3, components, bounds)
            require(kind == "W", "Transition fields must be words")
            fields.append(expr)
        program = cls(record["contract"], tuple(fields))
        require(len(dependencies(program.fields)) <= MAX_DEPS and program.serialize() == blob,
                "Noncanonical transition program")
        return program


def compile_fields(expressions, components=None):
    """Lower validated expressions to a bounded, hash-consed instruction sequence."""
    components = components or {}

    def expanded_size(expr, args=()):
        if expr[0] == "arg":
            return args[expr[1]] if args else 1
        sizes = tuple(expanded_size(item, args) for item in children(expr))
        if expr[0] == "call":
            size = expanded_size(components[expr[1]].expression, sizes)
        else:
            size = 1 + sum(sizes)
        require(size <= MAX_NODES, "Expanded expression exceeds bounds")
        return size

    require(sum(expanded_size(expr) for expr in expressions) <= MAX_NODES, "Expanded program exceeds bounds")
    registers = {}
    instructions = []

    def bind(expr):
        if expr in registers:
            return registers[expr]
        op = expr[0]
        args = tuple(bind(item) for item in children(expr))
        if op == "arg":
            reg = expr[1]
        elif op == "call":
            restored = substitute(components[expr[1]].expression, children(expr))
            reg = bind(restored)
        else:
            require(len(instructions) < MAX_NODES, "Expanded instruction budget exceeded")
            if op == "lit":
                operation, operands = None, expr[1]
            elif op == "table":
                contents = bytes(int(c, 16) for c in expr[1])

                def operation(*values):
                    index = 0
                    for value in values:
                        index = index * WORD + value
                    return contents[index]

                operands = args
            else:
                operation, operands = OPS[op][2], args
            reg = 3 + len(instructions)
            instructions.append((operation, operands))
        registers[expr] = reg
        return reg

    returns = tuple(bind(expr) for expr in expressions)

    def execute(a, b=0, c=0):
        values = [a, b, c]
        for operation, operands in instructions:
            values.append(operands if operation is None else operation(*(values[i] for i in operands)))
        return tuple(values[index] for index in returns)

    return execute


def signature(component):
    execute = compile_fields((component.expression,))
    return bytes(execute(*args)[0] for args in product(range(WORD), repeat=component.arity))


def verify_component(blob, truth):
    """Compare the actual component over its complete, externally supplied finite contract."""
    component = Component.load(blob)
    require(type(truth) is bytes and len(truth) == WORD ** component.arity and all(v < WORD for v in truth),
            "Invalid word-function contract")
    observed = signature(component)
    require(observed == truth, "Component counterexample against truth contract")
    return {"points": len(truth), "truth_sha256": digest(truth)}


def load_program(blob, fetch):
    """Validate the entire one-tier dependency graph and bind the actual step."""
    record = _decode(blob)
    fields = record.get("fields")
    require(type(fields) is list, "Missing fields")
    declared = set()
    remaining = [(fields, 0)]
    visited = 0
    while remaining:
        item, depth = remaining.pop()
        visited += 1
        require(depth <= MAX_DEPTH + 2 and visited <= 1024, "Artifact traversal budget exceeded")
        if type(item) is not list or not item:
            continue
        if item[0] == "call":
            require(len(item) >= 2 and address(item[1]), "Invalid dependency address")
            declared.add(item[1])
            require(len(declared) <= MAX_DEPS, "Too many dependencies")
        remaining.extend((value, depth + 1) for value in item)
    components = {}
    for key in sorted(declared):
        payload, truth = fetch(key)
        require(digest(payload) == key, "Dependency digest mismatch")
        verify_component(payload, truth)
        components[key] = Component.load(payload)
    program = Program.load(blob, components)
    run = compile_fields(program.fields, components)

    def step(state, column):
        low, high, output = run(state & 15, column, state >> 4)
        return low + WORD * high, output

    return program, step, components


def verify_program(contract, blob, fetch):
    """Prove outputs and exact logical state for all finite requests by induction."""
    machine = contract.machine
    require(len(machine.rows) <= 256 and len(machine.inputs) <= WORD and len(machine.outputs) <= WORD,
            "Contract outside expression runtime domain")
    program, step, components = load_program(blob, fetch)
    require(program.contract_key == contract.key, "Program contract mismatch")
    rows = []
    for state, expected in enumerate(machine.rows):
        row = []
        for column, edge in enumerate(expected):
            target, output = step(state, column)
            require(output < len(machine.outputs), f"Output outside contract at {state}, {column}")
            observed = target, machine.outputs[output]
            require(observed == edge, f"Logical transition counterexample at {state}, {column}")
            row.append(observed)
        rows.append(row)
    result = equivalent(machine, Machine(machine.inputs, machine.outputs, rows, machine.initial))
    require(result.equivalent, "Reachable product counterexample")
    return {"logical_edges": len(machine.rows) * len(machine.inputs), "product_edges": result.transitions,
            "dependency_points": sum(WORD ** item.arity for item in components.values()),
            "dependencies": sorted(components)}


def runner(contract, step):
    machine = contract.machine
    columns = {symbol: index for index, symbol in enumerate(machine.inputs)}

    def request(trace, start=None):
        state = machine.initial if start is None else start
        require(type(state) is int and 0 <= state < len(machine.rows), "Invalid resume state")
        require(type(trace) in (tuple, list) and len(trace) <= 4096 and
                all(type(symbol) is str and symbol in columns for symbol in trace), "Invalid input trace")
        output = []
        for symbol in trace:
            state, label = step(state, columns[symbol])
            output.append(machine.outputs[label])
        return tuple(output), state

    return request
