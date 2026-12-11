#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

source .venv/bin/activate
export PATH="$PWD/cadical/build:$PWD/third_party/cadical/build:$PATH"
export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"

workers="${N4_WORKERS:-${SLURM_CPUS_PER_TASK:-4}}"
timeout="${N4_TIMEOUT:-43200}"

python - "$1" "$2" "$workers" "$timeout" <<'PY'
import fcntl
import json
from pathlib import Path
import subprocess
import sys

encoding, flags, workers, timeout = sys.argv[1:]
functions = ('1669', '166b', '1683', '1681')
output = Path('results') / f'n4-and-or-retry-{encoding}-{flags.lower() or "none"}'
configuration = f'{encoding} + {flags}' if flags else f'{encoding} (no symmetry flags)'
output.mkdir(parents=True, exist_ok=True)

with (output / '.retry.lock').open('a') as lock:
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit(f'A retry is already using {output}') from None

    inputs = output / 'functions.json'
    inputs.write_text(json.dumps({
        'n': 4,
        'functions': [{'hex': function} for function in functions],
    }, indent=2) + '\n')

    print(f'Retrying {", ".join(functions)} with {configuration} '
          f'({timeout} seconds per check)', flush=True)
    result = subprocess.run([
        'aig-exact', 'reproduce', '-n', '4', '--functions', str(inputs),
        '--allow-subset', '--model', 'paper-aig',
        '--encoding', encoding, '--symmetries', flags, '--max-gates', '10',
        '--workers', workers, '--timeout', timeout, '--out', str(output), '--resume',
    ])
    raise SystemExit(result.returncode)
PY
