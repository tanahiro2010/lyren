#!/usr/bin/env bash
# Build every .perf-bench/*.lyr with the lyr of one side. The working directory is that
# side's tree, so `env.std` is its standard library. Edit this for other kinds of
# benchmark: leave executables in OUT/cases and their input in OUT/stdin/NAME.
set -euo pipefail
lyr=$1 out=$2
# A file is built inside the tree so that it gets the dialect and imports of tests/full.
dir=tests/full/perf_bench_tmp
mkdir -p "$dir"
for source in "$BENCH_DIR"/*.lyr; do
  name=$(basename "$source" .lyr)
  cp "$source" "$dir/$name.lyr"
  "$lyr" build "$dir/$name.lyr" --out "$out/cases/$name"
done
rm -r "$dir"
