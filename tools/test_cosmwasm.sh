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
# Rust panic locations can otherwise embed different absolute paths in deployable Wasm.
cargo_home=$(realpath "${CARGO_HOME:-$HOME/.cargo}")
flags_wasm=(-Ctarget-cpu=mvp -Clink-arg=--import-undefined
            "--remap-path-prefix=$root=/sated" "--remap-path-prefix=$out=/build"
            "--remap-path-prefix=$cargo_home=/cargo")
printf -v encoded '%s\x1f' "${flags_wasm[@]}"
encoded=${encoded%$'\x1f'}
export SATED_VOUCHER_KERNEL="$out/transition.rs"
python -m sated emit-rust examples/portable/voucher.sated transition --stateful > "$SATED_VOUCHER_KERNEL"
for port in rust rust-factored sated rust-state-first sated-deferred; do
    features=()
    if [[ $port == sated ]]; then features=(--features sated); fi
    if [[ $port == rust-factored || $port == rust-state-first ]]; then features=(--features "$port"); fi
    if [[ $port == sated-deferred ]]; then
        export SATED_VOUCHER_KERNEL="$out/deferred.rs"
        python -m sated emit-rust examples/portable/voucher.sated transition --stateful \
            --defer-bool is_issuer --defer-bool is_holder > "$SATED_VOUCHER_KERNEL"
        features=(--features sated-deferred)
    fi
    CARGO_TARGET_DIR="$out/contract-target" CARGO_ENCODED_RUSTFLAGS="$encoded" \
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
        if [[ $profile == size ]]; then
            cargo run --locked --manifest-path tests/cosmwasm/replay/Cargo.toml -- \
                "$out/$artifact.wasm" tests/voucher_holdout.csv > "$out/$artifact-holdout.json"
        fi
    done
done

python tools/score_cosmwasm.py "$out" "${profiles[@]}" > "$out/score.json"

export SATED_RELEASE_KERNEL="$out/release.rs"
python -m sated emit-rust examples/portable/release.sated approve --stateful > "$SATED_RELEASE_KERNEL"
cargo test --locked --manifest-path tests/cosmwasm/contract/Cargo.toml --features release-kernel --example two_approvals
CARGO_TARGET_DIR="$out/contract-target" CARGO_ENCODED_RUSTFLAGS="$encoded" \
    cargo build --locked --release --target wasm32-unknown-unknown \
    --manifest-path tests/cosmwasm/contract/Cargo.toml --features release-kernel --example two_approvals
wasm-opt --enable-bulk-memory --llvm-memory-copy-fill-lowering -Oz \
    "$out/contract-target/wasm32-unknown-unknown/release/examples/two_approvals.wasm" -o "$out/two-approvals.wasm"
cargo run --locked --manifest-path tests/cosmwasm/replay/Cargo.toml --bin release -- \
    "$out/two-approvals.wasm" tests/release_cases.csv > "$out/two-approvals.json"
