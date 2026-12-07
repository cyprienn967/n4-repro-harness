"""Backward demand semantics for normalized, signed two-input AND/OR gates."""
from itertools import combinations

from .boolean import mask, validate
from .cnf import CNF
from .cofactor_hybrid import add_cofactor_caps
from .paper_encode import PaperInstance


class BDEInstance(PaperInstance):
    """Share structural symmetry clauses and witness decoding with the paper model."""

    def __init__(self, n, f, k, options):
        validate(n, f)
        if k < 0:
            raise ValueError('k must be nonnegative')
        self.n, self.f, self.k, self.options = n, f, k, options
        self.cnf = c = CNF()
        self.output_phase = f & 1
        self.target = f ^ (mask(n) if self.output_phase else 0)
        self.demands, self.pairs, self.operators = {}, {}, {}
        self.uses = {j: [] for j in range(n + k + 1)}
        for gate in range(n + 1, n + k + 1):
            self.demands[gate] = self.demand_rows(f'gate:{gate}')
            ports = []
            selectors = []
            for p in range(2):
                port = self.demand_rows(f'port:{gate}:{p}')
                select = {j: c.var(f's:{gate}:{p}:{j}') for j in range(1, gate)}
                c.exactly_one(list(select.values()))
                for j, sel in select.items():
                    self.uses[j].append((gate, sel))
                    for t, demands in enumerate(port):
                        if j <= n:
                            pi_bit = (t >> (j - 1)) & 1
                            c.add(-sel, -demands[1 - pi_bit])
                        else:
                            for b in (0, 1):
                                c.add(-sel, -demands[b], self.demands[j][t][b])
                ports.append(port)
                selectors.append(select)
            a, b = selectors
            self.pairs[gate] = {(j, h): (a[j], b[h]) for j, h in combinations(a, 2)}
            for j in a:
                for h in range(1, j + 1):
                    c.add(-a[j], -b[h])
            self.encode_operator(gate, *ports)

        if k and 'A' in options.symmetries:
            # In a live single-output chain the final step must drive the output.
            self.output = {i: c.true if i == n + k else -c.true for i in self.pairs}
        else:
            sources = self.pairs if k else range(n + 1)
            self.output = {i: c.var(f'output:{i}') for i in sources}
            c.exactly_one(list(self.output.values()))
        for i, sel in self.output.items():
            if sel == -c.true:
                continue
            for t in range(1 << n):
                bit = (self.target >> t) & 1
                if i > n:
                    c.add(-sel, self.demands[i][t][bit])
                elif bit != (((t >> (i - 1)) & 1) if i else 0):
                    c.add(-sel)
        self.symmetry_clauses()
        if options.cofactor_caps:
            add_cofactor_caps(self)

    def demand_rows(self, name):
        rows = []
        for t in range(1 << self.n):
            zero = self.cnf.var(f'd:{name}:{t}:0')
            one = self.cnf.var(f'd:{name}:{t}:1')
            self.cnf.add(-zero, -one)
            rows.append((zero, one))
        return rows

    def encode_operator(self, gate, left, right):
        c = self.cnf
        operators = {op: c.var(f'op:{gate}:{op:x}') for op in (0x8, 0xe, 0x4, 0x2)}
        c.exactly_one(list(operators.values()))
        # The decoder and optional O symmetry use the three normal-operator
        # bits. These identify a gate type once, independently of the rows.
        self.operators[gate] = {}
        for p, q in ((0, 1), (1, 0), (1, 1)):
            bit = c.var(f'f:{gate}:{p}{q}')
            self.operators[gate][p, q] = bit
            for op, sel in operators.items():
                c.add(-sel, bit if op & (1 << (2*p + q)) else -bit)
        for op, sel in operators.items():
            # AND requires both 1s, OR requires both 0s. For the opposite
            # output a single controlling input suffices. Flip signed ports.
            both = int(op != 0xe)
            a = both ^ int(op == 0x2)
            b = both ^ int(op == 0x4)
            for out, lpin, rpin in zip(self.demands[gate], left, right):
                c.add(-sel, -out[both], lpin[a])
                c.add(-sel, -out[both], rpin[b])
                c.add(-sel, -out[1-both], lpin[1-a], rpin[1-b])

    def metadata(self):
        return dict(super().metadata(), selection_semantics='one source per ordered port',
                    gate_budget='exactly k live gates' if 'A' in self.options.symmetries
                    else 'k gate slots, unused steps permitted')
