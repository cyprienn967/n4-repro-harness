# aig-exact

Exact synthesis of small single-output Boolean circuits, plus an experiment
harness for comparing encodings, symmetry breaking, and function structure.

Both encoder families count two-input AND and OR gates with free NOT and
unlimited fanout. XOR costs three gates. The n=4 campaign uses `--model paper-aig`
for the paper's SSV/MSV/DITT wiring and symmetry options.
See [the encoding notes](docs/paper-encodings.md).

No complete four-input campaign or proof-certified maximum is bundled.

## Quick commands

Run these from the repo root after [installing the package and solver](#1-install-locally).
The corrected campaign writes to `results/n4-and-or/`.

```bash
# Find n=4 minima with one configuration (MSV + all six symmetry breakers).
aig-exact npn -n 4 --out data/npn4.txt
aig-exact reproduce -n 4 --functions data/npn4.txt --model paper-aig \
  --encoding msv --symmetries NARCOS --max-gates 10 --workers 4 \
  --out results/n4-and-or-msv-narcos --resume

# Benchmark all 192 configurations. Each person runs their own half.
bash run_experiments_n4.sh --half 1
bash run_experiments_n4.sh --half 2

# After collecting both halves on one machine, plot one pair or all pairs.
aig-exact plot --runs results/n4-and-or/half-{1,2}/benchmarks \
  --x paper-aig-ssv-NARCOS:cadical --y paper-aig-msv-NARCOS:cadical \
  --out results/n4-and-or/ssv-vs-msv-conflicts.png
aig-exact plot --runs results/n4-and-or/half-{1,2}/benchmarks --all --out results/n4-and-or/plots

# Calculate Boolean and group-theoretic features and analyze the saved results.
python scripts/analyze_n4.py
python scripts/plot_n4_features.py
```

Plots use conflicts by default. Add `--metric runtime` for wall time. The
analysis script writes `results/n4-and-or/feature-analysis/` with full features plus
exact minima (`features.jsonl`), benchmark rows joined to scalar features
(`benchmarks-with-features.csv`), and Pearson and Spearman correlations
(`correlations.csv`). Circuit size is analyzed once per function. Conflict
counts are analyzed per configuration and separately at the minimum `k`
and one gate below it. The CSV reports eligible, recorded and analyzed (`n`)
sample counts plus timeouts. Correlations are blank for constant or insufficient
data. These are descriptive associations across the sampled functions.

The plotting script reads those files and writes to
`results/n4-and-or/feature-analysis/plots/`. It plots sensitivity, algebraic degree,
essential variables, stabilizer sizes, NPN orbit size, and the number of signed
restriction orbits against minimum circuit size. It also makes two heatmaps of
Spearman correlations with conflicts, one at `k` and one at `k-1`. For plots of
individual conflict counts, add `--configuration paper-aig-msv-NARCOS:cadical`
(repeat for more labels). Zero-conflict solves are visible on the plots.

The proof that all six symmetry breakers preserve a common optimum is in
[Six symmetry breakers](docs/paper-encodings.md#six-symmetry-breakers).

## What is being counted in the default AIG model?

- Two-input AND: one gate.
- NOT/complemented wires: free.
- Fanout: unrestricted and free.
- One output; constants 0 and 1 are allowed for free.
- OR is represented by De Morgan; XOR is not a primitive.
- These are circuits (DAGs), not formulas/trees.

`F(f,k)` normally means **a circuit with at most k paid gates**. The encoder
allocates k gate slots, permits unused slots and duplicate/identity gates, and
selects the output from any signed signal. Thus a smaller circuit can always be
padded. Three optional pruning flags change this contract to a search preserving
minimum circuits; see the toggle table. The minimum-search command always tries
0,1,... in order and stops on the first unresolved result.

NPN equivalence preserves this cost because input permutations, input negation,
and output negation cost nothing. Four inputs have **222 NPN classes**; **768**
is the size of the transformation group, not the number of classes.

## 1. Install locally

Requires Python 3.11 or newer. Linux and macOS are the intended platforms;
external solver timeouts use POSIX process groups. On Windows, use WSL.

```bash
cd n4-repro-harness
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[plot]'

# Build the same CaDiCaL release on both machines.
git clone --depth 1 --branch rel-3.0.1 https://github.com/arminbiere/cadical.git third_party/cadical
(cd third_party/cadical && ./configure && make -j4)
export PATH="$PWD/third_party/cadical/build:$PATH"
cadical --version
```

Solver commands require **CaDiCaL 3 or newer** on PATH. Each call sends the
written DIMACS file to the CaDiCaL executable, parses stdout, saves nonempty
`solver.stderr`, and records the version, arguments and binary hash. The
`plot` extra installs Matplotlib. Add `analysis` for Parquet and NetworkX
support (`python -m pip install -e '.[plot,analysis]'`). Regenerate old PySAT
manifests using the updated config files.

To capture your actual resolved versions:

```bash
python -m pip freeze > local-environment.txt
```

There is intentionally no dependency lockfile claiming versions tested here.
The Python package itself needs no dependencies to generate CNF or features.

## 2. Run small correctness checks first

Run the correctness checks locally before a campaign. The paper-specific tests
include independent enumeration and all 64 symmetry combinations.

```bash
python -m unittest discover -s tests -v
AIG_EXACT_FULL_TESTS=1 python -m unittest discover -s tests -v
```

The first command checks truth-table conventions, cofactor math, the scalar
circuit interpreter, and solver-output parsing. With CaDiCaL 3+ on PATH it also
compares all three encodings against an independent tiny chain enumerator and
checks exact costs of all 16 two-input functions, including optional pruning.
The second also checks that the 222 four-input orbits partition all 65,536 truth
tables. Neither command runs a complete four-input synthesis campaign.

A useful first synthesis smoke test is XOR of two variables:

```bash
aig-exact minimum -n 2 --hex 6 --max-gates 3 --out results/xor
```

Expected minimum: 3 AND nodes. A constant or literal has minimum 0:

```bash
aig-exact minimum -n 2 --hex a --max-gates 0 --out results/literal
```

## 3. Reproduce L(4) = 10

Generate a complete representative set locally; no data download is required:

```bash
aig-exact npn -n 4 --out data/npn4.txt
```

This explicitly enumerates NPN orbits, takes the smallest integer truth table
in each orbit, checks the expected class count, and writes a checksum/convention
sidecar. Representatives use our canonical convention; another database can
use different hex representatives of the same classes.

Then find every exact minimum:

```bash
aig-exact reproduce -n 4 --functions data/npn4.txt \
  --max-gates 10 --expect-max 10 --encoding ssv \
  --workers 8 --timeout 300 --out results/reproduction --resume
```

This validates that your input contains one representative of every NPN class,
tries budgets from 0 upward for each representative, verifies each SAT witness,
and writes `results/reproduction/minima.json` after each function. At completion
it checks full coverage and that the largest exact minimum is 10. A timeout,
error or unknown prevents that function from being declared exact. The command
returns a nonzero exit code for an incomplete campaign or a failed expected
maximum. `--allow-subset` permits pilot runs, but cannot establish the universal
L(4) claim.

`--workers` defaults to 1. Workers take individual gate-count checks from a
shared queue. After an UNSAT result, that function's next check joins the
back of the queue. Each function's gate counts are still tried in order.
Finished functions are saved immediately, and the report keeps the input order.
The terminal logs each new SAT instance as it starts, including the function
and gate count. Every 30 seconds without a completion, it lists active checks
and the number waiting.

Use `--minima-only` to save a CSV with `hex,k,conflicts` rows in completion order
and no header. Pass the CSV filename to `--out`. The conflict count comes from
the SAT check at the minimum gate count. The field is empty if the solver
does not report conflicts. Each gate check uses temporary files. An incomplete function
has no row in the CSV, and the command still exits with a nonzero status if
any function remains incomplete.

```bash
aig-exact reproduce -n 5 --functions data/n5.txt --allow-subset \
  --model paper-aig --encoding ssv --workers 16 \
  --minima-only --out results/n5-ssv.csv --resume
```

In this mode, `--resume` skips functions already in the CSV, including older
two-column rows, and starts unfinished functions at zero gates. Use the same
model and encoding settings when resuming. Omit
`--minima-only` and pass a directory to `--out` to generate detailed results.

`reproduce` defaults to `--timeout 300`, giving each SAT instance five minutes for the
solver process, after CNF generation. If an instance times out, the worker
moves on to another function. The timed-out truth tables and gate counts
from the current run are saved to `results/reproduction/timed-out.json`.
These functions remain incomplete and can be retried after the campaign.
To retry only the saved functions with a longer limit, use a separate report
directory so the full campaign report is preserved.

```bash
aig-exact reproduce -n 4 \
  --functions results/reproduction/timed-out.json --allow-subset \
  --max-gates 10 --encoding ssv --workers 8 --timeout 1800 \
  --out results/retry --resume
```

To retry and keep one full report while reusing completed gate checks, rerun
the original command with its original function list and output directory,
`--resume`, and a larger timeout.
Completed SAT and UNSAT results are reused when only the time limit changes.

`claim_verified` in this report means the solver-based reproduction completed
with validated witnesses and full coverage. It does **not** mean the UNSAT
certificates have been checked. Proof checks are separate, explicit artifacts.
Do not report a proof-certified result until those are checked too.

Restart the identical command with `--resume` after interruption. Completed
SAT/UNSAT runs are reused only when source/solver fingerprints and saved
artifact hashes match. TIMEOUT/UNKNOWN/ERROR runs are retried. The campaign
reconstructs its minima report from these runs rather than trusting a partial
report. A changed configuration creates different run directories.

## 4. Solve one instance or emit CNF only

```bash
# Find one circuit or prove this budget impossible.
aig-exact solve -n 4 --hex 1669 -k 9 --encoding ssv \
  --out results/single

# Emit DIMACS, variable names and metadata; launches no solver.
aig-exact emit -n 4 --hex 1669 -k 9 --encoding ditt \
  --out artifacts/1669-ditt-k9
```

`1669` is just a convenient named instance here; the full reproduction does not
hard-code which classes must be hardest. Solving at a single budget does not
by itself determine an exact minimum unless an upper/lower argument supplies
the other side.

### Legacy AIG encodings (`--model aig`)

These are original **AIG-specialized adaptations** of the selection ideas in
the exact-synthesis literature. They are not Percy's source code and do not
claim to reproduce the paper's general-gate encodings clause for clause.

| Flag | Meaning |
| --- | --- |
| `--encoding ssv` | One-hot selection over pairs of signed fanins. Each selected pair directly guards AND semantics. |
| `--encoding msv` | Separate one-hot selection for each fanin. A pair of selected ports jointly guards AND semantics. |
| `--encoding ditt` | Separate one-hot selection for each fanin plus selected-input truth-table variables. Wiring propagates into these variables; AND semantics use them directly. |
| `--cardinality sequential` | Sinz-style ladder at-most-one plus an at-least-one clause; default. |
| `--cardinality pairwise` | Pairwise at-most-one clauses plus an at-least-one clause. |

All encodings include all truth-table rows, free signed edges and explicit
output selection. No CEGAR or arbitrary two-input operators are mixed into the
comparison. No binary-index encoding is implemented.

### Legacy AIG symmetry/pruning toggles

| Flag | Default | Effect and scope |
| --- | --- | --- |
| `--fanin-order` / `--no-fanin-order` | On | Canonical order of signed fanins, exploiting commutativity. Preserves at-most-k semantics. |
| `--no-trivial` | Off | Forbids constant fanins and two fanins from the same unsigned source, removing constant/identity gates. Preserves all size-minimum circuits; changes the padded query. |
| `--no-duplicates` | Off | Forbids repeated unordered pairs of the same signed fanins. Minimum circuits never need these with free fanout. Changes the padded query. |
| `--all-used` | Off | Every gate must feed a later gate or the output, which implies output reachability in a DAG. Preserves minima; changes the padded query. |
| `--target-symmetry` | Off | Computes the exact NPN stabilizer of f, then retains only the smallest signed first-gate pair in each stabilizer orbit. Requires fanin ordering. Preserves the baseline query and minimum-search variants. |

Example:

```bash
aig-exact minimum -n 4 --hex 1669 --max-gates 10 \
  --encoding msv --cardinality sequential \
  --no-trivial --no-duplicates --all-used --target-symmetry \
  --out results/pruned --resume
```

`--no-trivial` is an enable flag, not the negation of a `--trivial` option.
With any minimum-only pruning enabled, an UNSAT answer at a large budget does
not rule out all smaller circuits on its own. The increasing-budget search is
the safe route. For uncomplicated fixed-budget lower-bound certificates, use
the default at-most formulation.

The target breaker is deliberately modest and transparent: it does not enforce
lexicographic canonicality of the entire circuit, assume that an optimal circuit
is symmetric, or claim complete symmetry elimination. The AIG model has no gate-order/colex breaker. Paper mode implements C and O;
canonical augmentation, topology enumeration and double-coset methods remain
unimplemented. These need separate soundness arguments before combining them
with the existing constraints.

## 5. External solvers, timeouts and proof certificates

CaDiCaL reports decisions, conflicts, propagations and restarts with `-v`.
Pass a proof path to CaDiCaL to generate a proof certificate.

Build/install the upstream tools locally:

- [CaDiCaL](https://github.com/arminbiere/cadical)
- [Kissat](https://github.com/arminbiere/kissat)
- [DRAT-trim](https://github.com/marijnheule/drat-trim)

For example, from the project root:

```bash
mkdir -p third_party
git clone https://github.com/marijnheule/drat-trim third_party/drat-trim
make -C third_party/drat-trim
export PATH="$PWD/third_party/drat-trim:$PATH"
```

Record upstream commit IDs alongside your experiment notes. The harness hashes
the external executable bytes for result identity. Its saved argv records the
flags, including seeds. Check your installed solver's help if flags differ.

```bash
aig-exact solve -n 4 --hex 1669 -k 9 \
  --solver-argv '["cadical", "-v", "--seed=0", "{cnf}", "{proof}"]' \
  --timeout 3600 --out results/certificates
```

The runner replaces `{cnf}` and `{proof}` with absolute artifact paths in each
argument and invokes the executable directly, never through a shell. A timeout
kills the process group and records TIMEOUT. Status/exit-code disagreements
are errors. SAT requires a decodable full selection model and independent
witness simulation; missing/invalid witnesses become ERROR.

The command prints the exact run directory. Use it for checking:

```bash
# Replace RUN_ID with the directory printed by solve.
aig-exact check-proof results/certificates/RUN_ID --checker drat-trim

# Also ask DRAT-trim to write LRAT:
aig-exact check-proof results/certificates/RUN_ID --checker drat-trim --lrat
```

A successful check requires an UNSAT result, a zero checker exit code, and its
explicit `s VERIFIED` verdict. For runs with a saved CNF hash, the harness can
recreate the CNF from the saved task, verify its hash, and remove the temporary
copy after checking. `proof-check.json` binds the verdict to the CNF
and proof hashes. LRAT export alone is not a formally verified proof check;
this repository does not integrate cake_lpr.

For a complete proof-producing reproduction, replace the solver options in
section 3 with the external options above. It will save proofs for all UNSAT
budgets. Check the desired run directories separately. A clean certificate of
L(4)=10 needs 10-or-fewer-gate witnesses for every class and a verified
9-gate UNSAT instance for at least one class, provided that query is at-most-9.
Proving every individual exact minimum additionally requires the corresponding
lower-bound certificates. With minimum-only pruning, all lower budgets must be
accounted for rather than inferring monotonicity of the padded query.

A certificate proves the emitted CNF is UNSAT; the encoding's completeness and
the pruning lemmas remain part of the trusted reduction. Use the differential
checks and independent cross-checks before treating a campaign as research evidence.

## 6. Benchmark near-optimal SAT and UNSAT instances

After producing exact minima:

```bash
aig-exact manifest --minima results/reproduction/minima.json \
  --config configs/encodings.json --out data/encoding-matrix.jsonl

aig-exact run --manifest data/encoding-matrix.jsonl \
  --out results/encoding-matrix --resume

aig-exact aggregate --runs results/encoding-matrix --out results/tables
```

`manifest` only creates jobs. `run` executes them. The supplied matrix uses
budgets C(f)-1 and C(f), skips negative budgets for zero-cost functions, and
compares baseline encodings and individual/combined pruning options with a
fixed solver. Exact minima are required; unresolved functions are not silently
excluded. Edit the JSON to add the same toggle combinations to MSV/DITT or
compare additional solvers. An external proof/seed example is provided as
`configs/external-proof.json`:

```bash
aig-exact manifest --minima results/reproduction/minima.json \
  --config configs/external-proof.json --out data/proof-matrix.jsonl
```

Each variant has a name and an `options` object using Python-style keys:
`encoding`, `cardinality`, `fanin_order`, `no_trivial`, `no_duplicates`,
`all_used`, `target_symmetry`. Paper variants instead set `model: "paper-aig"`
and `symmetries: "NARCOS"` (or a subset). `configs/paper-encodings.json` contains
all 192 encoding/symmetry combinations and requires paper-model minima. Solver
rows use `backend: "cadical"` with optional `solver_argv` and `timeout`. Use
`backend: "external"` and an explicit argv to select a different executable.
The job label is `variant:solver-label`. Seed changes belong in solver argv.
A definitive answer that contradicts the recorded minimum is reported as ERROR.
There is no hidden random seed in NPN enumeration or CNF construction.

### Split the four-input paper campaign between two people

After installing the package and CaDiCaL on each machine, run one command each:

```bash
# Person 1
bash run_experiments_n4.sh --half 1

# Person 2
bash run_experiments_n4.sh --half 2
```

Each machine takes 111 of the 222 representatives, alternating in sorted
truth-table order. It computes unpruned SSV minima in the AND/OR basis with free NOT, then runs all 192 configurations at `k` and `k-1` for
those same functions. Zero-step functions have only the `k` job. Outputs
go to `results/n4-and-or/half-1` or `results/n4-and-or/half-2`. Each person can complete
their half independently. `N4_WORKERS` defaults to 4 and `N4_TIMEOUT` defaults
to 300 seconds per solver call. Repeat the command with a larger `N4_TIMEOUT`
to retry incomplete cases and reuse definitive results.

Minima timeouts are listed in the half's `timed-out.json`. Benchmarks start
after the half has exact minima. Benchmark timeouts go to
`benchmarks/timed-out.jsonl`. To retry only timed-out benchmark jobs:

```bash
aig-exact run --manifest results/n4-and-or/half-1/benchmarks/timed-out.jsonl \
  --out results/n4-and-or/half-1/benchmarks --resume --workers 4 --timeout 1800
```

If you already share a full manifest, run it with `aig-exact run --half 1`
on one machine and `--half 2` on the other. Each function's budgets and
configurations stay together. The script already partitions at the minima
stage, so its per-half manifests can be run directly.

### Plot benchmark comparisons

After copying both half directories onto one machine:

```bash
aig-exact plot --runs results/n4-and-or/half-{1,2}/benchmarks \
  --x paper-aig-ssv-NARCS:cadical --y paper-aig-msv-NARCS:cadical \
  --out results/n4-and-or/ssv-vs-msv-conflicts.png

aig-exact plot --runs results/n4-and-or/half-{1,2}/benchmarks --all --out results/n4-and-or/plots

aig-exact aggregate --runs results/n4-and-or/half-{1,2}/benchmarks --out results/n4-and-or/tables
```

`plot` pairs the same function and gate budget under the two labels. Circles
show SAT at the minimum `k`. Triangles show UNSAT at `k-1`. Conflict counts
are the default because they measure solver work and are less sensitive to
machine speed or load. The two axes use the same scale with linear spacing
near zero to keep zero-conflict solves visible. Use `--metric runtime` with
either command to plot solver wall time on log axes.

Above the diagonal favors the x-axis configuration. Below it favors the
y-axis configuration. Missing measurements and incomplete or mismatched runs
are excluded. The single-pair command reports wins and ties at each budget
and supports PNG, SVG, and PDF output. Older near-minimum manifests are
classified by SAT/UNSAT status.

`--all` writes a PNG for each unordered pair of configuration labels with
comparable results. It uses the saved results, so the full set of 192
configurations means up to 18,336 plots. Files are named by metric and pair.

### Parallel runs / cluster use

Use disjoint shards of the identical manifest:

```bash
aig-exact run --manifest data/encoding-matrix.jsonl --shards 8 \
  --shard-index 0 --out results/encoding-matrix --resume
# Start seven other processes with shard-index 1,...,7.
```

For Slurm, see [docs/slurm.md](docs/slurm.md). The manifest row index modulo
`--shards` determines ownership; blank lines count toward indices. Do not
change the manifest while workers are running. Writes are per-run and atomic;
there is no shared JSONL file being appended by multiple workers. An exclusive
`.lock` rejects accidental concurrent ownership of a run. After a hard crash,
remove a stale lock only after confirming no worker still owns that run.

### Statistics and outputs

Every run has its own directory:

```text
results/<campaign>/<RUN_ID>/
  variables.json      SAT variable names, indexed from 1 (list offset + 1)
  solver.stderr       external solver diagnostics, when applicable
  witness.json        compact independently verified SAT circuit
  proof.drat          external proof, when requested (may be binary DRAT)
  proof-check.json    independent checker verdict and hashes, after check-proof
  result.json         statistics, status, hashes and provenance
```

`result.json` includes the task configuration, instance metadata, and signed SAT
assignment in `model`. It also records the SHA-256 hash of the DIMACS input.
The harness writes the working CNF in a temporary directory outside the run
output and removes it after each solve. Custom solver commands can read
`task.json` and `instance.json` alongside the temporary CNF while they run.

Recorded: encoding time, solver time, CNF variables/clauses/literals and length
histogram, solver counters when available, proof bytes, source hash, git commit,
Python/platform, solver identity, witness depth/fanouts/complemented edges and
restriction gate losses. Solver wall time includes process startup and reading
the CNF. External counters and memory/CPU fields
are best-effort parsers; absent metrics are null/missing, never invented zeros.

`aggregate` produces `runs.csv`, raw `runs.jsonl`, and `summary.json`. Summaries
separate SAT/UNSAT/unknown/error/timeout, show geometric mean, median, p95, maximum,
and timeout fraction, and group by configuration and source/solver fingerprint.
Successful-run means exclude timeouts; always report timeout counts beside them.
For fair comparisons use the same instance set, machine, thread policy, solver,
and seeds; avoid drawing conclusions from only a pooled mean. Export Parquet
with `aggregate ... --parquet` after installing the analysis extra.

## 7. Boolean-function and group-theoretic features

```bash
aig-exact features -n 4 --functions data/npn4.txt \
  --stabilizer-elements --out data/features4.jsonl

# Or inspect a single function:
aig-exact features -n 4 --hex 1669 --stabilizer-elements \
  --out data/1669-features.jsonl
```

Each line contains:

- Truth table and minimum-integer NPN representative.
- Essential-variable count, Hamming weight, ANF degree and monomial support.
- Complete Walsh spectrum, autocorrelation, pointwise sensitivities,
  maximum sensitivity, influence vector, Boolean derivatives.
- Every one-variable cofactor and its NPN class, monotonicity and unateness.
- Exact NPN group size, stabilizer size, orbit size, input-only stabilizer size,
  and orbits of signed restrictions `(variable,value)`.
- With `--stabilizer-elements`, **all** stabilizer elements, not heuristic
  generators or an approximate group size.

`degree=0` is used for the zero polynomial. Raw weight, signed spectra and
coordinate-ordered vectors are features of this representative; not all are
NPN invariants without normalization. Do not treat them as automatically
invariant. See [docs/mathematics.md](docs/mathematics.md) for conventions.

To attach exact cofactor complexities, first classify three-input functions:

```bash
aig-exact npn -n 3 --out data/npn3.txt
aig-exact reproduce -n 3 --functions data/npn3.txt --max-gates 10 \
  --out results/reproduction3 --resume
aig-exact features -n 4 --functions data/npn4.txt \
  --cofactor-minima results/reproduction3/minima.json \
  --stabilizer-elements --out data/features4.jsonl
```

The join requires EXACT records of dimension n-1 and fails if a needed class is
missing. Exact complexities of the four-input functions themselves are in the
four-input `minima.json`; join by canonical hex/NPN representative.

### Circuit structure and restriction experiments

```bash
aig-exact verify results/CAMPAIGN/RUN_ID/witness.json --hex 1669
aig-exact inspect results/CAMPAIGN/RUN_ID/witness.json \
  --out data/circuit-features.json

# Optional, requires the analysis extra; can be expensive:
aig-exact inspect results/CAMPAIGN/RUN_ID/witness.json --automorphisms \
  --out data/circuit-group.json
```

The optional automorphism count fixes individual primary inputs and constants,
allows gate permutations, treats AND ports as unordered and preserves wire
phases and the designated output. It counts signal-vertex maps, not artificial
permutations of duplicate incidence edges. It is a circuit-topology symmetry
under this explicit convention, not the NPN automorphism group of the function.

Restriction gate loss applies constant propagation, identities/complements,
structural hashing, then dead-gate removal. It describes **this particular
witness**. Observing that a restriction removes d gates does not prove that it
removes d gates from every circuit computing f; do not promote it into a circuit
lower bound without a universal argument.

Suggested first analyses: compare hard classes' cofactor complexity profiles,
stabilizers and restriction orbits; compare the same SAT/UNSAT instances across
encodings; inspect which toggle helps high-symmetry targets. No ML selector or
unproved mathematical pruning is included.

## 8. Truth-table and circuit formats

A truth table is a hex integer. **Bit t is f(x0,...,x[n-1]), where
xi = (t >> i) & 1.** Thus for two inputs x0=`a`, x1=`c`, AND=`8`, XOR=`6`.
For four inputs x0=`aaaa`, x1=`cccc`, x2=`f0f0`, x3=`ff00`.

A functions file contains one hex truth table per line; comments after `#` and
blank lines are allowed. The JSON input route accepts a list of hex strings or
an object with a `functions` list whose rows have `hex` fields.

Witness JSON:

```json
{"n": 2, "gates": [[2, 4], [3, 5], [7, 9]], "output": 10}
```

Source 0 is constant false, sources 1..n are inputs, subsequent sources are
AND gates in topological order. Literal `2*s` reads source s; `2*s+1` complements
it. The example is XOR with three AND nodes.

## 9. Independent tools and references

The main pipeline is self-contained Python plus a SAT solver; it does not
require building ABC, Percy, Kitty, or Mockturtle. Those remain useful independent
cross-checks and extension points:

- [OEIS A057241](https://oeis.org/A057241): AND/free-NOT worst-case complexity;
  [Schroeppel's notes](https://oeis.org/A057241/a057241.txt).
- [OEIS A000370](https://oeis.org/A000370): NPN class counts.
- [Haaswijk et al., SAT-Based Exact Synthesis](https://people.eecs.berkeley.edu/~alanmi/publications/2020/tcad20_exact.pdf): selection encodings, symmetry and topology experiments. Paper mode follows Sections III-A–D; AIG mode retains the original adaptations.
- [Percy](https://github.com/whaaswijk/percy), [Kitty](https://github.com/lsils/kitty),
  [Mockturtle](https://github.com/lsils/mockturtle).
- [Berkeley ABC](https://github.com/berkeley-abc/abc): independent synthesis oracle.
  Run `abc -c 'twoexact -h'` for your exact build, confirm AND-only mode and the
  truth-table convention, then compare minima. This repository does not wrap
  version-dependent ABC commands or count an ABC output as a certificate.
- [CaDiCaL](https://github.com/arminbiere/cadical),
  [Kissat](https://github.com/arminbiere/kissat), [DRAT-trim](https://github.com/marijnheule/drat-trim).

Full n=5 enumeration is intentionally **not** provided: generating every orbit
by scanning 2^32 functions is not an appropriate next step. The individual
encoders and feature extractor accept up to five inputs, but NPN representative
generation and full-coverage reproduction are limited to n<=4. Five-input feature
extraction is brute-force exact and may be slow. Scaling to 616,126 classes,
topology-aware methods and stronger function-specific lemmas are future work.

## Publish this source to GitHub

If this folder was supplied as an archive, extract it and run:

```bash
gh auth login
bash scripts/publish.sh aig-exact
```

This creates a **private** repository in your authenticated personal account
and pushes the source. It does not run tests, solvers or campaigns. It requires
GitHub CLI and a configured git author identity. If you already have an origin
remote, the script stops so you can inspect it and push manually. Research data,
large proofs and local virtual environments are ignored by git by default.

### Additional paper-AIG encodings

| CLI encoding | Circuit encoding | n=4 comparison with DITT and MSV |
| --- | --- | --- |
| `hybrid-unsat` | SSV for the first gate, DITT thereafter, with cofactor bounds | `bash run_n4_hybrid_unsat.sh` |
| `output-directed` | DITT prefix with a joint encoding of the last two gates | `bash run_n4_output_directed.sh` |
| `bde` | Backward 0/1 demands shared by all consumers of each gate | `bash run_n4_bde.sh` |

The output-directed and BDE scripts use the bundled 218 known minima and apply the same cofactor bounds to DITT and MSV. Each compares the minimum (SAT) and one gate below it (UNSAT when the minimum is positive). The hybrid script defaults to UNSAT and accepts `--include-sat`. It uses existing half-run minima when available and otherwise uses the bundled cohort. All three scripts accept `--workers` and `--timeout` and write a per-query CSV and a JSON summary under `results/`.
