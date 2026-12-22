#!/usr/bin/env bash
# Consume the verified v3.5 replay and its locked LiteSVM binaries.
set -euo pipefail
reference=$(realpath "${1:?v3.5 replay directory}")
edges=$(realpath "${2:?finance edge corpus}")
out=$(realpath -m "${3:?fresh output directory}")
rootbit=$(realpath "${4:?pinned Rootbit v3.5 checkout}")
oracle=$(realpath "${5:?pinned Lean-Rattle oracle checkout}")
runner="${CARGO_TARGET_DIR:?}/release"
test "$(git -C "$rootbit" rev-parse HEAD)" = ec5fd4d5fce63b28d5b73841d6b2885266edd277
test "$(git -C "$oracle" rev-parse HEAD)" = d9db05979dbe443e50ad96aaa45c0f5a1b36365a
mkdir "$out"
mkdir -p "$out/bin/sated" "$out/bin/rootbit" "$out/wide"
cp "$reference/full.csv" "$out/"
cp "$reference/bin/rootbit/full.so" "$out/bin/rootbit/"
python -m sated build examples/solana/finance.sated dispatch --target sbpf-v2 --solana-entry-r0 --first-tag 10 --leaf-tag 13 --subtree-tag 1 --return-limit 5 --outline-scalar basis_point_power -o "$out/bin/sated/full.so"
sha256sum "$out/bin/sated/full.so"
echo "17374479d2b7d1c02a7c1ffde50cc132477544a448549f9a4e60b6682f62ae34  $out/bin/sated/full.so" | sha256sum -c -
(cd "$out" && "$runner/decisions" --full rootbit >rootbit.csv && "$runner/decisions" --full sated >sated.csv)
cmp "$out/rootbit.csv" "$reference/rootbit.csv"
python tools/score_rootbit35.py "$out" --require-overall --require-linear-fee-wins --require-fixed-fee-wins --require-wins 1 2 3 4 5 6 7 8 9 10 11 12 13 14
python tools/profile_fee_range35.py "$out"
"$runner/sated_accounts" "$out/bin/sated/full.so" "$edges" --account-flags
python -m sated build examples/solana/finance.sated proportional_shares --target sbpf-v2 -o "$out/wide/proportions.so"
"$runner/sated_accounts" "$out/wide/proportions.so" --proportions
python -m sated build examples/solana/finance.sated wrap_add --target sbpf-v2 -o "$out/wide/wrap_add.so"
"$runner/sated_accounts" "$out/wide/wrap_add.so" --wrap-add
for operation in add sub mul div rem muldiv muldiv_up muldiv_strict pow_scaled; do
    python -m sated build examples/solana/words.sated "$operation" --target sbpf-v2 -o "$out/wide/$operation.so"
done
(cd "$out/wide" && "$runner/wide") | tee "$out/wide.log"
"$runner/sated_accounts" "$out/wide/div.so" --division
"$runner/sated_accounts" "$out/wide/muldiv.so" --muldiv
"$runner/sated_accounts" "$out/wide/muldiv_up.so" --muldiv-up
bash tools/test_compact_ratios.sh "$out" sbpf-v2
(cd "$out" && sha256sum full.csv rootbit.csv sated.csv bin/*/full.so >hashes.txt)

# Independent joint seed, kept separate from the preview measurements.
holdout="$out/holdout"
mkdir -p "$holdout/bin/rootbit" "$holdout/bin/sated"
cp "$out/bin/rootbit/full.so" "$holdout/bin/rootbit/"
cp "$out/bin/sated/full.so" "$holdout/bin/sated/"
python "$rootbit/compare/full.py" "$oracle" --joint 3763404382 > "$holdout/full.csv"
(cd "$holdout" && "$runner/decisions" --full rootbit >rootbit.csv && "$runner/decisions" --full sated >sated.csv)
python tools/score_rootbit35.py "$holdout" --require-overall --require-linear-fee-wins --require-fixed-fee-wins --require-wins 1 2 3 4 5 6 7 8 9 10 11 12 13 14
(cd "$holdout" && sha256sum full.csv rootbit.csv sated.csv bin/*/full.so >hashes.txt)
