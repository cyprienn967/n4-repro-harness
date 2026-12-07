"""Compare NARCS synthesis encodings at exact-minimum and one-below budgets."""
import argparse
import json
import math
import os
from pathlib import Path
import random
import subprocess
import sys
from aig_exact import analysis, boolean, solver
from aig_exact.experiment import dump, provenance

ENCODINGS = ('hybrid-unsat', 'msv', 'ditt')


def read_minima(paths, n):
    minima = {}
    for path in paths:
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        if data.get('n') != n:
            raise ValueError(f'{path}: expected n={n}')
        for row in data['functions']:
            if row['status'] != 'EXACT':
                continue
            if row.get('model', data.get('model')) != 'paper-aig':
                raise ValueError(f'{path}: only restricted paper-aig minima are accepted')
            f, k = int(row['hex'], 16), row['minimum']
            boolean.validate(n, f)
            if type(k) is not int or k < 0:
                raise ValueError(f'{path}: invalid minimum')
            if f in minima and minima[f]['minimum'] != k:
                raise ValueError(f'{path}: conflicting minima for {f:x}')
            minima[f] = dict(n=n, model='paper-aig', hex=boolean.hex_tt(n, f),
                             status='EXACT', minimum=k)
        print(f'Read exact minima from {path}', flush=True)
    return minima


def cli(*args):
    return subprocess.run([sys.executable, '-m', 'aig_exact', *map(str, args)]).returncode


def summarize(out, benchmark_path, tasks, encodings=ENCODINGS):
    def key(task):
        # Resume keys ignore the time limit. Keep distinct settings and labels apart.
        return json.dumps({k: v for k, v in task.items() if k != 'timeout'}, sort_keys=True)
    selected = {key(task) for task in tasks}
    raw = [row for row in analysis.load_results(benchmark_path) if key(row['task']) in selected]
    output_study = 'output-directed' in encodings
    bde_study = 'bde' in encodings
    study = 'hybrid-unsat' in encodings or output_study or bde_study
    if study:
        source = provenance()['source_sha256']
        binary = solver.prepare('cadical')[1]['solver_binary_sha256']
        raw = [row for row in raw if row['provenance']['source_sha256'] == source
               and row['provenance']['solver_binary_sha256'] == binary]
    if not raw:
        return False
    flat = [analysis.flatten(row) for row in raw]
    direct = {(row['task']['hex'], row['task']['k']) for row in raw
              if row['instance'].get('cofactor_refutation')}
    if study:
        for row in flat:
            row['cofactor_refutable'] = (row['hex'], row['k']) in direct
    if output_study:
        for row, original in zip(flat, raw):
            inst = original['instance']
            for field in ('tail_gates', 'support_cuts', 'opposite_row_pairs'):
                row[field] = inst.get(field, 0)
    if bde_study:
        for row, original in zip(flat, raw):
            actual = original.get('solver_status', original['status'])
            row.update(task_wall_seconds=original['task_wall_seconds'], solver_status=actual,
                       agrees_with_minimum=(actual == original['expected_status']
                                            if actual in ('SAT', 'UNSAT') else None),
                       witness_verified=original.get('witness_verified'), error=original.get('error'))
    analysis.write_csv(out / 'comparison.csv', flat)
    groups = {}
    for row in raw:
        task = row['task']
        groups.setdefault((task['n'], task['hex'], task['k']), {})[task['options']['encoding']] = row
    matched = [group for group in groups.values() if all(enc in group and group[enc]['status'] in ('SAT', 'UNSAT') for enc in encodings)]
    summary = []
    splits = ('ALL', 'SAT', 'UNSAT')
    if study:
        splits = ('UNSAT', 'UNSAT_AFTER_COFACTOR_BOUND')
        if any(t['minimum'] == t['k'] for t in tasks):
            splits += ('SAT',)
    if bde_study:
        splits += ('ALL',)
    for enc in encodings:
        rows = [row for row in raw if row['task']['options']['encoding'] == enc]
        counts = {s: sum(r['status'] == s for r in rows) for s in ('SAT', 'UNSAT', 'TIMEOUT', 'UNKNOWN', 'ERROR')}
        print(f'{enc.upper():6}: {counts}', flush=True)
        for status in splits:
            shared = [group[enc] for group in matched if status == 'ALL' or group[enc]['status'] == status]
            if status == 'UNSAT_AFTER_COFACTOR_BOUND':
                shared = [group[enc] for group in matched if group[enc]['status'] == 'UNSAT'
                          and (group[enc]['task']['hex'], group[enc]['task']['k']) not in direct]
            summary.append(dict(encoding=enc, status=status, matched_queries=len(shared),
                                conflicts=sum(r['conflicts'] for r in shared) if all(r.get('conflicts') is not None for r in shared) else None,
                                solve_wall_seconds=sum(analysis.wall_seconds(r) for r in shared),
                                encode_wall_seconds=sum(r['encode_wall_seconds'] for r in shared),
                                status_counts_all_queries=counts))
            if output_study or bde_study:
                expected = 'SAT' if status == 'SAT' else 'UNSAT'
                split_rows = [r for r in rows if status == 'ALL' or r['expected_status'] == expected]
                if status == 'UNSAT_AFTER_COFACTOR_BOUND':
                    split_rows = [r for r in split_rows if (r['task']['hex'], r['task']['k']) not in direct]
                summary[-1]['status_counts_for_split'] = {
                    s: sum(r['status'] == s for r in split_rows) for s in counts}
                if bde_study:
                    item = summary[-1]
                    item['task_wall_seconds'] = sum(r['task_wall_seconds'] for r in shared)
                    item['task_wall_seconds_including_incomplete'] = sum(r['task_wall_seconds'] for r in split_rows)
                    item['propagations'] = (sum(r['propagations'] for r in shared)
                                            if all(r.get('propagations') is not None for r in shared) else None)
                    for field in ('variables', 'clauses'):
                        item[field] = sum(r['instance'][field] for r in shared)
                    item['agrees_with_minimum'] = sum(r['status'] == r['expected_status'] for r in split_rows)
                    item['disagrees_with_minimum'] = sum(
                        r.get('solver_status') in ('SAT', 'UNSAT') and r['solver_status'] != r['expected_status']
                        for r in split_rows)
    dump(out / 'summary.json', dict(matched_queries=len(matched), observed_queries=len(groups), comparisons=summary))
    print(f'Fair comparison on {len(matched)} queries completed by all three encodings:', flush=True)
    for status in splits:
        print(f'{status}:', flush=True)
        for row in summary:
            if row['status'] == status:
                print(f"  {row['encoding']:6} queries={row['matched_queries']} conflicts={row['conflicts']} solve={row['solve_wall_seconds']:.3f}s encode={row['encode_wall_seconds']:.3f}s", flush=True)
    print(f'Results: {out / "comparison.csv"} and {out / "summary.json"}', flush=True)
    return len(raw) == len(tasks) and all(r['status'] in ('SAT', 'UNSAT') for r in raw)


def main(encodings=ENCODINGS, unsat_study=False):
    output_study = 'output-directed' in encodings
    bde_study = 'bde' in encodings
    fixed_cohort = output_study or bde_study
    if fixed_cohort:
        name = 'bde' if bde_study else 'output-directed'
        description = f'Compare {name}, DITT and MSV on the fixed 218-class n=4 cohort'
        default_out = f'results/n4-{name}-NARCS'
    elif unsat_study:
        description = 'Compare hybrid-unsat/MSV/DITT with NARCS'
        default_out = 'results/n4-hybrid-unsat-msv-ditt-NARCS'
    else:
        description = __doc__
        default_out = 'results/n4-hybrid-msv-ditt-NARCS'
    p = argparse.ArgumentParser(description=description)
    if unsat_study:
        p.add_argument('--include-sat', action='store_true', help='Also benchmark the exact minimum')
    p.add_argument('--workers', type=int, default=int(os.environ.get('N4_WORKERS', '8')))
    p.add_argument('--timeout', type=float, default=float(os.environ.get('N4_TIMEOUT', '1800')))
    p.add_argument('--out', type=Path, default=Path(default_out))
    if fixed_cohort:
        cohort = Path(__file__).resolve().parents[1] / 'configs/n4-known-minima-218.json'
        p.set_defaults(n=4, minima=[cohort], limit=None)
        p.add_argument('--unsat-only', dest='include_sat', action='store_false',
                       help='Benchmark only one gate below the minimum')
    else:
        p.add_argument('--minima', type=Path, nargs='+', help='Optional existing paper-aig minima.json files; both halves accepted')
        p.add_argument('--n', type=int, choices=(3, 4), default=4, help='Use 3 for a short end-to-end check')
        p.add_argument('--limit', type=int, help='First N representatives only, for a smoke test')
    args = p.parse_args()
    if args.workers < 1 or not math.isfinite(args.timeout) or args.timeout <= 0 or (args.limit is not None and args.limit < 1):
        p.error('workers/timeout/limit must be positive and finite')
    solver.prepare('cadical')
    args.out.mkdir(parents=True, exist_ok=True)
    values = list(boolean.representatives(args.n))
    expected_count = 222 if args.n == 4 else 14
    if len(values) != expected_count:
        raise ValueError('Unexpected NPN representative count')
    if args.limit is not None:
        values = values[:args.limit]
    sources = args.minima if args.minima is not None else (
        sorted(Path('results/n4-and-or').glob('half-*/minima.json')) if args.n == 4 else [])
    if not sources and args.minima is None and args.n == 4:
        sources = [Path(__file__).resolve().parents[1] / 'configs/n4-known-minima-218.json']
    missing_explicit = [path for path in sources if not path.is_file()]
    if missing_explicit:
        raise FileNotFoundError(f'Missing minima files: {missing_explicit}')
    # Only the explicitly selected existing minima files define this workload.
    # Never search for missing minima or import new ones from a previous search.
    minima = read_minima(sources, args.n)
    known = [minima[f] for f in values if f in minima]
    skipped = [boolean.hex_tt(args.n, f) for f in values if f not in minima]
    if fixed_cohort and (len(minima) != 218 or set(skipped) != {'1669', '166b', '1681', '1683'}
                         or sum(row['minimum'] > 0 for row in known) != 216):
        raise ValueError('Frozen n=4 benchmark cohort does not match the original 218 solved classes')
    dump(args.out / 'skipped-functions.json', dict(n=args.n, functions=skipped))
    dump(args.out / 'minima.json', dict(n=args.n, model='paper-aig', functions=known,
                                      complete=not skipped, benchmark_only=True))
    print(f'n={args.n}: benchmarking {len(known)} solved classes; skipping {len(skipped)} without exact minima. No minima search.', flush=True)
    if not known:
        raise ValueError('No existing exact minima found; provide --minima with your existing minima.json files')
    tasks = []
    for row in known:
        for k in sorted({max(0, row['minimum']-1), row['minimum']}):
            if (unsat_study or fixed_cohort) and not args.include_sat and k == row['minimum']:
                continue
            for enc in encodings:
                options = dict(model='paper-aig', encoding=enc, symmetries='NARCS')
                if fixed_cohort:
                    options['cofactor_caps'] = True
                tasks.append(dict(n=args.n, hex=row['hex'], k=k, minimum=row['minimum'],
                                  options=options,
                                  backend='cadical', timeout=args.timeout,
                                  label=f'paper-aig-{enc}-NARCS:cadical'))
    random.Random(0).shuffle(tasks)
    manifest = args.out / 'manifest.jsonl'
    manifest.write_text(''.join(json.dumps(task, sort_keys=True) + '\n' for task in tasks))
    if fixed_cohort:
        design = f'{name} vs DITT vs MSV, with identical cofactor caps and NARCS'
    elif unsat_study:
        design = 'hybrid = SSV on primary-only first gate, then DITT, with cofactor caps'
    else:
        design = 'hybrid = first gate SSV, then DITT, with cofactor caps'
    print(f'{len(tasks)} benchmark jobs; {args.timeout:g}s per solver call; {args.workers} workers; {design}.', flush=True)
    if not tasks:
        return 2
    code = cli('run', '--manifest', manifest, '--out', args.out / 'benchmarks',
               '--workers', args.workers, '--timeout', args.timeout, '--resume')
    complete = summarize(args.out, args.out / 'benchmarks', tasks, encodings)
    return 0 if code == 0 and complete else 2


if __name__ == '__main__':
    raise SystemExit(main())
