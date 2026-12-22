#!/usr/bin/env bash
# Run from the Sated checkout with Python 3.12 and Cargo 1.100.1.
set -euo pipefail
rb=$(realpath "${1:?Rootbit checkout}")
oracle=$(realpath "${2:?Lean-Rattle oracle checkout}")
sated=$(realpath "${3:?Sated finance ELF}")
out=$(realpath -m "${4:?new evidence directory}")
tools=$(cd "$(dirname "$0")" && pwd)
test "$(git -C "$rb" rev-parse HEAD)" = ec5fd4d5fce63b28d5b73841d6b2885266edd277
test "$(git -C "$oracle" rev-parse HEAD)" = d9db05979dbe443e50ad96aaa45c0f5a1b36365a
mkdir "$out"
cd "$out"
mkdir -p bin/{rootbit,sated}
python "$rb/compare/full.py" "$oracle" --joint 350035 > full.csv
python "$rb/rootbit.py" --compact-errors --range-opt "$rb/compare/full.root" -o bin/rootbit/full.so
cp "$sated" bin/sated/full.so
sha256sum -c <<'HASHES'
12f6deb263de36b2832c680dd93c91c6ef630eb840701dd64e9e162fc0191c0a  full.csv
d1e20ccedc37100b888cd8b567b6b022b22f544f9a7afd63a4cc52106335b88f  bin/rootbit/full.so
6f550c53dddb06f6201b7028b61fb889d328fdeb13e2732a886275191257b143  bin/sated/full.so
HASHES
target=${CARGO_TARGET_DIR:-"$rb/suite/harness/target"}
cargo build --locked --release --manifest-path "$rb/suite/harness/Cargo.toml" --target-dir "$target" --bin decisions
"$target/release/decisions" --full rootbit > rootbit.csv
echo '73031dbd5e6e939e7edc514c0b6c6fad546c146a3b949501f405e206a0cc4c38  rootbit.csv' | sha256sum -c -
"$target/release/decisions" --full sated > sated.csv
python "$tools/score_rootbit35.py" .
python "$tools/profile_fee_range35.py" .
sha256sum full.csv rootbit.csv sated.csv bin/*/full.so "$target/release/decisions" > hashes.txt
