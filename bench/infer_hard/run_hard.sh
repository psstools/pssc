#!/bin/bash
# Run every model here on bc, 3 seeds each, in parallel; results in $1/.
#   bench/infer_hard/run_hard.sh bench/infer_hard/out
OUT=${1:-out}
mkdir -p "$OUT"
cd "$(dirname "$0")/../.."
for m in bench/infer_hard/*.pss; do
  n=$(basename "$m" .pss)
  ( timeout 300 direnv exec . python scripts/bench_bc.py "$m" --root pss_top --export T \
      --seeds 1-3 --json "$OUT/$n.json" --log-dir "$OUT/$n.logs" > "$OUT/$n.log" 2>&1
    echo "exit=$?" >> "$OUT/$n.log" ) &
done
wait
for m in bench/infer_hard/*.pss; do
  n=$(basename "$m" .pss)
  printf "%-18s %s\n" "$n" "$(grep -v direnv "$OUT/$n.log" | tail -4 | tr '\n' ' ' | cut -c1-220)"
done
