#!/bin/bash
# Run each tests/unit file on its own (16 at a time, 600 s cap each) and write
# one line per file: "<file> <exit> <pytest summary>". Usage: run_unit_files.sh OUTDIR
out=$1; mkdir -p "$out"
cd "$(dirname "$0")/../.."
find tests/unit -name 'test_*.py' | sort | xargs -P 16 -I{} bash -c '
  f={}; log="'"$out"'/$(echo $f | tr / _).log"
  timeout 600 direnv exec . python -m pytest "$f" -q -p no:randomly -o addopts="" -m "not sim" > "$log" 2>&1
  rc=$?; echo "$f $rc $(tail -1 "$log")"' > "$out/summary.txt"
