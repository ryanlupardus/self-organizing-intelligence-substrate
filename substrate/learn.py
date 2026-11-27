"""Candidate generators. Each receives only a query channel and public inputs."""

from dataclasses import dataclass
import json

from .machine import Machine, compose, equivalent


def classical(channel, contract):
    """Mealy L* with a prefix-closed table and counterexample prefix addition."""
    alphabet = tuple(contract["inputs"])
    prefixes = {()}
    suffixes = [(symbol,) for symbol in alphabet]
    cache = {}

    def output(trace):
        if trace not in cache:
            cache[trace] = channel.membership(trace)
        return cache[trace]

    def row(prefix):
        return tuple(output(prefix + suffix)[len(prefix):] for suffix in suffixes)

    def extend(prefix, symbol):
        return prefix + (symbol,)

    while True:
        ordered = sorted(prefixes, key=lambda trace: (len(trace), trace))
        representatives = {}
        for prefix in ordered:
            representatives.setdefault(row(prefix), prefix)
        boundary = [extend(prefix, symbol) for prefix in ordered for symbol in alphabet]
        unclosed = next((prefix for prefix in boundary if row(prefix) not in representatives), None)
        if unclosed is not None:
            prefixes.add(unclosed)
            continue

        added_suffix = None
        for prefix in ordered:
            representative = representatives[row(prefix)]
            for symbol in alphabet:
                first = row(extend(prefix, symbol))
                second = row(extend(representative, symbol))
                if first != second:
                    index = next(index for index, pair in enumerate(zip(first, second)) if pair[0] != pair[1])
                    added_suffix = (symbol,) + suffixes[index]
                    break
            if added_suffix is not None:
                break
        if added_suffix is not None:
            suffixes.append(added_suffix)
            continue

        state_index = {signature: index for index, signature in enumerate(representatives)}
        rows = tuple(
            tuple(
                (state_index[row(extend(prefix, symbol))], output(extend(prefix, symbol))[-1])
                for symbol in alphabet
            )
            for prefix in representatives.values()
        )
        machine = Machine(alphabet, tuple(contract["outputs"]), rows)
        feedback = channel.propose(json.loads(machine.serialize()))
        if feedback["equivalent"]:
            return None
        trace = tuple(feedback["trace"])
        cache[trace] = tuple(feedback["expected"])
        prefixes.update(trace[:index] for index in range(len(trace) + 1))


def reuse(channel, contract, library, operators):
    """Identify a recipe through distinguishing queries over verified components."""
    components = [(item["hash"], Machine.from_record(item["machine"])) for item in library]
    hypotheses = {}
    for operator in operators:
        for left_hash, left in components:
            for right_hash, right in components:
                if left_hash == right_hash or (operator == "xor" and left_hash > right_hash):
                    continue
                product = compose(operator, left, right)
                channel.work(len(product.rows) * len(product.inputs))
                machine = product.minimize()
                if machine.contract == contract:
                    recipe = {"operator": operator, "dependencies": [left_hash, right_hash]}
                    hypotheses.setdefault(machine.serialize(), (machine, recipe))

    remaining = list(hypotheses.items())
    while len(remaining) > 1:
        witness = equivalent(remaining[0][1][0], remaining[1][1][0])
        channel.work(witness.transitions)
        trace = witness.counterexample
        observed = channel.membership(trace)
        channel.work(len(remaining) * len(trace))
        remaining = [item for item in remaining if item[1][0].run(trace) == observed]
    if remaining:
        encoded, (_, recipe) = remaining[0]
        if channel.propose(json.loads(encoded))["equivalent"]:
            return recipe
    return classical(channel, contract)


@dataclass(frozen=True)
class ModelReply:
    action: dict
    input_tokens: int
    output_tokens: int


def model_candidate(channel, public, invoke, max_calls=20, initial_feedback=()):
    """Inject a trusted model client that maps a JSON prompt to a ModelReply.

    The evaluator supplies reset semantics, alphabets, and observed examples.
    The client returns declarative transition tables through the same gate as L*.
    """
    alphabet = public["contract"]["inputs"]
    feedback = list(initial_feedback)
    for _ in range(max_calls):
        prompt = json.dumps({
            "instruction": "Return one JSON action. Use {op: membership, trace: [...]} to request "
                           "outputs for an informative trace of at most 64 symbols. Use "
                           "{op: propose, machine: {...}} to propose a total deterministic Mealy machine. "
                           "State rows are indexed by state number and columns by input order. "
                           "Each entry is [next_state, output_symbol].",
            "schema": {"schema": "mealy-v1", "inputs": alphabet,
                       "outputs": public["contract"]["outputs"], "initial": 0,
                       "transitions": "[state][input] -> [next_state, output_symbol]"},
            "public": public, "feedback": feedback,
        })
        reply = invoke(prompt)
        action = reply.action
        trace = action.get("trace")
        if (action.get("op") == "membership" and isinstance(trace, list) and len(trace) <= 64
                and all(symbol in alphabet for symbol in trace)):
            expected = channel.membership(trace, reply.input_tokens, reply.output_tokens)
            feedback.append({"trace": trace, "expected": expected})
            continue
        result = channel.propose(action.get("machine"), reply.input_tokens, reply.output_tokens)
        if result.get("equivalent"):
            return None
        feedback.append(result)
    raise RuntimeError("Model proposal budget exhausted")


def hybrid_candidate(channel, public, invoke, max_calls):
    """Start with L* and give the first insufficient hypothesis to the model."""
    class FirstCounterexample(Exception):
        pass

    class WarmStart:
        def membership(self, trace):
            outputs = channel.membership(trace)
            feedback.append({"trace": trace, "expected": outputs})
            return outputs

        def propose(self, machine):
            result = channel.propose(machine)
            if not result["equivalent"]:
                feedback.append({"classical_hypothesis": machine, **result})
                raise FirstCounterexample
            return result

    feedback = []
    try:
        classical(WarmStart(), public["contract"])
    except FirstCounterexample:
        return model_candidate(channel, public, invoke, max_calls, feedback)
    return None
