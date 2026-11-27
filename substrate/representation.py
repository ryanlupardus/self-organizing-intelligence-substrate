"""Bounded executable representations and independent Mealy admission."""

from array import array
from base64 import b64decode, b64encode
from dataclasses import dataclass
from functools import cached_property
import json
import sys
from time import perf_counter_ns
import zlib

from .local_runtime import binary, initialize
from .machine import Machine, canonical_json, digest, equivalent


MAX_STATES = 4096
MAX_COLUMNS = 16
MAX_EDGES = 32768
MAX_MACRO_EDGES = 65536
MAX_BYTES = 2 ** 20
LAYOUTS = ("reference", "map", "dense", "sparse", "packed", "columns", "binary", "rows", "pairs", "composite")


@dataclass(frozen=True)
class Contract:
    machine: Machine

    def __post_init__(self):
        table = self.machine
        if (len(table.rows) > MAX_STATES or len(table.inputs) > MAX_COLUMNS or len(table.outputs) > MAX_COLUMNS
                or len(table.rows) * len(table.inputs) > MAX_EDGES
                or any(len(symbol) > 64 for symbol in (*table.inputs, *table.outputs))):
            raise ValueError("Capability exceeds contract limits")

    def serialize(self):
        table = self.machine
        return canonical_json({"schema": "logical-mealy-v1", "inputs": table.inputs, "outputs": table.outputs,
                               "initial": table.initial, "transitions": table.rows})

    @classmethod
    def deserialize(cls, blob):
        record = json.loads(blob)
        if record["schema"] != "logical-mealy-v1":
            raise ValueError("Unknown logical contract")
        contract = cls(Machine.from_record({**record, "schema": "mealy-v1"}, MAX_STATES))
        if contract.serialize() != blob:
            raise ValueError("Noncanonical logical contract")
        return contract

    @cached_property
    def key(self):
        return digest(self.serialize())


@dataclass(frozen=True)
class Descriptor:
    layout: str
    encoding: str = "identity"
    codec: str = "raw"

    def __post_init__(self):
        if self.layout not in LAYOUTS or self.encoding not in ("identity", "reverse") or self.codec not in ("raw", "deflate"):
            raise ValueError("Unsupported representation descriptor")
        if self.layout == "composite" and self.encoding != "identity":
            raise ValueError("Composite uses mixed-radix logical state IDs")


def _packed(edges, outputs, count):
    bits = (len(outputs) - 1).bit_length()
    required = (count - 1).bit_length() + bits
    values = array("B" if required <= 8 else "H",
                   ((target << bits) | outputs.index(out) for target, out in edges))
    if sys.byteorder != "little":
        values.byteswap()
    return b64encode(values.tobytes()).decode("ascii")


def full_product(operator, left, right, initial=None):
    """Source-only product with stable logical names for all pairs, including unreachable ones."""
    if operator == "cascade" and left.outputs == right.inputs:
        columns = {symbol: pos for pos, symbol in enumerate(right.inputs)}
    elif operator == "xor" and left.inputs == right.inputs and left.outputs == right.outputs == ("0", "1"):
        columns = None
    else:
        raise ValueError("Incompatible composition")
    count = len(right.rows)
    if len(left.rows) * count > MAX_STATES or len(left.rows) * count * len(left.inputs) > MAX_EDGES:
        raise ValueError("Composition exceeds contract bounds")
    rows = []
    for left_row in left.rows:
        for right_row in right.rows:
            row = []
            for column, (left_state, output) in enumerate(left_row):
                right_state, other = right_row[columns[output] if columns is not None else column]
                row.append((left_state * count + right_state, other if columns is not None else str(int(output != other))))
            rows.append(tuple(row))
    reset = left.initial * count + right.initial if initial is None else initial
    return Contract(Machine(left.inputs, right.outputs, tuple(rows), reset))


def encode(contract, descriptor, decomposition=None):
    """Lower the source to one allowlisted wire layout. This function has no admission authority."""
    machine = contract.machine
    count, width = len(machine.rows), len(machine.inputs)
    reverse = descriptor.encoding == "reverse"
    if reverse:
        rows = tuple(tuple((count - 1 - state, out) for state, out in row) for row in reversed(machine.rows))
    else:
        rows = machine.rows
    layout = descriptor.layout
    if layout == "composite":
        if decomposition is None:
            raise ValueError("No declared decomposition")
        data = decomposition
    elif layout == "sparse":
        data = []
        for row in rows:
            default = max(dict.fromkeys(row), key=row.count)
            data.append((default, tuple((column, edge) for column, edge in enumerate(row) if edge != default)))
    elif layout == "packed":
        data = _packed((edge for row in rows for edge in row), machine.outputs, count)
    elif layout == "rows":
        index = {}
        ids = [index.setdefault(row, len(index)) for row in rows]
        data = (list(index), ids)
    elif layout in ("columns", "binary"):
        if layout == "binary" and machine.inputs != ("0", "1"):
            raise ValueError("Binary dispatch requires inputs 0 and 1")
        data = tuple(zip(*rows))
    elif layout in ("dense", "pairs"):
        if layout == "pairs" and count * width * width > MAX_MACRO_EDGES:
            raise ValueError("Pair dispatch table exceeds precomputation bound")
        data = tuple(edge for row in rows for edge in row)
    else:
        data = rows
    raw = canonical_json({"schema": "sois-representation-v1", "contract": contract.key,
                          "layout": layout, "encoding": descriptor.encoding, "inputs": machine.inputs,
                          "outputs": machine.outputs, "states": count, "initial": machine.initial, "data": data})
    if len(raw) > MAX_BYTES:
        raise ValueError("Decoded representation exceeds byte limit")
    blob = (b"Z" + zlib.compress(raw, 9)) if descriptor.codec == "deflate" else b"R" + raw
    if len(blob) > MAX_BYTES:
        raise ValueError("Representation exceeds byte limit")
    return blob


def _record(blob):
    if not blob or len(blob) > MAX_BYTES:
        raise ValueError("Invalid artifact size")
    if blob[:1] == b"Z":
        decoder = zlib.decompressobj()
        try:
            raw = decoder.decompress(blob[1:], MAX_BYTES + 1)
        except zlib.error as error:
            raise ValueError("Invalid compressed artifact") from error
        if len(raw) > MAX_BYTES or not decoder.eof or decoder.unused_data:
            raise ValueError("Invalid compressed artifact")
    elif blob[:1] == b"R":
        raw = blob[1:]
    else:
        raise ValueError("Unknown artifact envelope")
    data = json.loads(raw)
    if (type(data) is not dict or set(data) != {"schema", "contract", "layout", "encoding", "inputs", "outputs",
                                               "states", "initial", "data"}
            or data["schema"] != "sois-representation-v1" or canonical_json(data) != raw):
        raise ValueError("Invalid artifact record")
    return data


def _integer(value, limit):
    if type(value) is not int or not 0 <= value < limit:
        raise ValueError("Integer outside representation bounds")
    return value


def _address(value):
    if type(value) is not str or len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
        raise ValueError("Invalid content address")
    return value


def _sequence(value, size):
    if type(value) is not list or len(value) != size:
        raise ValueError("Invalid representation dimensions")
    return value


def _alphabet(value):
    if (type(value) is not list or not 1 <= len(value) <= MAX_COLUMNS
            or any(type(symbol) is not str or not 1 <= len(symbol) <= 64 for symbol in value)
            or value != sorted(set(value))):
        raise ValueError("Invalid artifact alphabet")
    return tuple(value)


@dataclass(frozen=True)
class Executable:
    contract_key: str
    descriptor: Descriptor
    inputs: tuple
    outputs: tuple
    states: int
    initial: int
    native_run: object
    dependencies: tuple
    stages: int

    def run(self, trace, state=None):
        state = self.initial if state is None else state
        reverse = self.descriptor.encoding == "reverse"
        if reverse:
            output, final = self.native_run(trace, self.states - 1 - state)
            return output, self.states - 1 - final
        return self.native_run(trace, state)

    def request(self, trace, state=None):
        if (type(trace) not in (tuple, list) or len(trace) > 4096
                or any(type(symbol) is not str or symbol not in self.inputs for symbol in trace)):
            raise ValueError("Input outside bounded capability contract")
        if state is not None:
            _integer(state, self.states)
        return self.run(trace, state)


def _make_runner(descriptor, data, inputs, outputs, count, resolve):
    layout, width = descriptor.layout, len(inputs)
    columns = {symbol: pos for pos, symbol in enumerate(inputs)}

    def edge(item):
        target, out = _sequence(item, 2)
        if type(out) is not str or out not in outputs:
            raise ValueError("Output outside alphabet")
        return _integer(target, count), out

    def row(item):
        return tuple(edge(item) for item in _sequence(item, width))

    if layout == "composite":
        operator, first, second = _sequence(data, 3)
        left, right = (resolve(_address(item)) for item in (first, second))
        compatible = (operator == "cascade" and left.outputs == right.inputs
                      or operator == "xor" and left.inputs == right.inputs and left.outputs == right.outputs == ("0", "1"))
        stages = left.stages + right.stages
        if (not compatible or left.inputs != inputs or right.outputs != outputs
                or left.states * right.states != count or stages > 16):
            raise ValueError("Invalid composite interfaces")

        def composite(trace, state):
            a, b = divmod(state, right.states)
            intermediate, a = left.run(trace, a)
            if operator == "cascade":
                result, b = right.run(intermediate, b)
            else:
                other, b = right.run(trace, b)
                result = tuple("1" if x != y else "0" for x, y in zip(intermediate, other, strict=True))
            return result, a * right.states + b

        return composite, (first, second), stages
    if layout == "packed":
        bits = (len(outputs) - 1).bit_length()
        mask = (1 << bits) - 1
        required = (count - 1).bit_length() + bits
        values = array("B" if required <= 8 else "H")
        if type(data) is not str:
            raise ValueError("Invalid packed payload")
        payload = b64decode(data, validate=True)
        if (len(payload) != width * count * values.itemsize or b64encode(payload).decode("ascii") != data):
            raise ValueError("Invalid packed dimensions")
        values.frombytes(payload)
        if sys.byteorder != "little":
            values.byteswap()
        if any((code >> bits) >= count or (code & mask) >= len(outputs) for code in values):
            raise ValueError("Invalid packed transition")

        def packed(trace, state):
            result = []
            for symbol in trace:
                code = values[state * width + columns[symbol]]
                state = code >> bits
                result.append(outputs[code & mask])
            return tuple(result), state

        return packed, (), 1
    if layout == "sparse":
        rows = []
        for item in _sequence(data, count):
            default, exceptions = _sequence(item, 2)
            if type(exceptions) is not list or len(exceptions) >= width:
                raise ValueError("Invalid sparse row")
            changes = {}
            for item in exceptions:
                column, entry = _sequence(item, 2)
                symbol = inputs[_integer(column, width)]
                if symbol in changes:
                    raise ValueError("Duplicate sparse exception")
                changes[symbol] = edge(entry)
            rows.append((edge(default), changes))

        def sparse(trace, state):
            result = []
            for symbol in trace:
                default, changes = rows[state]
                state, out = changes.get(symbol, default)
                result.append(out)
            return tuple(result), state

        return sparse, (), 1
    if layout in ("columns", "binary"):
        table = tuple(tuple(edge(item) for item in _sequence(col, count)) for col in _sequence(data, width))
        if layout == "binary":
            return binary(Machine(inputs, outputs, tuple(zip(*table)))), (), 1
        dispatch = dict(zip(inputs, table))

        def column_run(trace, state):
            result = []
            for symbol in trace:
                state, out = dispatch[symbol][state]
                result.append(out)
            return tuple(result), state

        return column_run, (), 1
    if layout in ("dense", "pairs"):
        table = tuple(edge(item) for item in _sequence(data, count * width))

        def dense(trace, state):
            result = []
            for symbol in trace:
                state, out = table[state * width + columns[symbol]]
                result.append(out)
            return tuple(result), state

        if layout == "dense":
            return dense, (), 1
        if count * width * width > MAX_MACRO_EDGES:
            raise ValueError("Pair dispatch exceeds precomputation bound")
        pairs = {}
        for col, symbol in enumerate(inputs):
            for next_col, other in enumerate(inputs):
                entries = []
                for state in range(count):
                    target, first = table[state * width + col]
                    final, second = table[target * width + next_col]
                    entries.append((final, (first, second)))
                pairs[symbol, other] = tuple(entries)

        def pair_run(trace, state):
            result = []
            for first, second in zip(trace[::2], trace[1::2]):
                state, out = pairs[first, second][state]
                result.extend(out)
            if len(trace) % 2:
                state, out = table[state * width + columns[trace[-1]]]
                result.append(out)
            return tuple(result), state

        return pair_run, (), 1
    if layout == "rows":
        unique, identifiers = _sequence(data, 2)
        if type(unique) is not list or not 1 <= len(unique) <= count:
            raise ValueError("Invalid row dictionary")
        shared = tuple(row(item) for item in unique)
        rows = tuple(shared[_integer(index, len(shared))] for index in _sequence(identifiers, count))
        # Bind the shared row objects directly. Machine normalization would copy them.
        def shared_run(trace, state):
            result = []
            for symbol in trace:
                state, out = rows[state][columns[symbol]]
                result.append(out)
            return tuple(result), state

        return shared_run, (), 1
    rows = tuple(row(item) for item in _sequence(data, count))
    machine = Machine(inputs, outputs, rows)
    if layout == "map":
        return initialize(machine), (), 1

    def reference_run(trace, state):
        result = []
        for symbol in trace:
            state, out = rows[state][inputs.index(symbol)]
            result.append(out)
        return tuple(result), state

    return reference_run, (), 1


def load(blob, resolve):
    """Load only data for fixed runtime operators. Admission is a separate operation."""
    row = _record(blob)
    descriptor = Descriptor(row["layout"], row["encoding"], "deflate" if blob[:1] == b"Z" else "raw")
    inputs, outputs = _alphabet(row["inputs"]), _alphabet(row["outputs"])
    count = _integer(row["states"], MAX_STATES + 1)
    if count * len(inputs) > MAX_EDGES:
        raise ValueError("Artifact exceeds transition limit")
    initial = _integer(row["initial"], count)
    contract_key = _address(row["contract"])
    runner, deps, stages = _make_runner(descriptor, row["data"], inputs, outputs, count, resolve)
    return Executable(contract_key, descriptor, inputs, outputs, count, initial, runner, deps, stages)


def verify(contract, executable):
    """Independently observe the loaded operator and check all logical states."""
    machine = contract.machine
    if ((executable.contract_key, executable.inputs, executable.outputs, executable.states, executable.initial)
            != (contract.key, machine.inputs, machine.outputs, len(machine.rows), machine.initial)):
        raise ValueError("Executable interface differs from source")
    observed = []
    for state, row in enumerate(machine.rows):
        if executable.run((), state) != ((), state):
            raise ValueError(("Empty trace differs", state))
        observed_row = []
        for symbol, expected in zip(machine.inputs, row, strict=True):
            output, final = executable.run((symbol,), state)
            if len(output) != 1:
                raise ValueError(("Output cardinality differs", state, symbol))
            observed_row.append((final, output[0]))
            if executable.descriptor.layout == "pairs":
                for other, (target, out) in zip(machine.inputs, machine.rows[expected[0]], strict=True):
                    if executable.run((symbol, other), state) != ((expected[1], out), target):
                        raise ValueError(("Pair dispatch differs", state, symbol, other))
        observed.append(observed_row)
    decision = equivalent(machine, Machine(machine.inputs, machine.outputs, observed, machine.initial))
    if not decision.equivalent:
        raise ValueError(("Behavior differs", decision.counterexample))
    for state, (actual, expected) in enumerate(zip(observed, machine.rows, strict=True)):
        if tuple(actual) != expected:
            raise ValueError(("Logical transition differs", state, actual, expected))
    edges = len(machine.rows) * len(machine.inputs)
    return {"equivalent": True, "logical_edges": edges, "empty_checks": len(machine.rows),
            "macro_edges": edges * len(machine.inputs) if executable.descriptor.layout == "pairs" else 0,
            "product_pairs": decision.pairs, "product_edges": decision.transitions}


def load_closure(root, fetch, contracts=None, admitted=None):
    """Load a bounded content-addressed closure and optionally verify it bottom-up."""
    ready = {} if admitted is None else dict(admitted)
    if root in ready or ready and contracts is None:
        raise ValueError("Retained proof cache may only supply dependencies")
    for key, executable in ready.items():
        if executable.contract_key not in contracts or digest(fetch(key)) != key:
            raise ValueError("Retained proof does not match this dependency closure")
    active, evidence = set(), {}

    def visit(key):
        if key in ready:
            return ready[key]
        if key in active or len(active) + len(ready) >= 32:
            raise ValueError("Invalid dependency closure")
        active.add(key)
        blob = fetch(key)
        if digest(blob) != key:
            raise ValueError("Artifact digest mismatch")
        executable = load(blob, visit)
        if contracts is not None:
            start = perf_counter_ns()
            evidence[key] = verify(contracts[executable.contract_key], executable)
            evidence[key]["verification_ns"] = perf_counter_ns() - start
        active.remove(key)
        ready[key] = executable
        return executable

    return visit(_address(root)), ready, evidence
