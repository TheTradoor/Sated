"""Check real standalone Wasm exports against the scalar IR using Node's Wasm engine."""
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sated.modules import load_project
from sated.portable_ir import execute, lower_entry
from sated.runtime import Fault, Limit
from sated.wasm import build_wasm

JS = """
const fs = require('node:fs');
(async () => {
  const {instance} = await WebAssembly.instantiate(fs.readFileSync(process.argv[1]));
  const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
  for (const [args, expected] of cases) {
    let result;
    try { result = BigInt.asUintN(64, instance.exports.run(...args.map(BigInt))).toString(); }
    catch (e) { if (!(e instanceof WebAssembly.RuntimeError)) throw e; result = 'trap'; }
    if (result !== expected) throw new Error(JSON.stringify([args, expected, result]));
  }
})().catch(e => { console.error(e); process.exitCode = 1; });
"""


def check(path, name, cases, malformed, folder):
    funcs = load_project(path)
    entry = funcs.entry_points[name]
    ir = lower_entry(funcs, entry)
    output = folder / "program.wasm"
    build_wasm(funcs, entry, output)
    observations = []
    for args in cases:
        try:
            expected = str(int(execute(ir, args)))
        except (Fault, Limit):
            expected = "trap"
        observations.append(([str(int(v)) for v in args], expected))
    observations.extend((list(map(str, args)), "trap") for args in malformed)
    subprocess.run(["node", "-e", JS, str(output)], input=json.dumps(observations), text=True, check=True)
    return len(observations)


def check_deferred(folder):
    path = ROOT / "examples/portable/voucher.sated"
    code = subprocess.check_output([sys.executable, "-m", "sated", "emit-rust", path, "transition",
                                    "--stateful", "--defer-bool", "is_issuer", "--defer-bool", "is_holder"],
                                   cwd=ROOT, text=True)
    harness = r"""
fn main() {
    for state in 0..=255u8 {
        for issue in [false, true] {
            for issuer in [false, true] {
                for holder in [false, true] {
                    let mut called = (false, false);
                    let actual = sated_rule(state, issue,
                        || { called.0 = true; Ok::<_, u8>(issuer) },
                        || { called.1 = true; Ok::<_, u8>(holder) }).unwrap();
                    let expected = match (state, issue, issuer, holder) {
                        (0, true, true, _) => Some(1), (1, false, _, true) => Some(2), _ => None
                    };
                    assert_eq!(actual, expected);
                    assert_eq!(called, (state == 0 && issue, state == 1 && !issue));
                }
            }
        }
    }
    assert_eq!(sated_rule(0, true, || Err(7), || panic!()), Err(7));
    assert_eq!(sated_rule(1, false, || panic!(), || Err(8)), Err(8));
}
"""
    target = folder / "deferred"
    (folder / "deferred.rs").write_text(code + harness)
    subprocess.run(["rustc", "--edition=2021", "-O", folder / "deferred.rs", "-o", target], check=True)
    subprocess.run([target], check=True)
    return 2048


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        portable = ROOT / "examples/portable"
        deferred = check_deferred(work)
        maximum = 2**64-1
        reserve = check(portable/"inventory.sated", "reserve", product((0,1,5,12,maximum-1,maximum),repeat=2), [], work)
        voucher = check(portable/"voucher.sated", "transition", product(range(256), (False,True), (False,True), (False,True)),
                        [(256,0,0,0),(0,2,1,0)], work)
        path = work/"nested.sated"
        path.write_text("fn inc(x:u8)->u8 {x+1}\nfn sum(a:u8,b:u8)->u8 {a+b}\n"
                        "fn choose(a:u64,b:u8)->bool {a==0u64 || sum(inc(a.u8),inc(b))>0}")
        nested = check(path,"choose",product((0,1,2,254,255,256,maximum),(0,1,254,255)),[],work)
        path.write_text("fn select(flag:bool,s:u8)->u16 "
                        "requires (flag && s==17) || (!flag && s==250); "
                        "{ if flag { 511u16 } else { 2u16 } }")
        selected = check(path,"select",product((False,True),range(256)),[],work)
        # Reversed selector order and a nonzero high-bit prefix exercise the XOR guard.
        path.write_text("fn step(flag:bool,s:u8)->u8 "
                        "requires if flag { s==42 } else { s==43 }; { s+1 }")
        adjacent = check(path, "step", product((False, True), range(256)), [], work)
        path.write_text("fn broken(s:u8)->u8 requires s<=2; { 255 + s }")
        faults = check(path,"broken",((i,) for i in range(256)),[],work)
        print(json.dumps({"deferred_role_cases":deferred,"reserve":reserve,"voucher":voucher,"nested_calls_and_checked_arithmetic":nested,
                          "adjacent_successors":adjacent,"nonadjacent_finite_cases":selected,"checked_overflow_fallback":faults}))
