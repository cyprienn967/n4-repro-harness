#!/usr/bin/env bash
set -euo pipefail

encoding="${1:-msv}"
case "$encoding" in
  msv) name=n5-msv-narcs; symmetries=NARCS ;;
  ssv) name=n5-ssv; symmetries='' ;;
  *) printf '%s\n' 'Choose msv or ssv as the encoding.' >&2; exit 2 ;;
esac

if [[ -z ${SLURM_JOB_ID:-} ]]; then
  cd "$(dirname "${BASH_SOURCE[0]}")"

  for cpus in 16 32; do
    sbatch -A cis230106 -p shared --nodes=1 --ntasks=1 \
      --cpus-per-task="$cpus" --time=12:00:00 --chdir="$PWD" \
      --job-name="$name-$cpus" ./run_n5.sh "$encoding"
  done
  exit 0
fi

# Slurm starts the job in the repository via --chdir.
workers="${SLURM_CPUS_PER_TASK:?Set --cpus-per-task when submitting the job}"
source .venv/bin/activate
export PATH="$PWD/cadical/build:$PWD/third_party/cadical/build:$PATH"

exec aig-exact reproduce -n 5 --functions data/n5.txt --allow-subset \
  --model paper-aig --encoding "$encoding" --symmetries "$symmetries" \
  --max-gates 24 --workers "$workers" --timeout 1800 \
  --out "results/$name-$workers.csv" --minima-only --resume
