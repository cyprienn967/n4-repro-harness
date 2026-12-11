import itertools
import unittest

from aig_exact import circuit
from aig_exact.boolean import inputs, mask
from aig_exact.encode import Instance, Options
from aig_exact.output_directed import maximal_failed_supports
from cadical_helper import CADICAL, solve
from reference_minima import MINIMA


def cuts_exclude(cuts, supports):
    return any(all(actual & ~upper == 0 for actual, upper in zip(supports, triple))
               for triple in cuts)


class SupportCuts(unittest.TestCase):
    def test_every_realizable_two_input_triple_survives(self):
        n = 2
        tables = range(1, mask(n))  # Every nonconstant signed pin function.
        support = {f: sum(1 << j for j in range(n) if any(
            ((f >> x) ^ (f >> (x ^ (1 << j)))) & 1 for x in range(1 << n)))
            for f in tables}
        for a, b, c in itertools.product(tables, repeat=3):
            for mixed, target in ((False, a & b & c), (True, a & (b | c))):
                cuts = maximal_failed_supports(n, target, mixed)
                self.assertFalse(cuts_exclude(cuts, (support[a], support[b], support[c])),
                                 (a, b, c, mixed))

    def test_support_cuts_distinguish_the_two_shapes(self):
        a, b, c = inputs(3)
        target = a & (b | c)
        self.assertTrue(cuts_exclude(maximal_failed_supports(3, target, False), (1, 2, 4)))
        self.assertFalse(cuts_exclude(maximal_failed_supports(3, target, True), (1, 2, 4)))


@unittest.skipUnless(CADICAL, 'requires CaDiCaL 3+')
class OutputDirectedEncoding(unittest.TestCase):
    def test_signed_pins_both_shapes_and_output_phases(self):
        a, b, c = inputs(3)
        full = mask(3)
        opt = Options(model='paper-aig', encoding='output-directed', symmetries='A')
        for mixed, inverted in itertools.product((False, True), repeat=2):
            inner = b | (full ^ c) if mixed else b & (full ^ c)
            f = ((full ^ a) & inner) ^ (full if inverted else 0)
            inst = Instance(3, f, 2, opt)
            assumptions = [pin[s] for s, pin in enumerate(inst.pins, start=1)]
            assumptions.extend((inst.signs[0], -inst.signs[1], inst.signs[2],
                                inst.mixed if mixed else -inst.mixed,
                                inst.phase if inverted ^ inst.output_phase else -inst.phase))
            sat, model = solve(inst.cnf, assumptions)
            self.assertTrue(sat, (mixed, inverted))
            self.assertEqual(circuit.simulate(inst.decode(model)), f)

    def test_shared_intermediate_and_complemented_prefix(self):
        # g = a & b feeds both branches of g XOR c.
        a, b, c = inputs(3)
        f = (a & b) ^ c
        opt = Options(model='paper-aig', encoding='output-directed', symmetries='NARCS', cofactor_caps=True)
        inst = Instance(3, f, 4, opt)
        fixed = (*inst.pairs[4][1, 2], *inst.pairs[5][3, 4],
                 inst.pins[0][5], inst.pins[1][3], inst.pins[2][4])
        sat, model = solve(inst.cnf, fixed)
        self.assertTrue(sat)
        self.assertEqual(circuit.simulate(inst.decode(model)), f)

    def test_known_boundaries_and_complements(self):
        variants = (('output-directed', ''), ('output-directed', 'NARCS'), ('output-directed', 'NARCOS'),
                    ('ditt', 'NARCS'), ('msv', 'NARCS'))
        for encoding, flags in variants:
            opt = Options(model='paper-aig', encoding=encoding, symmetries=flags, cofactor_caps=bool(flags))
            for rep, minimum in MINIMA.items():
                for f in (rep, mask(3) ^ rep):
                    for k in (minimum, minimum - 1):
                        if k < 0:
                            continue
                        inst = Instance(3, f, k, opt)
                        sat, model = solve(inst.cnf)
                        self.assertEqual(sat, k == minimum, (encoding, flags, f, k))
                        if sat:
                            self.assertEqual(circuit.simulate(inst.decode(model)), f)

    def test_unused_prefix_gate_with_empty_flags(self):
        a, b, c = inputs(3)
        f = a & b & c
        for flags, expected in (('', True), ('A', False)):
            opt = Options(model='paper-aig', encoding='output-directed', symmetries=flags)
            inst = Instance(3, f, 3, opt)
            # Using only primary inputs for the tail leaves the prefix gate unused.
            fixed = [pin[source] for source, pin in enumerate(inst.pins, start=1)]
            sat, model = solve(inst.cnf, fixed)
            self.assertEqual(sat, expected, flags)
            if sat:
                self.assertEqual(circuit.simulate(inst.decode(model)), f)
                self.assertEqual(inst.metadata()['query'], 'minimal-search')

    def test_operator_order_between_prefix_and_inner_tail(self):
        a, b = inputs(2)
        f = a ^ b
        for flags, prefix_is_or, expected in (('NARCS', True, True),
                                              ('NARCOS', True, False),
                                              ('NARCOS', False, True)):
            opt = Options(model='paper-aig', encoding='output-directed', symmetries=flags)
            inst = Instance(2, f, 3, opt)
            pin_a, pin_b, pin_c = inst.pins
            sign_a, sign_b, sign_c = inst.signs
            fixed = [*inst.pairs[3][1, 2], pin_a[3], pin_b[1], pin_c[2],
                     inst.mixed, -inst.phase]
            fixed.extend(var if prefix_is_or or pair == (1, 1) else -var
                         for pair, var in inst.operators[3].items())
            # XOR can put OR in either gate and negate the AND result.
            fixed.extend((-sign_a, sign_b, sign_c) if prefix_is_or
                         else (sign_a, -sign_b, -sign_c))
            sat, model = solve(inst.cnf, fixed)
            self.assertEqual(sat, expected, (flags, prefix_is_or))
            if sat:
                self.assertEqual(circuit.simulate(inst.decode(model)), f)
