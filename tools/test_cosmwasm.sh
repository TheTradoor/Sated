#!/usr/bin/env bash
# Run the checked policy and a handwritten Rust policy in the same CosmWasm host.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "${1:?output directory}"
out=$(realpath "$1")
cd "$root"
export SATED_VOUCHER_KERNEL="$out/transition.rs"
python -m sated emit-rust examples/portable/voucher.sated transition --stateful > "$SATED_VOUCHER_KERNEL"
for port in rust sated; do
    features=()
    if [[ $port == sated ]]; then features=(--features sated); fi
    CARGO_TARGET_DIR="$out/contract-target" RUSTFLAGS="-Ctarget-cpu=mvp -Clink-arg=--import-undefined" \
        cargo build --locked --release --target wasm32-unknown-unknown \
        --manifest-path tests/cosmwasm/contract/Cargo.toml "${features[@]}"
    wasm-opt --enable-bulk-memory --llvm-memory-copy-fill-lowering -Oz "$out/contract-target/wasm32-unknown-unknown/release/sated_cosmwasm_voucher.wasm" -o "$out/$port.wasm"
    cargo run --locked --manifest-path tests/cosmwasm/replay/Cargo.toml -- \
        "$out/$port.wasm" tests/voucher_cases.csv > "$out/$port.json"
done
