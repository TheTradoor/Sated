#!/usr/bin/env bash
# Run the checked policy and a handwritten Rust policy in the same CosmWasm host.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "${1:?output directory}"
out=$(realpath "$1")
profiles=(size)
if [[ ${2:-} == --profiles ]]; then
    profiles+=(speed balanced size2 speed-size converge speed-converge)
elif [[ $# != 1 ]]; then
    echo "usage: $0 OUTPUT [--profiles]" >&2
    exit 2
fi
cd "$root"
export SATED_VOUCHER_KERNEL="$out/transition.rs"
python -m sated emit-rust examples/portable/voucher.sated transition --stateful > "$SATED_VOUCHER_KERNEL"
for port in rust sated; do
    features=()
    if [[ $port == sated ]]; then features=(--features sated); fi
    CARGO_TARGET_DIR="$out/contract-target" RUSTFLAGS="-Ctarget-cpu=mvp -Clink-arg=--import-undefined" \
        cargo build --locked --release --target wasm32-unknown-unknown \
        --manifest-path tests/cosmwasm/contract/Cargo.toml "${features[@]}"
    for profile in "${profiles[@]}"; do
        case $profile in
            size) flags=(-Oz); artifact=$port ;;
            speed) flags=(-O3); artifact=$port-$profile ;;
            balanced) flags=(-Os); artifact=$port-$profile ;;
            size2) flags=(-Oz -Oz); artifact=$port-$profile ;;
            speed-size) flags=(-O3 -Oz); artifact=$port-$profile ;;
            converge) flags=(-Oz --converge); artifact=$port-$profile ;;
            speed-converge) flags=(-O3 -Oz --converge); artifact=$port-$profile ;;
        esac
        wasm-opt --enable-bulk-memory --llvm-memory-copy-fill-lowering "${flags[@]}" \
            "$out/contract-target/wasm32-unknown-unknown/release/sated_cosmwasm_voucher.wasm" -o "$out/$artifact.wasm"
        cargo run --locked --manifest-path tests/cosmwasm/replay/Cargo.toml -- \
            "$out/$artifact.wasm" tests/voucher_cases.csv > "$out/$artifact.json"
    done
done
