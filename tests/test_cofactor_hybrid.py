import itertools
import unittest
from aig_exact import circuit
from aig_exact.boolean import orbit
from aig_exact.cnf import CNF
from aig_exact.cofactor_hybrid import at_most, lower_bound
from aig_exact.encode import Instance, Options
from cadical_helper import CADICAL, solve
from reference_minima import MINIMA


@unittest.skipUnless(CADICAL, 'requires CaDiCaL 3+')
class CofactorHybrid(unittest.TestCase):
    def test_at_most_including_impossible_and_vacuous_limits(self):
        for cap in range(-1, 6):
            cnf = CNF()
            flags = [cnf.var(f'flag:{i}') for i in range(4)]
            at_most(cnf, flags, cap, 'test')
            for bits in itertools.product((0, 1), repeat=len(flags)):
                assumptions = [lit if bit else -lit for lit, bit in zip(flags, bits)]
                self.assertEqual(solve(cnf, assumptions)[0], sum(bits) <= cap)

    def test_three_input_boundaries_and_witnesses(self):
        options = Options(encoding='hybrid-unsat', model='paper-aig', symmetries='NARCS')
        for rep, size in MINIMA.items():
            for table in orbit(3, rep):
                for k in {size, max(0, size-1)}:
                    instance = Instance(3, table, k, options)
                    sat, model = solve(instance.cnf)
                    self.assertEqual(sat, k == size, (table,k))
                    if sat:
                        self.assertEqual(circuit.simulate(instance.decode(model)), table)

    def test_dimension_five_projection_and_signed_tree(self):
        from aig_exact.boolean import inputs
        a,b,c,d,e = inputs(5)
        options = Options(encoding='hybrid-unsat', model='paper-aig', symmetries='NARCS')
        f = ((a & ~b) | c) & (d | e)
        self.assertEqual(lower_bound(4, 0xff00), 0)
        for k in (3,4):
            instance = Instance(5, f, k, options)
            sat, model = solve(instance.cnf)
            self.assertEqual(sat, k == 4)
            if sat:
                self.assertEqual(circuit.simulate(instance.decode(model)), f)
