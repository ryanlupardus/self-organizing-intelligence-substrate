"""Standalone offline fixture generator. No SOIS imports or discovery access."""

from itertools import product
import json


WIDTH = {'b': 1, 'w': 2, 'p': 4}
A, B, C = (('arg', n) for n in range(3))
ZERO, ONE, MAXIMUM = (('lit', 'w', n) for n in (0, 1, 3))
L, H = ('lo', A), ('hi', A)


def lanes(p):
    return p % 4, p // 4


def pair(low, high):
    return low + 4 * high


def prefixes(p, state, step):
    first, second = lanes(p)
    middle = step(state, first)
    return pair(middle, step(middle, second))


def overlay(base, edit):
    left, right = lanes(base)
    new, check = lanes(edit)
    return pair(new or left, right ^ check)


def conditional_swap(record, flag):
    left, right = lanes(record)
    return pair(right, left) if flag else record


def timed_record(record, tick, enabled):
    amount, label = lanes(record)
    return pair((amount + tick * enabled) % 4, label)


def checked_sum(a, b):
    high, low = divmod(a + b, 4)
    return pair(low, high)


def threshold_merge(record, limit, enabled):
    reading, previous = lanes(record)
    output = min(reading, limit) if enabled else previous
    return pair(output, reading ^ output)


def checksum_route(record, mask):
    payload, label = lanes(record)
    checksum = (payload + label) % 4
    return pair(payload if checksum == mask else 0, checksum)


def discrepancy(record, expected):
    a, b = lanes(record)
    gap = (a - b) % 4
    return pair(gap, int(gap < expected))


def overflow_log(events, state):
    x, y = lanes(events)
    first_carry, middle = divmod(state + x, 4)
    second_carry = (middle + y) // 4
    return pair(first_carry, second_carry)


def mask_scan(events, state, enable):
    # Disabled events leave the carried mask unchanged.
    return prefixes(events, state, (lambda s, x: s & x) if enable else (lambda s, x: s))


def record_alarm(record, key):
    payload, tag = lanes(record)
    return pair((payload + key) % 4, int(tag != key))


def catalogue():
    # The finite reference functions and conventional safe expressions are authored separately.
    w = lambda expr: ('word', expr)
    first_min = ('if', ('lt', B, L), B, L)
    first_odd = ('if', ('odd', L), ('xor', B, L), B)
    first_or = ('or', B, L)
    summed = ('add', A, B)
    capped = ('if', ('lt', L, B), L, B)
    merged = ('if', C, capped, H)
    checksum = ('add', L, H)
    gap = ('sub', L, H)
    middle = ('add', B, L)
    last = ('add', middle, H)
    masked = ('if', C, ('and', B, L), B)
    odd_count = ('add', w(A), w(B))
    return (
        ('b01', 'boolean', ('b', 'b', 'b'), 'b', 'three-vote majority',
         lambda a, b, c: int(a + b + c >= 2), ('lt', ONE, ('add', odd_count, w(C)))),
        ('b02', 'boolean', ('b', 'b'), 'b', 'material implication',
         lambda a, b: int(a <= b), ('eq', ('and', w(A), w(B)), w(A))),
        ('b03', 'boolean', ('p',), 'b', 'odd-parity disagreement between low bits',
         lambda p: (p % 2 + (p // 4) % 2) % 2, ('odd', ('xor', L, H))),
        ('e01', 'stream', ('p', 'w'), 'p', 'running minimum over two events',
         lambda p, s: prefixes(p, s, min), ('pack', first_min, ('if', ('lt', first_min, H), first_min, H))),
        ('e02', 'stream', ('p', 'w'), 'p', 'running XOR of odd events only',
         lambda p, s: prefixes(p, s, lambda a, x: a ^ x if x % 2 else a),
         ('pack', first_odd, ('if', ('odd', H), ('xor', first_odd, H), first_odd))),
        ('e03', 'stream', ('p', 'w'), 'p', 'prefix bitset union',
         lambda p, s: prefixes(p, s, lambda a, x: a | x), ('pack', first_or, ('or', first_or, H))),
        ('r01', 'record', ('p', 'p'), 'p', 'sentinel overlay and checksum adjustment', overlay,
         ('pack', ('if', ('eq', ('lo', B), ZERO), L, ('lo', B)), ('xor', H, ('hi', B)))),
        ('r02', 'record', ('p', 'b'), 'p', 'flag-controlled channel order', conditional_swap,
         ('pack', ('if', B, H, L), ('if', B, L, H))),
        ('r03', 'record', ('p', 'w', 'b'), 'p', 'conditional quantity increment preserving a label', timed_record,
         ('pack', ('add', L, ('if', C, B, ZERO)), H)),
        ('a01', 'arithmetic', ('w', 'w'), 'p', 'two-bit sum with unsigned overflow', checked_sum,
         ('pack', summed, w(('lt', summed, A)))),
        ('a02', 'arithmetic', ('w', 'w'), 'w', 'unsigned saturating sum',
         lambda a, b: min(a + b, 3), ('if', ('lt', summed, A), MAXIMUM, summed)),
        ('a03', 'arithmetic', ('w', 'w', 'w'), 'w', 'second finite difference modulo four',
         lambda a, b, c: (a - 2 * b + c) % 4, ('sub', ('add', A, C), ('add', B, B))),
        ('w01', 'workflow', ('p', 'w', 'b'), 'p', 'gate, cap and emit residual', threshold_merge,
         ('pack', merged, ('xor', L, merged))),
        ('w02', 'workflow', ('p', 'w'), 'p', 'checksum validation and payload routing', checksum_route,
         ('pack', ('if', ('eq', checksum, B), L, ZERO), checksum)),
        ('w03', 'workflow', ('p', 'w'), 'p', 'difference calculation and threshold reporting', discrepancy,
         ('pack', gap, w(('lt', gap, B)))),
        ('x01', 'cross-family', ('p', 'w'), 'p', 'stream accumulator with two arithmetic overflow outputs', overflow_log,
         ('pack', w(('lt', middle, B)), w(('lt', last, middle)))),
        ('x02', 'cross-family', ('p', 'w', 'b'), 'p', 'gated stream filter updating a permission bitset', mask_scan,
         ('pack', masked, ('if', C, ('and', masked, H), masked))),
        ('x03', 'cross-family', ('p', 'w'), 'p', 'record correction with a Boolean tag alarm', record_alarm,
         ('pack', ('add', L, B), w(('eq', ('sub', ONE, w(('eq', H, B))), ONE)))),
        ('n01', 'atomic', ('p',), 'w', 'low-lane projection', lambda p: p % 4, L),
        ('n02', 'atomic', ('b',), 'b', 'always-asserted Boolean signal', lambda a: 1, ('lit', 'b', 1)),
        ('n03', 'atomic', ('w', 'w'), 'w', 'modular subtraction', lambda a, b: (a - b) % 4, ('sub', A, B)),
    )


def generate():
    entries = []
    for label, family, inputs, output, origin, oracle, conventional in catalogue():
        grid = product(*(range(1 << WIDTH[t]) for t in inputs))
        truth = bytes(oracle(*point) for point in grid)
        if max(truth) >= 1 << WIDTH[output]:
            raise ValueError(f'Out-of-contract reference result for {label}')
        entries.append({'id': label, 'family': family, 'origin': origin, 'inputs': inputs,
                        'output': output, 'truth': truth.hex(), 'conventional': conventional})
    return {'format': 1, 'ordering': 'lexicographic over the public argument domains', 'tasks': entries}


if __name__ == '__main__':
    print(json.dumps(generate(), sort_keys=True, separators=(',', ':')))
