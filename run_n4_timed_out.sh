#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

source .venv/bin/activate
export PATH="$PWD/cadical/build:$PWD/third_party/cadical/build:$PATH"
export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"

workers="${N4_WORKERS:-${SLURM_CPUS_PER_TASK:-4}}"
timeout="${N4_TIMEOUT:-7200}"

python - "$workers" "$timeout" <<'PY'
import fcntl
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

source = Path('results/n4-and-or')
output = Path('results/n4-and-or-retry')
# These four functions timed out at k=9 in the n=4 AND/OR campaign.
by_half = {
    'half-1': ('1669', '166b', '1683'),
    'half-2': ('1681',),
}
functions = [{'hex': function, 'k': 9} for group in by_half.values() for function in group]

runs = output / 'runs'
runs.mkdir(parents=True, exist_ok=True)
with (output / '.retry.lock').open('a') as lock:
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit(f'A retry is already using {output}') from None

    # Seed the retry with completed checks. The normal resume logic verifies
    # their artifacts and reuses them when the source and solver fingerprints match.
    for half, group in by_half.items():
        for function in group:
            for previous in (source / half / 'runs').glob(f'n4_f{function}_k*'):
                result = previous / 'result.json'
                target = runs / previous.name
                if target.exists() or not result.is_file():
                    continue
                if json.loads(result.read_text())['status'] in ('SAT', 'UNSAT'):
                    # Publish the cached directory only after all artifacts have been copied.
                    with TemporaryDirectory(dir=runs, prefix='.seed-') as temporary:
                        staged = Path(temporary) / 'check'
                        shutil.copytree(previous, staged, ignore=shutil.ignore_patterns('.lock'))
                        staged.rename(target)

    inputs = output / 'functions.json'
    inputs.write_text(json.dumps({'n': 4, 'functions': functions}, indent=2) + '\n')
    targets = ', '.join(row['hex'] for row in functions)
    print(f'Retrying {len(functions)} n=4 functions that timed out at k=9: {targets}', flush=True)
    result = subprocess.run([
        'aig-exact', 'reproduce', '-n', '4', '--functions', str(inputs), '--allow-subset',
        '--model', 'paper-aig', '--encoding', 'ssv', '--max-gates', '10',
        '--workers', sys.argv[1], '--timeout', sys.argv[2], '--out', str(output), '--resume',
    ])
    raise SystemExit(result.returncode)
PY
