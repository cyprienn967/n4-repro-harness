#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

source .venv/bin/activate
export PATH="$PWD/cadical/build:$PWD/third_party/cadical/build:$PATH"

exec aig-exact reproduce -n 5 --functions data/n5.txt --allow-subset \
  --model paper-aig --encoding msv --symmetries NARCS --max-gates 24 \
  --workers "${SLURM_CPUS_PER_TASK:-4}" --timeout 1800 \
  --out "${1:-results/n5-msv-narcs.csv}" --minima-only --resume "${@:2}"
