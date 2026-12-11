"""Scatterplots for matched near-minimum benchmark instances."""
import csv
import json
import math
import re
from itertools import combinations
from pathlib import Path

from .analysis import load_results, wall_seconds


METRICS = ('conflicts', 'runtime')
ENCODING_NAMES = {
    'ssv': 'SSV',
    'msv': 'MSV',
    'ditt': 'DITT',
    'hybrid-unsat': 'Hybrid',
    'output-directed': 'Output-Directed',
    'bde': 'BDE',
}


def load_plot_rows(paths):
    """Accept benchmark directories and the harness's flat comparison exports."""
    reports = {}
    for row in load_results(*(p for p in paths if p.suffix.lower() != '.csv')):
        task = row['task']
        if not task.get('label'):
            # Reproduce writes unlabeled steps for every k under <campaign>/runs.
            record = Path(row['record_path'])
            campaign = record.parents[2]
            if campaign not in reports:
                report = campaign / 'minima.json'
                exact = {}
                if report.is_file():
                    for item in json.loads(report.read_text())['functions']:
                        if item['status'] == 'EXACT':
                            exact.update((step['run_id'], item['minimum'])
                                         for step in item.get('runs', []))
                reports[campaign] = exact
            minimum = reports[campaign].get(row['run_id'])
            if minimum is None:
                continue
            task.update(label=campaign.name, minimum=minimum)
        yield row
    for path in paths:
        if path.suffix.lower() != '.csv':
            continue
        with path.open(newline='', encoding='utf-8-sig') as stream:
            for row in csv.DictReader(stream):
                task = dict(label=row.get('label') or row['encoding'], n=int(row['n']),
                            hex=row['hex'], k=int(row['k']),
                            minimum=int(row['minimum']) if row.get('minimum') else None,
                            options={'model': row.get('model') or 'aig'})
                yield dict(task=task, run_id=row.get('run_id'), status=row['status'],
                           conflicts=int(row['conflicts']) if row.get('conflicts') else None,
                           solve_wall_seconds=float(row['solve_wall_seconds'])
                           if row.get('solve_wall_seconds') else None,
                           solver_init_wall_seconds=float(row.get('solver_init_wall_seconds') or 0))


def index_samples(rows, metric, labels=None):
    if metric not in METRICS:
        raise ValueError(f'Unknown plot metric {metric!r}')
    by_label = {}
    for row in rows:
        task = row['task']
        label = task.get('label')
        if not label or (labels is not None and label not in labels):
            continue
        minimum = task.get('minimum')
        if minimum is not None and task['k'] - minimum not in (-1, 0):
            continue
        model = task.get('options', {}).get('model', 'aig')
        key = model, task['n'], int(task['hex'], 16), task['k']
        if metric == 'conflicts':
            value = row.get('conflicts')
            if type(value) is not int or value < 0:
                value = None
        else:
            value = wall_seconds(row)
            if value is not None and (not math.isfinite(value) or value <= 0):
                value = None
        sample = (row['run_id'], row['status'], value, minimum)
        measurements = by_label.setdefault(label, {})
        if key in measurements and measurements[key] != sample:
            raise ValueError(f'Multiple measurements for {label} on {key}. Select one campaign.')
        measurements[key] = sample
    return by_label


def pair_samples(x, y, with_budget=False):
    points = {'SAT': [], 'UNSAT': []}
    missing = len(x.keys() ^ y.keys())
    incomplete = 0
    for key in sorted(x.keys() & y.keys()):
        _, x_status, x_value, x_minimum = x[key]
        _, y_status, y_value, y_minimum = y[key]
        if x_status != y_status or x_status not in points or x_value is None or y_value is None:
            incomplete += 1
            continue
        # Older manifests omit the minimum and used SAT/UNSAT at k and k-1.
        implied_minimum = key[-1] + (x_status == 'UNSAT')
        if any(m is not None and m != implied_minimum for m in (x_minimum, y_minimum)):
            incomplete += 1
            continue
        point = (x_value, y_value, key[-1]) if with_budget else (x_value, y_value)
        points[x_status].append(point)
    return points, missing, incomplete


def paired_measurements(rows, x_label, y_label, metric='conflicts', with_budget=False):
    if x_label == y_label:
        raise ValueError('Choose two different configuration labels')
    samples = index_samples(rows, metric, {x_label, y_label})
    for label in (x_label, y_label):
        if label not in samples:
            raise ValueError(f'No benchmark results for label {label!r}. Use the manifest label.')
    return pair_samples(samples[x_label], samples[y_label], with_budget)


def paired_times(rows, x_label, y_label):
    return paired_measurements(rows, x_label, y_label, 'runtime')


def display_label(label):
    for encoding, name in ENCODING_NAMES.items():
        if label in (encoding, f'paper-aig-{encoding}-NARCS:cadical'):
            return name
    return label


def draw_conflicts(fig, points, x_name, y_name, output):
    from matplotlib.colors import BoundaryNorm
    from matplotlib.lines import Line2D
    from matplotlib import colormaps

    ax = fig.add_axes([0.137, 0.128, 0.746, 0.82])
    counts = [v + 1 for group in points.values() for x, y, k in group for v in (x, y)]
    lo = 0.7
    hi = max(2, 1.4 * max(counts))
    ax.set(xscale='log', yscale='log', xlim=(lo, hi), ylim=(lo, hi),
           xlabel=f'{x_name} conflicts + 1', ylabel=f'{y_name} conflicts + 1')
    ax.set_aspect('equal', adjustable='box')
    ax.set_title(f'{y_name} vs. {x_name}', fontsize=18, pad=10)
    ax.spines[['top', 'right']].set_visible(False)
    ax.set_axisbelow(True)
    ax.grid(color='#f0f0f0')
    ax.plot([lo, hi], [lo, hi], '--', color='0.35', linewidth=1.4)
    for x, y, align, name in ((0.035, 0.955, 'left', x_name), (0.965, 0.05, 'right', y_name)):
        ax.text(x, y, f'{name} uses fewer conflicts', ha=align, va='center',
                transform=ax.transAxes, fontsize=11)
    sat, unsat = points['SAT'], points['UNSAT']
    handles = []
    if sat:
        x, y, _ = zip(*sat)
        dots = ax.scatter([v + 1 for v in x], [v + 1 for v in y], s=38,
                          color='tab:blue', alpha=0.7, edgecolors='none',
                          label=rf'SAT ($k=C(f)$), {len(sat)}')
        handles.append(dots)
    if unsat:
        x, y, budgets = zip(*unsat)
        ticks = range(min(budgets), max(budgets) + 1)
        cmap = colormaps['plasma'].resampled(len(ticks))
        norm = BoundaryNorm([k - 0.5 for k in ticks] + [max(budgets) + 0.5], cmap.N)
        triangles = ax.scatter([v + 1 for v in x], [v + 1 for v in y], c=budgets,
                               marker='^', cmap=cmap, norm=norm, s=56, alpha=0.7,
                               edgecolors='none')
        bar = fig.colorbar(triangles, cax=fig.add_axes([0.912, 0.19, 0.032, 0.697]), ticks=ticks)
        bar.set_label(r'UNSAT gate budget $k$')
        handles.append(Line2D([], [], linestyle='', marker='^', color='0.5',
                              label=rf'UNSAT ($k=C(f)-1$), {len(unsat)}'))
    ax.legend(handles=handles, loc='upper left', bbox_to_anchor=(0, -0.095),
              ncol=2, frameon=False, fontsize=10, handletextpad=0.3)
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=300)


def draw_scatter(points, x_label, y_label, output, metric):
    try:
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
    except ImportError as exc:
        raise ImportError("Install plotting support with python -m pip install -e '.[plot]'") from exc

    x_name, y_name = map(display_label, (x_label, y_label))
    if x_name == y_name:
        x_name, y_name = x_label, y_label

    if metric == 'conflicts':
        fig = Figure(figsize=(8.8, 8))
        FigureCanvasAgg(fig)
        draw_conflicts(fig, points, x_name, y_name, output)
        return

    values = [value for group in points.values() for point in group for value in point]
    scale = 'log'
    lo, hi = min(values) / 1.2, max(values) * 1.2
    scale_options = {}
    axis_label = 'Solver wall time (s)'
    title = 'Solver time by configuration and gate budget'
    equality = 'Equal time'
    comparison = 'Above diagonal: x faster   |   Below diagonal: y faster'

    fig = Figure(figsize=(7.4, 7.4), layout='constrained')
    FigureCanvasAgg(fig)
    ax = fig.subplots()
    ax.set_xscale(scale, **scale_options)
    ax.set_yscale(scale, **scale_options)
    ax.set(xlim=(lo, hi), ylim=(lo, hi),
           xlabel=f'{x_name}\n{axis_label}', ylabel=f'{y_name}\n{axis_label}')
    ax.set_aspect('equal', adjustable='box')
    ax.set_axisbelow(True)
    ax.grid(alpha=0.22)
    start = max(0, lo)
    ax.plot([start, hi], [start, hi], color='#555555', linestyle='--', linewidth=1.2, label=equality)
    for status, budget, color, marker in (
        ('SAT', 'k (SAT)', '#1965a7', 'o'),
        ('UNSAT', 'k−1 (UNSAT)', '#c85400', '^'),
    ):
        group = points[status]
        if group:
            x, y = zip(*group)
            ax.scatter(x, y, s=32, color=color, marker=marker, alpha=0.73, edgecolors='none',
                       label=f'{budget} · {len(group)} pairs', zorder=3)

    fig.suptitle(title, fontsize=15, fontweight='semibold')
    ax.set_title(comparison, fontsize=10, pad=10)
    ax.legend(loc='upper left', fontsize=9)
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=160)


def scatter(rows, x_label, y_label, output, metric='conflicts'):
    points, missing, incomplete = paired_measurements(rows, x_label, y_label, metric,
                                                     with_budget=metric == 'conflicts')
    if not any(points.values()):
        raise ValueError(f'No completed pairs with {metric} to plot '
                         f'({missing} unpaired, {incomplete} incomplete or mismatched)')
    output = Path(output)
    if output.suffix.lower() not in ('.png', '.svg', '.pdf'):
        raise ValueError('Plot filename must end in .png, .svg, or .pdf')

    draw_scatter(points, x_label, y_label, output, metric)
    better = 'fewer' if metric == 'conflicts' else 'faster'
    for status, budget in (('SAT', 'k (SAT)'), ('UNSAT', 'k−1 (UNSAT)')):
        group = points[status]
        above = sum(x < y for x, y, *_ in group)
        below = sum(y < x for x, y, *_ in group)
        print(f'{budget}: x {better} {above}, y {better} {below}, tied {len(group) - above - below}')
    print(f'Saved {output} ({missing} unpaired, {incomplete} incomplete or mismatched pairs excluded)')


def scatter_all(rows, output, metric='conflicts'):
    samples = index_samples(rows, metric)
    labels = sorted(samples)
    if len(labels) < 2:
        raise ValueError('Need benchmark results for at least two configurations')
    output = Path(output)
    names = {label: display_label(label) for label in labels}
    distinct_names = set(names.values())
    short_filenames = (metric == 'conflicts' and len(distinct_names) == len(labels)
                       and distinct_names.issubset(ENCODING_NAMES.values()))
    slugs = {label: re.sub(r'[^A-Za-z0-9_-]+', '-', label).strip('-_')[:60] or 'config'
             for label in labels}
    total = math.comb(len(labels), 2)
    print(f'Comparing {len(labels)} configurations across {total:,} pairs using {metric}', flush=True)
    written = 0
    for number, (x_label, y_label) in enumerate(combinations(labels, 2), 1):
        if metric == 'conflicts' and names[y_label] == 'DITT':
            x_label, y_label = y_label, x_label
        points, _, _ = pair_samples(samples[x_label], samples[y_label],
                                    with_budget=metric == 'conflicts')
        if any(points.values()):
            if short_filenames:
                filename = f'{names[y_label]}-vs-{names[x_label]}.png'
            else:
                filename = f'{metric}-{number:05d}-{slugs[x_label]}-vs-{slugs[y_label]}.png'
            draw_scatter(points, x_label, y_label, output / filename, metric)
            written += 1
        if number % 100 == 0 and number < total:
            print(f'Compared {number:,}/{total:,} pairs ({written:,} plots saved)', flush=True)
    if not written:
        raise ValueError(f'No completed pairs with {metric} to plot')
    print(f'Saved {written:,} plots to {output}. '
          f'Skipped {total - written:,} comparisons with no completed pairs for {metric}.')
