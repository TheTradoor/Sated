use std::{env, fs, path::PathBuf, process::Command};

fn main() {
    let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..");
    println!("cargo:rerun-if-changed=../portable/inventory.sated");
    println!("cargo:rerun-if-changed=../../sated");
    println!("cargo:rerun-if-env-changed=PYTHON");
    let result = Command::new(env::var("PYTHON").unwrap_or_else(|_| "python3".into()))
        .current_dir(root)
        .args([
            "-m",
            "sated",
            "emit-rust",
            "examples/portable/inventory.sated",
            "reserve",
        ])
        .output()
        .expect("start the Sated compiler");
    assert!(
        result.status.success(),
        "{}",
        String::from_utf8_lossy(&result.stderr)
    );
    fs::write(
        PathBuf::from(env::var_os("OUT_DIR").unwrap()).join("reserve.rs"),
        result.stdout,
    )
    .expect("write generated stock policy");
}
