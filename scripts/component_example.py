from substrate.machine import Machine, equivalent
from substrate.structure_discovery.authority import Authority, compile_table
from substrate.structure_discovery.language import Signature, artifact, contract_key


def main():
    alphabet = ('a',)
    outputs = ('0','1')
    reference = Machine(alphabet, outputs, (((0,'0'),),))
    changed = Machine(alphabet, outputs, (((0,'1'),),))
    witness = equivalent(reference, changed).counterexample
    assert witness == ('a',)
    signature = Signature(('b',), 'b')
    truth = bytes([0,1])
    key = contract_key(signature, truth)
    expression = ('arg', 0)
    authority = Authority()
    receipt, mismatch = authority.root(signature, artifact(signature, expression, key), truth)
    assert mismatch is None and receipt['points'] == 2
    blob = compile_table(signature, key, expression, {})
    execute = authority.derivative(signature, key, blob, truth)
    assert execute((0,)) == 0 and execute((1,)) == 1
    print('Shortest Mealy witness:', witness)
    print('Verified and executed two points in the bounded Boolean contract.')


if __name__ == '__main__':
    main()
