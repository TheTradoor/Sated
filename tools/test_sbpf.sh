#!/usr/bin/env bash
# Rebuild each dispatcher and run exactly the locked upstream VM and its wide-word oracle.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
baseline=$(realpath "${1:?Rootbit checkout}")
oracle=$(realpath "${2:?lean-rattle checkout}")
export SATED_PLATFORM_TOOLS
SATED_PLATFORM_TOOLS=$(realpath "${3:?Anza platform-tools v1.57}")
mkdir -p "${4:?output directory}"
out=$(realpath "$4")
test "$(git -C "$baseline" rev-parse HEAD)" = d628b6d3c8772499547fdf7df4c02d4a55c21a1f
test "$(git -C "$oracle" rev-parse HEAD)" = d9db05979dbe443e50ad96aaa45c0f5a1b36365a
mkdir -p "$out"/{bin/c,bin/rootbit,wide,harness/src,development}
cp "$baseline"/suite/harness/{Cargo.toml,Cargo.lock} "$out/harness/"
cp -R "$baseline/suite/harness/src/." "$out/harness/src/"
cp "$root/tests/sbpf_accounts.rs" "$out/harness/src/bin/sated_accounts.rs"
cp "$root/tests/sbpf_voucher.rs" "$out/harness/src/bin/sated_voucher.rs"
export CARGO_TARGET_DIR=${CARGO_TARGET_DIR:-$out/target}
cp "$root/tests/sbpf_release.rs" "$out/harness/src/bin/sated_release.rs"
cargo build --release --locked --manifest-path "$out/harness/Cargo.toml" --bin decisions --bin wide --bin sated_accounts --bin sated_voucher --bin sated_release
cd "$root"
"$CARGO_TARGET_DIR/release/sated_release" "$root/tools/build_release.py" "$out/release.so" "$root/tests/release_cases.csv" | tee "$out/release.log"
"$CARGO_TARGET_DIR/release/sated_voucher" "$root/tools/build_voucher.py" "$out/voucher.so" "$root/tests/voucher_cases.csv" | tee "$out/voucher.log"
for port in native pin; do
    "$CARGO_TARGET_DIR/release/sated_voucher" "$root/tools/build_voucher_baseline.py" "$out/voucher-$port.so" "$root/tests/voucher_cases.csv" "$port" | tee "$out/voucher-$port.log"
done
python -m sated build examples/portable/inventory.sated reserve --target sbpf -o "$out/reserve.so"
"$CARGO_TARGET_DIR/release/sated_accounts" "$out/reserve.so" --reserve
python -m sated build examples/solana/finance.sated dispatch --target sbpf -o "$out/bin/c/full.so"
python "$baseline/rootbit.py" --compact-errors "$baseline/compare/full.root" -o "$out/bin/rootbit/full.so"
for op in add sub mul div rem muldiv muldiv_up muldiv_strict pow_scaled; do
    python -m sated build examples/solana/words.sated "$op" --target sbpf -o "$out/wide/$op.so"
done
(cd "$out/wide" && "$CARGO_TARGET_DIR/release/wide") | tee "$out/wide.log"
cd "$out"
"$CARGO_TARGET_DIR/release/sated_accounts" wide/div.so --division | tee division.log
"$CARGO_TARGET_DIR/release/sated_accounts" wide/muldiv.so --muldiv
"$CARGO_TARGET_DIR/release/sated_accounts" wide/muldiv_up.so --muldiv-up
# Compile each scale as a literal so these cases exercise constant-divisor lowering.
: > fixed-scale-vm.csv
for scale in 0 1 2 3 4294967295 4294967297 4398046511103 4398046511105 \
             100000000000 1000000000000000000 9223372036854775808 18446744073705357312 18446744073709551615; do
    cat > wide/fixed.sated <<SATED
fn check(a:u64, b:u64, bias:u64, product:u64)->u64 {
    let scale = ${scale}u64;
    if product == 1u64 { a*b } else { ((a.u128*b.u128 + bias.u128) / scale.u128).u64 }
}
SATED
    (cd "$root" && python -m sated build "$out/wide/fixed.sated" check --target sbpf -o "$out/wide/fixed.so")
    "$CARGO_TARGET_DIR/release/sated_accounts" wide/fixed.so --fixed "$scale" "$out/fixed-scale-vm.csv"
done
python "$root/tools/check_formal.py" --fixed-scale-vm "$out/fixed-scale-vm.csv" | tee fixed-scale-proof.json
bash "$root/tools/test_compact_ratios.sh" "$out"
python "$root/tools/sbpf_edges.py" "$oracle" > edges.csv
for impl in c rootbit; do
    "$CARGO_TARGET_DIR/release/sated_accounts" "bin/$impl/full.so" edges.csv
done
python "$baseline/compare/full.py" "$oracle" > full.csv
echo "8beb6f126bbaf3a515ae319af1f960999f9432c462590899eccfab8c0921f176  full.csv" | sha256sum -c -
python "$baseline/compare/full.py" "$oracle" --development > development/full.csv
ln -sfn ../bin development/bin
for batch in . development; do
    for impl in c rootbit; do
        (cd "$batch" && "$CARGO_TARGET_DIR/release/decisions" --full "$impl" > "$impl.csv")
    done
done
python "$root/tools/sbpf_score.py" "$baseline" "$out" | tee report.json
python "$root/tools/profile_liquidity.py" "$out" | tee liquidity-profile.json
python "$root/tools/profile_liquidity.py" "$out" --full-width | tee liquidity-full-width-profile.json
python "$root/tools/profile_schedule.py" "$out" | tee schedule-profile.json
bash "$root/tools/replay_rust_ports.sh" "$baseline" "$out"
python "$root/tools/compare_release.py" "$out" "$baseline" "$out/comparison.csv"
