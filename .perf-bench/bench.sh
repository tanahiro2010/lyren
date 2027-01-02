#!/usr/bin/env bash
# Build every .perf-bench/*.lyr with the lyr of one side, as a binary of
# bootstrap/text so that it uses that tree's copy.replace.
set -euo pipefail
lyr=$1 out=$2
config=lyren/bootstrap/text/.config.lyr
cp "$config" "$config.orig"
for source in "$BENCH_DIR"/*.lyr; do
  name=$(basename "$source" .lyr)
  cp "$source" "lyren/bootstrap/text/perf_$name.lyr"
  sed -i.bak "s/targets := \[/targets := [\n    binary (name := \"perf_$name\", source := \"perf_$name.lyr\", deps := [copy, external (package := \"bootstrap\/io\", name := \"print\")]),/" "$config"
done
sed -i.bak 's/(external, lib, package, suite)/(binary, external, lib, package, suite)/' "$config"
grep -q 'env.std.build' "$config"
for source in "$BENCH_DIR"/*.lyr; do
  name=$(basename "$source" .lyr)
  log=$("$lyr" build "//bootstrap/text:perf_$name" --release 2>&1) || { echo "$log"; exit 1; }
  echo "$log" | tail -3
  cp "$(echo "$log" | awk '$1 == "Built" { print $2 }' | tail -1)" "$out/cases/$name"
done
mv "$config.orig" "$config"
rm "$config.bak" lyren/bootstrap/text/perf_*.lyr
