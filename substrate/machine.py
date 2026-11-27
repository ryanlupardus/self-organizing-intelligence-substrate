"""Total deterministic Mealy machines and finite-state decision procedures."""

from collections import deque
from dataclasses import dataclass
import hashlib
import json


def canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def _alphabet(values):
    if (
        not isinstance(values, (tuple, list))
        or not values
        or any(type(value) is not str or not value for value in values)
        or tuple(values) != tuple(sorted(set(values)))
    ):
        raise ValueError("Alphabets must be nonempty, sorted, unique strings")
    return tuple(values)


@dataclass(frozen=True)
class Machine:
    inputs: tuple
    outputs: tuple
    rows: tuple
    initial: int = 0

    def __post_init__(self):
        object.__setattr__(self, "inputs", _alphabet(self.inputs))
        object.__setattr__(self, "outputs", _alphabet(self.outputs))
        if not isinstance(self.rows, (tuple, list)) or not self.rows:
            raise ValueError("Machine must have states")
        if type(self.initial) is not int or not 0 <= self.initial < len(self.rows):
            raise ValueError("Invalid initial state")
        normalized = []
        for row in self.rows:
            if not isinstance(row, (tuple, list)) or len(row) != len(self.inputs):
                raise ValueError("Every state must specify one transition per input")
            entries = []
            for entry in row:
                if not isinstance(entry, (tuple, list)) or len(entry) != 2:
                    raise ValueError("Invalid transition")
                target, output = entry
                if type(target) is not int or not 0 <= target < len(self.rows):
                    raise ValueError("Invalid transition target")
                if type(output) is not str or output not in self.outputs:
                    raise ValueError("Output outside contract")
                entries.append((target, output))
            normalized.append(tuple(entries))
        object.__setattr__(self, "rows", tuple(normalized))

    @property
    def contract(self):
        return {
            "inputs": list(self.inputs),
            "outputs": list(self.outputs),
            "initialization": "reset_per_trace",
            "output": "one_symbol_per_input",
        }

    def run(self, trace):
        columns = {symbol: index for index, symbol in enumerate(self.inputs)}
        state = self.initial
        result = []
        for symbol in trace:
            if type(symbol) is not str or symbol not in columns:
                raise ValueError(f"Input outside contract: {symbol!r}")
            state, output = self.rows[state][columns[symbol]]
            result.append(output)
        return tuple(result)

    def canonical(self):
        order = [self.initial]
        numbers = {self.initial: 0}
        rows = []
        for state in order:
            row = []
            for target, output in self.rows[state]:
                if target not in numbers:
                    numbers[target] = len(order)
                    order.append(target)
                row.append((numbers[target], output))
            rows.append(tuple(row))
        return Machine(self.inputs, self.outputs, tuple(rows))

    def serialize(self):
        machine = self.canonical()
        return canonical_json({
            "schema": "mealy-v1", "inputs": machine.inputs, "outputs": machine.outputs,
            "initial": 0, "transitions": machine.rows,
        })

    @classmethod
    def from_record(cls, record, max_states=4096):
        if (
            type(record) is not dict
            or set(record) != {"schema", "inputs", "outputs", "initial", "transitions"}
            or record["schema"] != "mealy-v1"
            or type(record["transitions"]) is not list
            or len(record["transitions"]) > max_states
        ):
            raise ValueError("Invalid Mealy schema or state limit exceeded")
        return cls(record["inputs"], record["outputs"], record["transitions"], record["initial"])

    @classmethod
    def deserialize(cls, data):
        machine = cls.from_record(json.loads(data))
        if machine.serialize() != data:
            raise ValueError("Executable bytes must be canonical")
        return machine

    def minimize(self):
        machine = self.canonical()
        rows = machine.rows
        groups = [0] * len(rows)
        while True:
            signatures = {}
            refined = []
            for row in rows:
                signature = tuple((output, groups[target]) for target, output in row)
                refined.append(signatures.setdefault(signature, len(signatures)))
            if refined == groups:
                break
            groups = refined
        representatives = {}
        for state, group in enumerate(groups):
            representatives.setdefault(group, state)
        reduced = tuple(
            tuple((groups[target], output) for target, output in rows[representatives[group]])
            for group in range(len(representatives))
        )
        return Machine(machine.inputs, machine.outputs, reduced).canonical()


@dataclass(frozen=True)
class Equivalence:
    counterexample: tuple | None
    pairs: int
    transitions: int

    @property
    def equivalent(self):
        return self.counterexample is None


def equivalent(left, right):
    """Search the reachable product, returning a shortest distinguishing trace."""
    if left.contract != right.contract:
        raise ValueError("Equivalence requires identical declared contracts")
    initial = (left.initial, right.initial)
    queue = deque([initial])
    predecessors = {initial: None}
    pairs = transitions = 0
    while queue:
        pair = queue.popleft()
        pairs += 1
        left_state, right_state = pair
        for column, symbol in enumerate(left.inputs):
            transitions += 1
            left_next, left_output = left.rows[left_state][column]
            right_next, right_output = right.rows[right_state][column]
            if left_output != right_output:
                trace = [symbol]
                while predecessors[pair] is not None:
                    pair, previous_symbol = predecessors[pair]
                    trace.append(previous_symbol)
                return Equivalence(tuple(reversed(trace)), pairs, transitions)
            successor = (left_next, right_next)
            if successor not in predecessors:
                predecessors[successor] = (pair, symbol)
                queue.append(successor)
    return Equivalence(None, pairs, transitions)


def compose(operator, left, right):
    if operator == "cascade":
        if left.outputs != right.inputs:
            raise ValueError("Cascade alphabets must match")
        outputs = right.outputs
        right_columns = {symbol: index for index, symbol in enumerate(right.inputs)}
    elif operator == "xor":
        if left.inputs != right.inputs or left.outputs != ("0", "1") or right.outputs != ("0", "1"):
            raise ValueError("XOR requires a shared input alphabet and binary outputs")
        outputs = left.outputs
    else:
        raise ValueError("Unknown composition operator")
    states = [(left.initial, right.initial)]
    indices = {states[0]: 0}
    rows = []
    for left_state, right_state in states:
        row = []
        for column, (left_next, left_output) in enumerate(left.rows[left_state]):
            right_column = right_columns[left_output] if operator == "cascade" else column
            right_next, right_output = right.rows[right_state][right_column]
            output = right_output if operator == "cascade" else str(int(left_output != right_output))
            pair = (left_next, right_next)
            if pair not in indices:
                indices[pair] = len(states)
                states.append(pair)
            row.append((indices[pair], output))
        rows.append(tuple(row))
    return Machine(left.inputs, outputs, tuple(rows))
