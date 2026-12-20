"""Select the fastest measured Rust and Sated funded releases on the frozen primary trace."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from funded_profile import historical
from compare_funded_move import FIXED, ROOT, load_protocol

CONTRACT = ROOT / "tests/cosmwasm/contract/Cargo.toml"
REPLAY = ROOT / "tests/cosmwasm/replay/Cargo.toml"
RUST_PORTS = ("match", "state_first", "bit_mask")
EXTRA_RUST_PORTS = ("compact", "select")
TRANSFER_PORT = "combined_mask"


def run(*cmd, env=None):
    return subprocess.check_output(cmd, cwd=ROOT, env=env, text=True)


def replay(binary, fixture, rows):
    report = json.loads(run("cargo", "run", "--quiet", "--locked", "--manifest-path", REPLAY, "--bin", "release",
                            "--", binary, fixture))
    expected = [",".join(row.values()) for row in rows]
    if [row["case"] for row in report["rows"]] != expected or report["bytes"] != binary.stat().st_size:
        raise ValueError(f"receipt mismatch: {binary.name}")
    report["total_vm_gas"] = sum(row["gas"] for row in report["rows"])
    report["sha256"] = hashlib.sha256(binary.read_bytes()).hexdigest()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="output directory for Wasm and raw receipts")
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    config, cases = load_protocol()
    profiles = json.loads((FIXED / "profiles.json").read_text())
    cargo_home = Path(os.environ.get("CARGO_HOME", Path.home() / ".cargo")).resolve()
    target = out / "contract-target"
    flags = ["-Ctarget-cpu=mvp", "-Clink-arg=--import-undefined", f"--remap-path-prefix={ROOT}=/sated",
             f"--remap-path-prefix={out}=/build", f"--remap-path-prefix={cargo_home}=/cargo"]
    generated = out / "release.rs"
    generated.write_text(run(sys.executable, "-m", "sated", "emit-rust", "examples/portable/release.sated",
                             "approve", "--stateful"))
    results = {}
    primary_cache = {}
    for port in ("sated", *RUST_PORTS, *EXTRA_RUST_PORTS, TRANSFER_PORT):
        policy = generated if port == "sated" else FIXED / (port + ".rs")
        env = dict(os.environ, CARGO_TARGET_DIR=str(target), CARGO_ENCODED_RUSTFLAGS="\x1f".join(flags),
                   SATED_RELEASE_KERNEL=str(policy))
        run("cargo", "build", "--quiet", "--locked", "--release", "--target", "wasm32-unknown-unknown",
            "--manifest-path", CONTRACT, "--features", "release-kernel", "--example", "two_approvals", env=env)
        raw = target / "wasm32-unknown-unknown/release/examples/two_approvals.wasm"
        for profile, opts in profiles.items():
            name = f"{port}-{profile}"
            binary = out / (name + ".wasm")
            run("wasm-opt", "--enable-bulk-memory", "--llvm-memory-copy-fill-lowering", *opts, raw, "-o", binary)
            digest = hashlib.sha256(binary.read_bytes()).hexdigest()
            if digest not in primary_cache:
                primary_cache[digest] = replay(binary, ROOT / config["primary"], cases["primary"])
            report = primary_cache[digest]
            results[name] = {"port": port, "profile": profile, **report}
    def rank(name):
        row = results[name]
        return row["total_vm_gas"], row["bytes"], row["port"], row["profile"]
    def winner(ports):
        return min((name for name, report in results.items() if report["port"] in ports), key=rank)

    prior_ports = (*RUST_PORTS, *EXTRA_RUST_PORTS)
    selected = {"sated": winner(("sated",)), "rust": winner(RUST_PORTS), "pr20_controls": winner(prior_ports),
                "strongest_measured_rust": winner((*prior_ports, TRANSFER_PORT))}
    extra = {name: replay(out / (name + ".wasm"), ROOT / config["holdout"], cases["holdout"])
             for name in dict.fromkeys(selected.values())}

    def compare(rust):
        comparisons = {}
        for cohort, reports in (("primary", results), ("holdout", extra)):
            generated, manual = reports[selected["sated"]], reports[selected[rust]]
            differences = [x["gas"] - y["gas"] for x, y in zip(generated["rows"], manual["rows"], strict=True)]
            comparisons[cohort] = {"wins": sum(v < 0 for v in differences), "ties": differences.count(0),
                                   "losses": sum(v > 0 for v in differences), "gas_delta": sum(differences)}
        return comparisons

    old = {port: historical("cosmwasm", {
        cohort: [(row["case"], row["gas"]) for row in reports[selected[port]]["rows"]]
        for cohort, reports in (("primary", results), ("holdout", extra))},
        size=results[selected[port]]["bytes"],
        opens=results[selected[port]]["open_gas"] | extra[selected[port]]["open_gas"])
        for port in ("sated", "pr20_controls", "strongest_measured_rust")}
    print(json.dumps({"pr20": old, "primary": results, "selected": selected, "holdout": extra,
                      "comparisons": compare("rust"), "pr20_controls_comparisons": compare("pr20_controls"), "strongest_comparisons": compare("strongest_measured_rust")},
                     indent=2))


if __name__ == "__main__":
    main()
