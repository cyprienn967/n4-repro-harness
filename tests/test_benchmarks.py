import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aig_exact.experiment import run_task
from aig_exact.plot import paired_measurements, paired_times, scatter_all


class BenchmarkTests(unittest.TestCase):
    def test_minimum_mismatch_is_saved_as_error(self):
        task = dict(n=2, hex='8', k=1, minimum=1, backend='external',
                    solver_argv=[sys.executable, '-c', 'print("s UNSATISFIABLE"); raise SystemExit(20)', '{cnf}'])
        with tempfile.TemporaryDirectory() as out:
            result = run_task(task, out)
            path = Path(result['directory'])
            self.assertEqual(result['status'], 'ERROR')
            self.assertEqual(result['expected_status'], 'SAT')
            self.assertEqual(result['solver_status'], 'UNSAT')
            saved = json.loads((path / 'result.json').read_text())
            self.assertEqual(saved['status'], 'ERROR')
            self.assertEqual(saved['solver_status'], 'UNSAT')
            self.assertEqual(saved['model'], [])
            self.assertFalse((path / 'solver.stdout').exists())
            self.assertNotIn('solver.stdout', saved['artifact_sha256'])
            self.assertFalse((path / 'instance.cnf').exists())
            self.assertNotIn('instance.cnf', saved['artifact_sha256'])
            self.assertRegex(saved['cnf_sha256'], r'^[0-9a-f]{64}$')

    def test_proof_run_removes_working_cnf(self):
        mock_solver = (
            'import sys; from pathlib import Path; '
            'cnf, proof = map(Path, sys.argv[1:]); '
            'assert cnf.is_file() and cnf.parent != proof.parent; '
            'proof.write_text("mock proof"); '
            'print("s UNSATISFIABLE"); raise SystemExit(20)'
        )
        task = dict(n=2, hex='8', k=0, backend='external',
                    solver_argv=[sys.executable, '-c', mock_solver, '{cnf}', '{proof}'])
        with tempfile.TemporaryDirectory() as out:
            result = run_task(task, out)
            path = Path(result['directory'])
            self.assertEqual(result['status'], 'UNSAT')
            self.assertTrue(result['proof_available'])
            self.assertIn('proof.drat', result['artifact_sha256'])
            self.assertNotIn('instance.cnf', result['artifact_sha256'])
            self.assertFalse((path / 'instance.cnf').exists())
            self.assertFalse(Path(result['solver_argv'][-2]).exists())
            self.assertEqual(run_task(task, out, resume=True)['timestamp_utc'], result['timestamp_utc'])

    def test_plot_keeps_budgets_paired_and_excludes_incomplete_results(self):
        def run(label, f, k, status, seconds):
            return dict(run_id=f'{label}-{f}-{k}', status=status, solve_wall_seconds=seconds,
                        task=dict(label=label, n=2, hex=f, minimum=1, k=k,
                                  options=dict(model='paper')))

        rows = [
            run('x', '8', 1, 'SAT', 1), run('y', '8', 1, 'SAT', 4),
            run('y', '8', 0, 'UNSAT', 2), run('x', '8', 0, 'UNSAT', 5),
            run('x', '6', 1, 'SAT', 1), run('y', '6', 1, 'TIMEOUT', 10),
            run('x', 'a', 0, 'UNSAT', 3), run('y', 'a', 1, 'SAT', 2),
        ]
        times, missing, incomplete = paired_times(rows, 'x', 'y')
        self.assertEqual(times, {'SAT': [(1, 4)], 'UNSAT': [(5, 2)]})
        self.assertEqual((missing, incomplete), (2, 1))

    def test_conflicts_keep_zeros_and_exclude_missing_counts(self):
        def run(label, f, k, status, conflicts):
            return dict(run_id=f'{label}-{f}-{k}', status=status, conflicts=conflicts,
                        task=dict(label=label, n=2, hex=f, minimum=1, k=k))

        rows = [
            run('x', '8', 1, 'SAT', 0), run('y', '8', 1, 'SAT', 15),
            run('x', '8', 0, 'UNSAT', 0), run('y', '8', 0, 'UNSAT', 0),
            run('x', '6', 1, 'SAT', None), run('y', '6', 1, 'SAT', 0),
        ]
        points, missing, incomplete = paired_measurements(rows, 'x', 'y')
        self.assertEqual(points, {'SAT': [(0, 15)], 'UNSAT': [(0, 0)]})
        self.assertEqual((missing, incomplete), (0, 1))

    def test_batch_plots_each_comparable_pair_once(self):
        rows = [dict(run_id=label, status='SAT', conflicts=count,
                     task=dict(label=label, n=2, hex='8', minimum=1, k=1))
                for label, count in [('a:b', 0), ('a-b', 1), ('c', 2), ('no-count', None)]]
        with tempfile.TemporaryDirectory() as out, patch('aig_exact.plot.draw_scatter') as draw:
            scatter_all(iter(rows), out)
            calls = [call.args for call in draw.call_args_list]
        self.assertEqual([args[1:3] for args in calls], [('a-b', 'a:b'), ('a-b', 'c'), ('a:b', 'c')])
        self.assertEqual(len({args[3] for args in calls}), 3)
