"""Deterministic per-task artifacts; no shared append-only writes between workers."""
import hashlib
import json
import math
import platform
import re
import subprocess
import sys
import time
from dataclasses import asdict
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from . import __version__
from .boolean import hex_tt
from .encode import Instance, Options
from . import circuit, solver


EMPTY_FILE_SHA256 = hashlib.sha256(b'').hexdigest()


def dump(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')
    temporary.replace(path)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@lru_cache(maxsize=1)
def provenance():
    root = Path(__file__).resolve().parent
    source_hash = hashlib.sha256()
    for path in sorted(root.glob('*.py')):
        source_hash.update(path.name.encode())
        source_hash.update(path.read_bytes())
    try:
        commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, stderr=subprocess.DEVNULL).decode().strip()
    except (OSError, subprocess.CalledProcessError):
        commit = None
    return dict(version=__version__, source_sha256=source_hash.hexdigest(), git_commit=commit,
                python=sys.version, platform=platform.platform())


def run_task(task, root, resume=False, *, progress=False):
    allowed = {'n', 'hex', 'k', 'options', 'backend', 'solver_argv', 'timeout', 'label', 'minimum'}
    if task.get('backend') == 'pysat':
        raise ValueError('PySAT manifests must be regenerated with the CaDiCaL configs')
    if set(task) - allowed:
        raise ValueError(f'Unknown task fields: {set(task) - allowed}')
    task = dict(task)
    timeout = task.get('timeout')
    if timeout is not None and (not math.isfinite(timeout) or timeout <= 0):
        raise ValueError('timeout must be a positive, finite number of seconds')
    n, f, k = task['n'], int(task['hex'], 16), task['k']
    options = Options(**task.get('options', {}))
    minimum = task.get('minimum')
    if minimum is not None and (type(minimum) is not int or minimum < 0):
        raise ValueError('Task minimum must be a nonnegative integer')
    expected_status = None
    if minimum is not None and k <= minimum:
        expected_status = 'SAT' if k == minimum else 'UNSAT'
    # Include binary bytes in cache identity, so a changed external executable
    # cannot accidentally reuse an earlier result.
    backend = task.setdefault('backend', 'cadical')
    command, binary = solver.prepare(backend, task.get('solver_argv'))
    prov = dict(provenance(), **binary)
    # A definitive answer can be reused when only the time limit changes.
    identity = dict(task={key: value for key, value in task.items() if key != 'timeout'},
                    source=prov['source_sha256'],
                    solver_binary=prov['solver_binary_sha256'])
    run_id = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:24]


    # Create a readable name for the experiment
    label = task.get('label') or f'{options.encoding}-{backend}'

    safe_label = re.sub(
        r"[^A-Za-z0-9_-]+", "-", label
    ).strip("-")

    directory_name = (
        f"n{n}_"
        f"f{task['hex']}_"
        f"k{k}_"
        f"{options.model}_"
        f"{safe_label}__"
        f"{run_id}"
    )

    directory = Path(root) / directory_name


    directory.mkdir(parents=True, exist_ok=True)
    # Exclusive ownership prevents two workers corrupting one task directory.
    lock = directory / '.lock'
    try:
        descriptor = lock.open('x')
    except FileExistsError:
        raise RuntimeError(f'Task already running or stale lock: {lock}') from None
    proof = directory / 'proof.drat'
    try:
        descriptor.close()
        result_path = directory / 'result.json'
        if resume and result_path.exists():
            previous = json.loads(result_path.read_text())
            hashes = previous.get('artifact_sha256', {})
            # Skip redundant legacy exports and empty diagnostics.
            optional = {'model.json', 'solver.stdout'}
            if 'witness.json' in hashes:
                optional.add('witness.aag')
            if hashes.get('solver.stderr') == EMPTY_FILE_SHA256:
                optional.add('solver.stderr')
            if previous['status'] in ('SAT', 'UNSAT') and all(
                (directory / name).exists() and digest(directory / name) == sha
                for name, sha in hashes.items()
                if name not in optional
            ):
                return previous
        elif result_path.exists():
            raise FileExistsError(f'{result_path} exists; use --resume or a new output directory')
        if progress:
            print(f'{task["hex"]}: starting k={k}', flush=True)
        # Erase only stale outputs owned by this task before a retry.
        for name in ('result.json', 'witness.json', 'witness.aag', 'proof.drat', 'proof.lrat', 'proof-check.json', 'proof-check.log', 'model.json', 'solver.stdout', 'solver.stderr'):
            (directory / name).unlink(missing_ok=True)
        started = time.perf_counter()
        instance = Instance(n, f, k, options)
        encode_seconds = time.perf_counter() - started
        dimacs = instance.cnf.dimacs().encode()
        cnf_sha256 = hashlib.sha256(dimacs).hexdigest()
        variables = directory / 'variables.json'
        dump(variables, instance.cnf.names)
        result = dict(run_id=run_id, task=task, provenance=prov, directory=str(directory.resolve()),
                      encode_wall_seconds=encode_seconds, instance=instance.metadata(), cnf_sha256=cnf_sha256,
                      timestamp_utc=__import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat())
        if expected_status is not None:
            result['expected_status'] = expected_status
        custom_solver = backend == 'external' or task.get('solver_argv') is not None
        try:
            with TemporaryDirectory(prefix='aig-exact-') as temporary:
                working = Path(temporary)
                cnf = working / 'instance.cnf'
                cnf.write_bytes(dimacs)
                del dimacs
                # Custom solvers can read metadata beside the CNF during execution.
                if custom_solver:
                    dump(working / 'task.json', task)
                    dump(working / 'instance.json', result['instance'])
                    (working / variables.name).symlink_to(variables.resolve())
                solved = solver.external(command, directory, timeout, cnf_path=cnf)
            result.update(solved)
            result['solver_status'] = solved['status']
            if result['status'] == 'SAT':
                witness = instance.decode(result['model'])
                if circuit.simulate(witness) != f:
                    raise ValueError('Independent simulation rejected SAT witness')
                witness = circuit.compact(witness)
                dump(directory / 'witness.json', witness)
                result['witness_verified'] = True
                result['circuit'] = circuit.analyze(witness)
            status = result['status']
            if expected_status and status in ('SAT', 'UNSAT') and status != expected_status:
                raise ValueError(f'Expected {expected_status} at k={k} from minimum {minimum}, got {status}')
        except Exception as exc:
            result.update(status='ERROR', error=f'{type(exc).__name__}: {exc}')
        result['proof_available'] = proof.exists()
        result['proof_bytes'] = proof.stat().st_size if result['proof_available'] else None
        result['proof_verified'] = False
        files = ['variables.json', 'solver.stderr', 'witness.json', 'proof.drat']
        result['artifact_sha256'] = {name: digest(directory / name) for name in files if (directory / name).exists()}
        result['task_wall_seconds'] = time.perf_counter() - started
        dump(result_path, result)
        return result
    finally:
        lock.unlink(missing_ok=True)


def minimum_step(n, f, k, root, options, backend='cadical',
                 solver_argv=None, timeout=None, resume=False, *, progress=False, include_conflicts=False):
    """Solve one gate count and return a minimum-search step."""
    task = dict(n=n, hex=hex_tt(n, f), k=k, options=asdict(options), backend=backend)
    if solver_argv is not None:
        task['solver_argv'] = solver_argv
    if timeout is not None:
        task['timeout'] = timeout
    try:
        record = run_task(task, root, resume, progress=progress)
    except (ValueError, OSError, RuntimeError, ImportError) as exc:
        return dict(n=n, model=options.model, hex=hex_tt(n, f), status='INCOMPLETE', minimum=None,
                    runs=[dict(k=k, status='ERROR', run_id=None)],
                    error=f'{type(exc).__name__}: {exc}')
    status = {'SAT': 'EXACT', 'UNSAT': 'CONTINUE'}.get(record['status'], 'INCOMPLETE')
    if record['status'] == 'SAT' and record['circuit']['reachable_gates'] != k:
        raise ValueError('Smaller witness contradicts previous UNSAT sizes')
    row = dict(n=n, model=options.model, hex=hex_tt(n, f), status=status,
               minimum=k if status == 'EXACT' else None,
               runs=[dict(k=k, status=record['status'], run_id=record['run_id'])])
    if include_conflicts and status == 'EXACT':
        row['conflicts'] = record.get('conflicts')
    return row


def minimum(n, f, max_k, root, options, backend='cadical',
            solver_argv=None, timeout=None, resume=False, *, progress=False):
    """Try ALL lower sizes. An unknown/error interrupts exactness; never skipped."""
    runs = []
    for k in range(max_k + 1):
        row = minimum_step(n, f, k, root, options, backend, solver_argv,
                           timeout, resume, progress=progress)
        runs.extend(row['runs'])
        if row['status'] != 'CONTINUE':
            return dict(row, runs=runs)
    return dict(n=n, model=options.model, hex=hex_tt(n, f), status='ABOVE_LIMIT', minimum=None, runs=runs)
