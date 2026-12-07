"""The comparison must never launch synthesis to fill missing minima."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('compare_runner', Path(__file__).parents[1] / 'scripts/compare_encodings.py')
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class BenchmarkOnlyRunner(unittest.TestCase):
    def test_incomplete_minima_only_launch_selected_boundary_benchmarks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'existing-minima.json'
            source.write_text(json.dumps(dict(n=3, functions=[
                dict(n=3, hex='01', model='paper-aig', status='EXACT', minimum=2),
                dict(n=3, hex='06', model='paper-aig', status='INCOMPLETE', minimum=None),
            ])))
            original = source.read_bytes()
            out = root / 'out'
            # A previous unwanted search must not expand the selected workload.
            (out / 'minima-search').mkdir(parents=True)
            (out / 'minima-search/minima.json').write_text(json.dumps(dict(n=3, functions=[
                dict(n=3, hex='06', model='paper-aig', status='EXACT', minimum=4)])))
            with patch.object(sys, 'argv', ['runner', '--n', '3', '--minima', str(source), '--out', str(out)]), \
                 patch.object(runner.solver, 'prepare'), \
                 patch.object(runner, 'cli', return_value=0) as cli, \
                 patch.object(runner, 'summarize', return_value=True):
                self.assertEqual(runner.main(), 0)
            self.assertEqual(cli.call_count, 1)
            self.assertEqual(cli.call_args.args[0], 'run')
            tasks = [json.loads(line) for line in (out / 'manifest.jsonl').read_text().splitlines()]
            self.assertEqual(len(tasks), 6)
            self.assertEqual({t['hex'] for t in tasks}, {'01'})
            self.assertEqual({t['k'] for t in tasks}, {1, 2})
            self.assertEqual({t['options']['encoding'] for t in tasks}, {'hybrid-unsat', 'msv', 'ditt'})
            self.assertTrue(all(t['options']['symmetries'] == 'NARCS' for t in tasks))
            self.assertEqual(source.read_bytes(), original)
            self.assertFalse((out / 'missing-functions.txt').exists())
            self.assertIn('06', json.loads((out / 'skipped-functions.json').read_text())['functions'])

    def test_218_class_workload_has_1302_boundary_jobs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'existing-minima.json'
            excluded = {0x1669, 0x166b, 0x1681, 0x1683}
            values = list(runner.boolean.representatives(4))
            # Synthetic budgets test workload selection, not circuit complexity.
            source.write_text(json.dumps(dict(n=4, functions=[
                dict(n=4, hex=f'{f:04x}', model='paper-aig', status='EXACT',
                     minimum=0 if f in (0, 0xff) else 1)
                for f in values if f not in excluded])))
            out = root / 'out'
            with patch.object(sys, 'argv', ['runner', '--minima', str(source), '--out', str(out)]), \
                 patch.object(runner.solver, 'prepare'), \
                 patch.object(runner, 'cli', return_value=0) as cli, \
                 patch.object(runner, 'summarize', return_value=True):
                self.assertEqual(runner.main(), 0)
            self.assertEqual(cli.call_count, 1)
            self.assertEqual(cli.call_args.args[0], 'run')
            tasks = [json.loads(line) for line in (out / 'manifest.jsonl').read_text().splitlines()]
            self.assertEqual(len(tasks), 1302)
            self.assertEqual(len({t['hex'] for t in tasks}), 218)
            self.assertTrue(all(int(t['hex'], 16) not in excluded for t in tasks))
            self.assertEqual(sum(t['k'] == t['minimum'] for t in tasks), 654)
            self.assertEqual(sum(t['k'] < t['minimum'] for t in tasks), 648)

    def test_missing_minima_fail_without_any_solver_call(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'empty.json'
            source.write_text(json.dumps(dict(n=3, functions=[])))
            with patch.object(sys, 'argv', ['runner', '--n', '3', '--minima', str(source), '--out', str(root / 'out')]), \
                 patch.object(runner.solver, 'prepare'), \
                 patch.object(runner, 'cli') as cli:
                with self.assertRaisesRegex(ValueError, 'No existing exact minima'):
                    runner.main()
                cli.assert_not_called()

    def test_output_directed_uses_the_same_frozen_boundaries_for_all_three_encodings(self):
        encodings = ('output-directed', 'ditt', 'msv')
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            for flags, expected_sat in (([], 218), (['--unsat-only'], 0)):
                with patch.object(sys, 'argv', ['runner', '--out', str(out), *flags]), \
                     patch.object(runner.solver, 'prepare'), \
                     patch.object(runner, 'cli', return_value=0) as cli, \
                     patch.object(runner, 'summarize', return_value=True):
                    self.assertEqual(runner.main(encodings), 0)
                self.assertEqual(cli.call_count, 1)
                self.assertEqual(cli.call_args.args[0], 'run')
                tasks = [json.loads(line) for line in (out / 'manifest.jsonl').read_text().splitlines()]
                for enc in encodings:
                    group = [t for t in tasks if t['options']['encoding'] == enc]
                    self.assertEqual(sum(t['k'] == t['minimum'] for t in group), expected_sat)
                    self.assertEqual(sum(t['k'] == t['minimum'] - 1 for t in group), 216)
                    self.assertTrue(all(t['options']['cofactor_caps'] for t in group))
                    self.assertTrue(all(t['options']['symmetries'] == 'NARCS' for t in group))
                    self.assertFalse({t['hex'] for t in group} & {'1669', '166b', '1681', '1683'})
