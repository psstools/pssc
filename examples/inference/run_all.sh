#!/bin/bash
# Run every inference example once, time it, and count what was inferred.
#
#   examples/inference/run_all.sh [SEED]          (default seed 1)
#
# Each example is one `pssc run`: parse, elaborate, lower to bytecode and
# run, in one process. "wall" is that whole process, Python start-up
# included; the inference itself is a small part of it (see README.md for
# per-stage times from scripts/bench_bc.py). "inferred" counts the actions
# the activity never named: every line the run printed, less the ones the
# activity asked for, less the PASS line.
set -u
SEED=${1:-1}
cd "$(dirname "$0")/../.."
run() { if command -v pssc >/dev/null 2>&1; then pssc "$@"; else python -m pssc "$@"; fi; }

printf "%-28s %6s %8s %8s  %s\n" example wall actions inferred result
for f in examples/inference/[0-9][0-9]_*.pss; do
  name=$(basename "$f" .pss)
  # traversals written in the activity (`do x;` or `do x with {...};`)
  asked=$(grep -oE '\bdo [A-Za-z_0-9]+( with|;)' "$f" | wc -l)
  start=$(date +%s.%N)
  out=$(run run "$f" --root pss_top::main --seed "$SEED" 2>&1 | grep -v '^direnv')
  end=$(date +%s.%N)
  wall=$(awk -v a="$start" -v b="$end" 'BEGIN { printf "%.2fs", b - a }')
  verdict=$(echo "$out" | grep -oE '^(PASS|FAIL)' | tail -1)
  total=$(echo "$out" | grep -vcE '^(PASS|FAIL)')
  # `repeat (N)` and `replicate (N)` multiply the traversals inside it; count those by hand.
  case $name in
    02_soc_bringup) asked=3 ;;
    12_control_flow) asked=$(echo "$out" | grep -c '^checksum') ;;
    14_schedule_replicate) asked=$(echo "$out" | grep -cE '^(checksum|test_)') ;;
    15_pipelined_compound) asked=$(echo "$out" | grep -c '^checksum') ;;
  esac
  printf "%-28s %6s %8d %8d  %s\n" "$name" "$wall" "$total" "$((total - asked))" "${verdict:-?}"
done
