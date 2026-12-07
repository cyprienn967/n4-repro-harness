#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"
if ! command -v cadical >/dev/null 2>&1; then
  for dir in "$HOME/.local/share/aig-exact/cadical/build" "$PWD/third_party/cadical/build" "$PWD/cadical/build"; do
    if [[ -x "$dir/cadical" ]]; then
      export PATH="$dir:$PATH"
      break
    fi
  done
fi
if [[ -z "${PYTHON:-}" && -z "${VIRTUAL_ENV:-}" && -x "$PWD/.venv/bin/python" ]]; then
  PYTHON="$PWD/.venv/bin/python"
fi
exec "${PYTHON:-python3}" scripts/compare_output_directed.py "$@"
