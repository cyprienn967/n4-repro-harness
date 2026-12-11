"""A connected two-gate output cone over a shared DITT prefix.

The penultimate gate feeds the output in a connected, topologically ordered
single-output circuit. Up to wire and output complements, its two possible
tails are A & B & C and A & (B | C). Each pin selects any earlier signal.
The support cuts below preserve every minimum circuit.
"""
from functools import lru_cache
from itertools import combinations

from .boolean import mask
from .paper_encode import PaperInstance


@lru_cache(maxsize=6)
def projection_cells(n):
    """Bitsets of rows agreeing on each primary-input mask."""
    result = []
    for support in range(1 << n):
        cells = {}
        for row in range(1 << n):
            key = row & support
            cells[key] = cells.get(key, 0) | (1 << row)
        result.append(tuple(cells.values()))
    return tuple(result)


def closures(cells, rows):
    # The cells of a given projection are disjoint, so their sum is their union.
    return [sum(cell for cell in partition if cell & rows) for partition in cells]


@lru_cache(maxsize=64)
def maximal_failed_supports(n, positive, mixed):
    """Maximal triples of upper bounds on pin supports ruled out by the target."""
    full = mask(n)
    negative = full ^ positive
    cells = projection_cells(n)
    need = closures(cells, positive)
    failed = set()
    for a, a_on in enumerate(need):
        # When the output is zero but A is forced on, B and C in the OR
        # must both be off. Each pin is constant within a projection cell.
        off = closures(cells, negative & a_on) if mixed else None
        for b, b_on in enumerate(need):
            for c, c_on in enumerate(need):
                if mixed:
                    impossible = (a_on == full or off[b] == full or off[c] == full
                                  or bool(positive & off[b] & off[c]))
                else:
                    impossible = (full in (a_on, b_on, c_on)
                                  or bool(negative & a_on & b_on & c_on))
                # A forced constant pin collapses at least one of the two
                # tail gates, which is impossible in a minimum circuit.
                if impossible:
                    failed.add((a, b, c))

    # Failure persists for smaller supports. Test the immediate supersets
    # to emit a single clause per maximal failure.
    supersets = [[s | (1 << j) for j in range(n) if not s & (1 << j)]
                 for s in range(1 << n)]
    return tuple((a, b, c) for a, b, c in sorted(failed)
                 if not any((s, b, c) in failed for s in supersets[a])
                 and not any((a, s, c) in failed for s in supersets[b])
                 and not any((a, b, s) in failed for s in supersets[c]))


def xor_bit(cnf, left, right, name):
    if abs(left) == cnf.true:
        return -right if left == cnf.true else right
    z = cnf.var(name)
    cnf.add(left, right, -z)
    cnf.add(-left, -right, -z)
    cnf.add(-left, right, z)
    cnf.add(left, -right, z)
    return z


class OutputDirectedInstance(PaperInstance):
    tail_gates = 2

    def __init__(self, n, f, k, options):
        super().__init__(n, f, k, options)
        self.support_cuts = 0
        self.row_pairs = 0
        if not getattr(self, 'cofactor_refutation', False):
            self.add_support_cuts()
            self.add_row_pairs()

    def select_bits(self, name, selectors, source_bits, width):
        """Multiplex a truth table or an input-reachability vector."""
        c = self.cnf
        bits = tuple(c.var(f'{name}:{i}') for i in range(width))
        for source, sel in selectors.items():
            for out, bit in zip(bits, source_bits[source], strict=True):
                if abs(bit) == c.true:
                    c.add(-sel, out if bit == c.true else -out)
                else:
                    c.equal(out, bit, (sel,))
        return bits

    def build_output(self):
        c = self.cnf
        last = self.n + self.k
        inner = last - 1
        sources = range(1, inner)
        self.pins = [{s: c.var(f'tail-select:{name}:{s}') for s in sources}
                     for name in 'ABC']
        direct, left, right = self.pins
        for pin in self.pins:
            c.exactly_one(list(pin.values()))
        for j in sources:
            for h in range(1, j + 1):
                c.add(-left[j], -right[h])

        # Expose the two actual binary steps to NARCS and the common cofactor
        # bounds. In particular A, B and C do not count as three output reads.
        self.values[inner] = {}
        self.values[last] = {}
        self.pairs[inner] = {(j, h): (left[j], right[h]) for j, h in combinations(sources, 2)}
        self.pairs[last] = {(j, inner): (direct[j],) for j in sources}
        for j in sources:
            self.uses[j].extend(((inner, left[j]), (inner, right[j]), (last, direct[j])))
        self.uses[inner].append((last, c.true))
        self.output = {i: c.true if i == last else -c.true for i in self.values}

        self.mixed = c.var('tail:inner-is-or')
        self.phase = c.var('tail:output-inverted')
        self.signs = [c.var(f'tail:complement:{name}') for name in 'ABC']
        if 'O' in self.options.symmetries and self.k > self.tail_gates:
            # Express the inner gate as a signed AND and normalize its value at
            # zero. Its three operator bits are the left sign, the right sign,
            # and whether those signs agree, respectively.
            left_sign, right_sign = self.signs[1:]
            self.operators[inner] = {
                (0, 1): xor_bit(c, left_sign, self.mixed, f'f:{inner}:01'),
                (1, 0): xor_bit(c, right_sign, self.mixed, f'f:{inner}:10'),
                (1, 1): -xor_bit(c, left_sign, right_sign, f'f:{inner}:11:inverted'),
            }
        rows = range(1, 1 << self.n)
        tables = {s: tuple(self.value(s, t) for t in rows) for s in sources}
        self.raw_pins = []
        signed = []
        for name, selectors, sign in zip('ABC', self.pins, self.signs):
            # Every prefix signal in the paper encoding is zero at row zero.
            raw = (-c.true,) + self.select_bits(f'tail:{name}', selectors, tables, len(rows))
            self.raw_pins.append(raw)
            signed.append([xor_bit(c, bit, sign, f'tail:signed:{name}:{t}')
                           for t, bit in enumerate(raw)])

        for t, (pin_a, pin_b, pin_c) in enumerate(zip(*signed)):
            # Literal 'one' is true iff the signed tail must produce 1 here.
            one = -self.phase if (self.target >> t) & 1 else self.phase
            c.add(-one, pin_a)
            c.add(-one, self.mixed, pin_b)
            c.add(-one, self.mixed, pin_c)
            c.add(-one, -self.mixed, pin_b, pin_c)
            c.add(one, self.mixed, -pin_a, -pin_b, -pin_c)
            c.add(one, -self.mixed, -pin_a, -pin_b)
            c.add(one, -self.mixed, -pin_a, -pin_c)

    def order_operators(self, i):
        # The last gate uses the inner gate, so their fan-in pairs cannot tie.
        if i < self.n + self.k - 1:
            super().order_operators(i)

    def add_support_cuts(self):
        c = self.cnf
        # reach[s][j] is true iff input j is an ancestor of signal s.
        reach = {s: tuple(c.true if j == s - 1 else -c.true for j in range(self.n))
                 for s in range(1, self.n + 1)}
        for gate, ports in self.ports.items():
            left, right = [self.select_bits(f'reach:{gate}:port:{p}', port, reach, self.n)
                           for p, port in enumerate(ports)]
            merged = tuple(c.var(f'reach:{gate}:{j}') for j in range(self.n))
            for z, a, b in zip(merged, left, right):
                c.and_gate(-z, -a, -b)
            reach[gate] = merged
        pins = [self.select_bits(f'tail:reach:{name}', pin, reach, self.n)
                for name, pin in zip('ABC', self.pins)]
        for inverted in (False, True):
            positive = self.target ^ (mask(self.n) if inverted else 0)
            phase_guard = -self.phase if inverted else self.phase
            for mixed in (False, True):
                shape_guard = -self.mixed if mixed else self.mixed
                for supports in maximal_failed_supports(self.n, positive, mixed):
                    outside = [bit for pin, support in zip(pins, supports)
                               for j, bit in enumerate(pin) if not support & (1 << j)]
                    c.add(phase_guard, shape_guard, *outside)
                    self.support_cuts += 1

    def add_row_pairs(self):
        c = self.cnf
        for x, y in combinations(range(1 << self.n), 2):
            if ((self.target >> x) ^ (self.target >> y)) & 1:
                # Input and output complements cancel when comparing two rows.
                differences = [xor_bit(c, raw[x], raw[y], f'tail:diff:{name}:{x}:{y}')
                               for name, raw in zip('ABC', self.raw_pins)]
                c.add(*differences)
                self.row_pairs += 1

    def metadata(self):
        return dict(super().metadata(), query='minimal-search', tail_gates=2, support_cuts=self.support_cuts,
                    opposite_row_pairs=self.row_pairs,
                    selection_semantics='DITT prefix, exactly one source per tail pin')

    def decode(self, model):
        positive = {v for v in model if v > 0}
        gates, literals = self.decode_gates(positive, self.gate_encodings)
        pins = []
        for selectors, sign in zip(self.pins, self.signs):
            source = next(s for s, sel in selectors.items() if sel in positive)
            pins.append(literals[source] ^ int(sign in positive))
        pin_a, pin_b, pin_c = pins
        inner = self.n + self.k - 1
        is_or = int(self.mixed in positive)
        gates.append([pin_b ^ is_or, pin_c ^ is_or])
        gates.append([pin_a, 2 * inner + is_or])
        out = (2 * (inner + 1)) ^ int(self.phase in positive) ^ self.output_phase
        return dict(n=self.n, gates=gates, output=out)
