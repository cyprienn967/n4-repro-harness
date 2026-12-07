#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"
if ! command -v cadical >/dev/null 2>&1 && [[ -x "$HOME/.local/share/aig-exact/cadical/build/cadical" ]]; then
  export PATH="$HOME/.local/share/aig-exact/cadical/build:$PATH"
fi
exec "${PYTHON:-python3}" scripts/compare_hybrid_unsat.py "$@"
