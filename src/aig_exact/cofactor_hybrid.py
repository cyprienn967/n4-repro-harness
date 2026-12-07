"""Fanin-use bounds for two-input AND/OR circuits with free negations."""
from functools import lru_cache
from .boolean import canonical, cofactor

# Exact signed-AND circuit sizes of the three-input NPN representatives.
_MIN3 = {0x00: 0, 0x01: 2, 0x03: 1, 0x06: 4, 0x07: 2, 0x0f: 0, 0x16: 6,
         0x17: 4, 0x18: 5, 0x19: 4, 0x1b: 3, 0x1e: 4, 0x3c: 3, 0x69: 6}


@lru_cache(maxsize=65536)
def lower_bound(n, table):
    if n <= 3:
        # Repeating the truth table adds unused inputs and preserves gate count.
        while n < 3:
            table |= table << (1 << n)
            n += 1
        return _MIN3[canonical(3, table)]
    # A nontrivial function loses at least one gate when an essential input
    # is fixed. A projection or constant already has cost zero.
    bound = 0
    essential = 0
    for j in range(n):
        a, b = (cofactor(n, table, j, bit) for bit in (0, 1))
        if a != b:
            essential += 1
            bound = max(bound, 1 + max(lower_bound(n-1, a), lower_bound(n-1, b)))
    return max(essential-1, bound) if essential >= 2 else 0


def at_most(cnf, flags, limit, name):
    if limit < 0:
        cnf.add()
    elif limit == 0:
        for lit in flags:
            cnf.add(-lit)
    elif limit < len(flags):
        # prefix[j] is forced when at least j+1 input flags seen so far are set.
        previous = []
        for i, lit in enumerate(flags):
            if len(previous) == limit:
                cnf.add(-lit, -previous[-1])
            if i == len(flags)-1:
                break
            current = [cnf.var(f'cap:{name}:{i}:{j}') for j in range(min(i+1, limit))]
            cnf.add(-lit, current[0])
            for j, old in enumerate(previous):
                cnf.add(-old, current[j])
                if j+1 < len(current):
                    cnf.add(-lit, -old, current[j+1])
            previous = current


def add_cofactor_caps(instance):
    n, k, c = instance.n, instance.k, instance.cnf
    limits = []
    essential_inputs = 0
    for j in range(n):
        lo, hi = (cofactor(n, instance.f, j, bit) for bit in (0, 1))
        essential = lo != hi
        essential_inputs += essential
        limits.append((k - max(lower_bound(n-1, lo), lower_bound(n-1, hi)), essential))
    # A function with at least two essential inputs cannot be a zero-cost wire.
    # Every essential input must reach some gate. Fixing it removes >=1 gate.
    impossible = essential_inputs >= 2 and any(limit < int(essential) for limit, essential in limits)
    instance.cofactor_refutation = impossible
    if impossible:
        c.add()
        return
    for j, (limit, _) in enumerate(limits, start=1):
        if limit >= k:
            continue
        # Count distinct gates, not occurrences of selectors or uses through fanout.
        by_gate = {}
        for gate, selector in instance.uses[j]:
            by_gate.setdefault(gate, []).append(selector)
        flags = []
        for gate, selectors in by_gate.items():
            flag = c.var(f'uses-pi:{j}:{gate}')
            for selector in selectors:
                c.add(-selector, flag)
            flags.append(flag)
        at_most(c, flags, limit, j)
