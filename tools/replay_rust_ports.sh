#!/usr/bin/env bash
# Rebuild the pinned upstream ports, then compare their observations case by case.
set -euo pipefail
baseline=$(realpath "$1")
out=$(realpath "$2")
work=$(mktemp -d "$out/rust-ports.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
cp -R "$baseline/bench/rust" "$work/crates"
python "$baseline/compare/ports/generate.py" "$work/source"
for port in rust pinocchio anchor; do
    cp "$work/source/$port.rs" "$work/crates/$port/src/lib.rs"
    cp "$work/source/math.rs" "$work/crates/$port/src/math.rs"
done
for port in rust pinocchio anchor; do
    mkdir -p "$out/bin/$port"
    flags=""
    if [[ $port == anchor ]]; then
        flags="--remap-path-prefix=${CARGO_HOME:-$HOME/.cargo}/registry/src=/build/cargo/registry/src"
    fi
    RUSTFLAGS="$flags" PATH="$SATED_PLATFORM_TOOLS/rust/bin:$SATED_PLATFORM_TOOLS/llvm/bin:$PATH" CARGO_TARGET_DIR="$work/target" \
        cargo build --locked --release --target sbpfv3-solana-solana --manifest-path "$work/crates/$port/Cargo.toml"
    "$SATED_PLATFORM_TOOLS/llvm/bin/llvm-objcopy" --strip-sections \
        "$work/target/sbpfv3-solana-solana/release/bench_$port.so" "$out/bin/$port/full.so"
    (cd "$out" && "$CARGO_TARGET_DIR/release/decisions" --full "$port" > "$port.csv")
done
