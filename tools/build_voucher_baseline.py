"""Build a reference program using the Rust compiler shipped with Anza v1.57."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

from build_voucher import ROOT, public_key

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--target", choices=["sbpf"], required=True)
parser.add_argument("--implementation", choices=["native", "pin"], required=True)
parser.add_argument("--issuer", required=True)
parser.add_argument("-o", type=Path, required=True)
args = parser.parse_args()
platform = Path(os.environ["SATED_PLATFORM_TOOLS"]).resolve()
with tempfile.TemporaryDirectory(dir=args.o.parent) as temp:
    build = Path(temp).resolve()
    env = dict(os.environ, PATH=os.pathsep.join([str(platform / "rust/bin"), str(platform / "llvm/bin"), os.environ["PATH"]]),
               CARGO_TARGET_DIR=str(build), SATED_BENCH_ISSUER=public_key(args.issuer).hex())
    subprocess.run([platform / "rust/bin/cargo", "build", "--release", "--locked", "--features", args.implementation,
                    "--target", "sbpfv3-solana-solana", "--manifest-path", ROOT / "tests/voucher-rust/Cargo.toml"],
                   env=env, check=True)
    elf = build / "sbpfv3-solana-solana/release/sated_voucher_baseline.so"
    subprocess.run([platform / "llvm/bin/llvm-objcopy", "--strip-sections", elf, build / "output.so"], check=True)
    os.replace(build / "output.so", args.o)
