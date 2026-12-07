import unittest

from aig_exact.boolean import inputs, mask
from aig_exact.circuit import simulate
from aig_exact.encode import Instance, Options
from cadical_helper import CADICAL, solve
from reference_minima import MINIMA


@unittest.skipUnless(CADICAL, 'requires CaDiCaL')
class BackwardDemands(unittest.TestCase):
    def test_reference_boundaries_with_output_complements(self):
        opt = Options(model='paper-aig', encoding='bde', symmetries='NARCS')
        for rep, minimum in MINIMA.items():
            for f in (rep, rep ^ mask(3)):
                for k in {minimum, max(0, minimum - 1)}:
                    inst = Instance(3, f, k, opt)
                    sat, model = solve(inst.cnf)
                    self.assertEqual(sat, k == minimum, (f, k))
                    if sat:
                        self.assertEqual(simulate(inst.decode(model)), f)

    def test_dont_care_on_a_live_wire(self):
        a, b, c = inputs(3)
        inst = Instance(3, a & b & c, 2, Options(model='paper-aig', encoding='bde', symmetries='A'))
        wire = (*inst.pairs[4][1, 2], *inst.pairs[5][3, 4])
        and_ops = [inst.cnf.names.index(f'op:{i}:8') + 1 for i in (4, 5)]
        for row, expected in ((0, True), (7, False)):
            zero, one = inst.demands[4][row]
            sat, _ = solve(inst.cnf, [*wire, *and_ops, -zero, -one])
            self.assertEqual(sat, expected)

    def test_reconvergent_consumers_share_demands(self):
        a, b, c = inputs(3)
        f = (a & b) ^ c
        inst = Instance(3, f, 4, Options(model='paper-aig', encoding='bde', symmetries='NARCS'))
        fixed = (*inst.pairs[4][1, 2], *inst.pairs[5][3, 4],
                 *inst.pairs[6][3, 4], *inst.pairs[7][5, 6])
        sat, model = solve(inst.cnf, fixed)
        self.assertTrue(sat)
        self.assertEqual(simulate(inst.decode(model)), f)
        # Port 1 of gates 5 and 6 reads the same predecessor, gate 4.
        opposite = [inst.cnf.names.index(f'd:port:{gate}:1:3:{bit}') + 1
                    for gate, bit in ((5, 0), (6, 1))]
        self.assertFalse(solve(inst.cnf, [*fixed, *opposite])[0])
