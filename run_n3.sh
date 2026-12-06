#!/usr/bin/env bash
set -euo pipefail

encoding="${1:-msv}"
case "$encoding" in
  msv) name=n3-msv-narcs; symmetries=NARCS ;;
  ssv) name=n3-ssv; symmetries='' ;;
  *) printf '%s\n' 'Choose msv or ssv as the encoding.' >&2; exit 2 ;;
esac

if [[ -z ${SLURM_JOB_ID:-} ]]; then
  cd "$(dirname "${BASH_SOURCE[0]}")"

  for cpus in 4 8; do
    sbatch -A cis230106 -p shared --nodes=1 --ntasks=1 \
      --cpus-per-task="$cpus" --time=12:00:00 --chdir="$PWD" \
      --job-name="$name-$cpus" ./run_n3.sh "$encoding"
  done
  exit 0
fi

# Slurm starts the job in the repository via --chdir.
workers="${SLURM_CPUS_PER_TASK:?Set --cpus-per-task when submitting the job}"
source .venv/bin/activate
export PATH="$PWD/cadical/build:$PWD/third_party/cadical/build:$PATH"

input_dir=$(mktemp -d)
trap 'rm -rf -- "$input_dir"' EXIT
aig-exact npn -n 3 --out "$input_dir/npn3.txt"
aig-exact reproduce -n 3 --functions "$input_dir/npn3.txt" \
  --model paper-aig --encoding "$encoding" --symmetries "$symmetries" \
  --max-gates 6 --workers "$workers" --timeout 1800 \
  --out "results/$name-$workers.csv" --minima-only --resume
