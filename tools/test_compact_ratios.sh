#!/usr/bin/env bash
# Exercise both compiler paths with the same locked VM and word oracle.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
replay=$(realpath "${1:?output from the Solana replay}")
target=${2:-sbpf}
runner="${CARGO_TARGET_DIR:?}/release/sated_accounts"
cd "$root"
out="$replay/compact"
mkdir -p "$out"
: > "$out/vm.csv"
for scale in 0 1 2 3 4294967295 4294967297 4398046511103 4398046511105 \
             100000000000 1000000000000000000 9223372036854775808 18446744073705357312 18446744073709551615; do
    cat > "$out/rule.sated" <<SATED
fn biased(a:u64,b:u64,x:u64)->u64 {
    if x==0u64 { (a.u128*b.u128/${scale}u64.u128).u64 }
    else { ((a.u128*b.u128+x.u128)/${scale}u64.u128).u64 }
}
fn multiply(a:u64,b:u64)->u64 { a*b }
fn add_words(a:u64,b:u64)->u64 { a+b }
fn square(a:u64)->u64 { (a.u128*a.u128/${scale}u64.u128).u64 }
fn check(a:u64,b:u64,x:u64,op:u64)->u64 requires op>=0u64 && op<=4u64; {
    if op==1u64 { multiply(a,b) } else {
        if op==2u64 { square(a) } else {
            if op==3u64 { add_words(a,b) } else { biased(a,b,x) }
        }
    }
}
SATED
    python -m sated build "$out/rule.sated" check --target "$target" -o "$out/program.so"
    "$runner" "$out/program.so" --fixed-compact "$scale" "$out/vm.csv"
done
python tools/check_formal.py --fixed-scale-vm "$out/vm.csv" > "$out/audit.json"
