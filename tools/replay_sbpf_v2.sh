#!/usr/bin/env bash
# Consume the verified v3.5 replay and its locked LiteSVM binaries.
set -euo pipefail
reference=$(realpath "${1:?v3.5 replay directory}")
edges=$(realpath "${2:?finance edge corpus}")
out=$(realpath -m "${3:?fresh output directory}")
runner="${CARGO_TARGET_DIR:?}/release"
mkdir "$out"
mkdir -p "$out/bin/sated" "$out/bin/rootbit" "$out/wide"
cp "$reference/full.csv" "$out/"
cp "$reference/bin/rootbit/full.so" "$out/bin/rootbit/"
python -m sated build examples/solana/finance.sated dispatch --target sbpf-v2 -o "$out/bin/sated/full.so"
(cd "$out" && "$runner/decisions" --full rootbit >rootbit.csv && "$runner/decisions" --full sated >sated.csv)
cmp "$out/rootbit.csv" "$reference/rootbit.csv"
python tools/score_rootbit35.py "$out"
python tools/profile_fee_range35.py "$out"
"$runner/sated_accounts" "$out/bin/sated/full.so" "$edges"
for operation in add sub mul div rem muldiv muldiv_up muldiv_strict pow_scaled; do
    python -m sated build examples/solana/words.sated "$operation" --target sbpf-v2 -o "$out/wide/$operation.so"
done
(cd "$out/wide" && "$runner/wide") | tee "$out/wide.log"
"$runner/sated_accounts" "$out/wide/div.so" --division
"$runner/sated_accounts" "$out/wide/muldiv.so" --muldiv
"$runner/sated_accounts" "$out/wide/muldiv_up.so" --muldiv-up
bash tools/test_compact_ratios.sh "$out" sbpf-v2
(cd "$out" && sha256sum full.csv rootbit.csv sated.csv bin/*/full.so >hashes.txt)
