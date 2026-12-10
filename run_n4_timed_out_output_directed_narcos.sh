#!/usr/bin/env bash
set -euo pipefail
exec bash "$(dirname "${BASH_SOURCE[0]}")/scripts/run_n4_timeout_variant.sh" output-directed NARCOS
