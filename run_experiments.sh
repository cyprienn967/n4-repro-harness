#!/usr/bin/env bash
set -euo pipefail

# Automatically run from the repository root
cd "$(dirname "${BASH_SOURCE[0]}")"

# Use local CaDiCaL
export PATH="$PWD/cadical/build:$PATH"
cadical --version

# Create and activate virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install dependencies
python -m pip install --upgrade pip
python -m pip install -e '.[analysis]'


# Create directories
mkdir -p data results

# Generate NPN representatives
aig-exact npn -n 3 --out data/npn3.txt
cat data/npn3.txt

# Reproduce minimum gate counts using paper-aig SSV.
# Find C(f) for each of the 14 NPN classes.
# Search k = 0, 1, ..., 10 (inclusive).
aig-exact reproduce -n 3 \
  --functions data/npn3.txt \
  --model paper-aig \
  --encoding ssv \
  --max-gates 10 \
  --workers 4 \
  --timeout 300 \
  --out results/reproduction3_paper_aig \
  --resume

# Generate experiment manifest.
# Compare paper-aig SSV, MSV, DITT and all NARCOS
# symmetry-breaking combinations.
# Use k = C(f)-1 (UNSAT) and k = C(f) (SAT).
aig-exact manifest \
  --minima results/reproduction3_paper_aig/minima.json \
  --config configs/paper-encodings.json \
  --out data/benchmark_manifest_n3_paper_aig.jsonl

# Run SAT experiments from the manifest.
aig-exact run \
  --manifest data/benchmark_manifest_n3_paper_aig.jsonl \
  --workers 4 \
  --timeout 300 \
  --out results/benchmark_out_n3_paper_aig \
  --resume

# Aggregate results and compute summary statistics.
aig-exact aggregate \
  --runs results/benchmark_out_n3_paper_aig \
  --out results/tables3_paper_aig

# Extract mathematical features of each Boolean function.
aig-exact features -n 3 \
  --functions data/npn3.txt \
  --stabilizer-elements \
  --out data/features3.jsonl

echo "All paper-aig n=3 experiments completed successfully!"
