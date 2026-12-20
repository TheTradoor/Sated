use std::{env, fs, path::PathBuf};
fn main() {
    println!("cargo:rerun-if-env-changed=SATED_BENCH_ISSUER");
    let key = env::var("SATED_BENCH_ISSUER").expect("issuer hex");
    assert_eq!(key.len(), 64);
    let bytes: Vec<u8> = (0..32).map(|i| u8::from_str_radix(&key[2*i..2*i+2], 16).unwrap()).collect();
    fs::write(PathBuf::from(env::var_os("OUT_DIR").unwrap()).join("issuer.bin"), bytes).unwrap();
}
