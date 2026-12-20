"""Measure the two frozen developer tasks using source edits and executable controls."""
import argparse
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from build_funded_move import DEFAULT_TRANSITION, HANDWRITTEN, HOST, ROOT, SOURCE, emit, load_funded_policy, package
from compare_funded_cw import EXTRA_RUST_PORTS, FIXED, RUST_PORTS, TRANSFER_PORT
from compare_funded_move import load_protocol
from compare_move import local_cli

# Independent list of all admitted typed calls. Every omitted input must reject with code 1.
ADMITTED = {(0, True, False): 1, (0, False, True): 2, (1, False, True): 3, (2, True, False): 3}
INPUTS = tuple(product(range(256), (False, True), (False, True)))


def answer(args, restricted):
    return None if restricted and args == (0, False, True) else ADMITTED.get(args)


def insert_after(source, anchor, guard):
    if source.count(anchor) != 1:
        raise ValueError("expected one guard insertion point")
    return source.replace(anchor, anchor + "\n" + guard)


def count_lines(source):
    return sum(bool(line.strip()) and not line.lstrip().startswith("//") for line in source.splitlines())


def check_move(work, framework, policies, ingresses):
    pkg = work / "move"
    package(pkg, framework, "0xcafe", policies["sated_base"])
    src = pkg / "sources/two_approvals.move"
    src.unlink()
    tests = pkg / "tests"
    tests.mkdir()
    total = 0
    modules = {name: (policy, DEFAULT_TRANSITION) for name, policy in policies.items()}
    modules.update(ingresses)
    for name, (policy, transition) in modules.items():
        module = "release_addr::" + name
        host = HOST.read_text().replace("release_addr::two_approvals", module).replace("    // POLICY", policy)
        host = host.replace("        // TRANSITION", transition)
        wrapper = "    #[test_only]\n    public fun probe(s: u8, a: bool, b: bool): u8 { sated_rule(s,a,b) }\n"
        if name in ingresses:
            wrapper = """    #[test_only]
    struct Routing has drop { state: u8, first: address, second: address }
    #[test_only]
    fun route(caller: &signer, escrow: &mut Routing) {
""" + transition + """
        escrow.state = next;
    }
    #[test_only]
    public fun probe(s: u8, a: bool, b: bool): u8 {
        let escrow = Routing { state: s, first: @0x11, second: @0x22 };
        let address = if (a) { @0x11 } else if (b) { @0x22 } else { @0x33 };
        let actor = aptos_framework::account::create_signer_for_test(address);
        route(&actor, &mut escrow);
        escrow.state
    }
"""
        (pkg / "sources" / (name + ".move")).write_text(host.rstrip().removesuffix("}") + wrapper + "}\n")
        for chunk in range(8):
            lines = [f"#[test_only]\nmodule release_addr::{name}_cases_{chunk} {{", f"    use {module};"]
            for index in range(chunk * 128, (chunk + 1) * 128):
                args = INPUTS[index]
                if name in ingresses and args[1] and args[2]:
                    continue  # Distinct configured addresses cannot both equal one caller.
                total += 1
                expected = answer(args, name.endswith("_changed"))
                attr = "#[test]" if expected is not None else f"#[test, expected_failure(abort_code = 1, location = {module})]"
                call = f"{name}::probe({args[0]}, {str(args[1]).lower()}, {str(args[2]).lower()})"
                body = f"assert!({call} == {expected}, 99)" if expected is not None else f"let _ = {call};"
                lines += [f"    {attr}", f"    fun input_{index}() {{ {body} }}"]
            (tests / f"{name}_{chunk}.move").write_text("\n".join(lines + ["}"]) + "\n")
    proc = local_cli("move", "test", "--package-dir", pkg)
    if proc.returncode or f"Total tests: {total}; passed: {total}; failed: 0" not in proc.stdout:
        raise ValueError("Move typed decisions failed\n" + (proc.stderr + proc.stdout)[-6000:])


def check_rust(work, policies):
    source = []
    for name, code in policies.items():
        source.append(f"mod {name} {{\n{code}\n}}")
    source.append("fn main() {")
    for args in INPUTS:
        call = f"{args[0]}, {str(args[1]).lower()}, {str(args[2]).lower()}"
        for changed in (False, True):
            exp = answer(args, changed)
            result = "Err(1)" if exp is None else f"Ok({exp})"
            suite = "restricted" if changed else "original"
            source.append(f"    {suite}({call}, {result});")
    source.append("}")
    for suite, suffix in (("original", "_base"), ("restricted", "_changed")):
        source.append(f"fn {suite}(s:u8, a:bool, b:bool, expected:Result<u8,u8>) {{")
        for name in policies:
            if name.endswith(suffix):
                source.append(f'    assert_eq!({name}::sated_rule(s,a,b), expected, "{name} {{s}} {{a}} {{b}}");')
        source.append("}")
    runner = work / "controls.rs"
    runner.write_text("\n".join(source))
    subprocess.run(["rustc", "--edition=2021", runner, "-o", work / "controls"], check=True)
    subprocess.run([work / "controls"], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("framework", type=Path)
    opts = parser.parse_args()
    load_protocol()
    paths = {"sated": SOURCE, "move": HANDWRITTEN, **{k: FIXED / (k + ".rs") for k in (*RUST_PORTS, *EXTRA_RUST_PORTS, TRANSFER_PORT)}}
    move, rust, effort, ingresses = {}, {}, {}, {}
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for port, path in paths.items():
            base = path.read_text()
            if port == "sated":
                changed = insert_after(base, "    authorizes first != second;", "    requires state != 0 || first;")
            elif port == "move":
                changed = insert_after(base, base.splitlines()[0], "        assert!(state != 0 || first, E_APPROVAL);")
            else:
                changed = insert_after(base, base.splitlines()[0], "    if state == 0 && !first { return Err(1); }")
            effort[port] = {"policy_file": path.relative_to(ROOT).as_posix(), "base_policy_lines": count_lines(base),
                            "policy_files_edited": 1, "lines_added": count_lines(changed) - count_lines(base),
                            "lines_removed": 0, "adapter_edits": 0}
            for version, code in (("base", base), ("changed", changed)):
                name = port + "_" + version
                if port == "sated":
                    temp = work / (name + ".sated")
                    temp.write_text(code)
                    move[name] = emit(temp)
                    ingresses["address_" + version] = load_funded_policy(temp)
                    rust[name] = subprocess.check_output([sys.executable, "-m", "sated", "emit-rust", temp,
                                                          "approve", "--stateful"], cwd=ROOT, text=True)
                elif port == "move":
                    move[name] = code
                else:
                    rust[name] = code
        check_move(work, opts.framework, move, ingresses)
        check_rust(work, rust)
    print(json.dumps({"task": "first role must start", "typed_inputs_per_version": len(INPUTS),
                      "original_admitted": len(ADMITTED), "changed_admitted": len(ADMITTED) - 1,
                      "move_policy_decisions": len(INPUTS) * len(move),
                      "move_address_decisions": sum(not (a and b) for _, a, b in INPUTS) * len(ingresses),
                      "rust_policy_decisions": len(INPUTS) * len(rust),
                      "policy_edits": effort, "sated_port_policy_edits": 0,
                      "policy_files_for_change_on_aptos_and_cosmwasm": {"sated": 1, "handwritten_move_and_rust": 2},
                      "shared_adapters": {p.relative_to(ROOT).as_posix(): count_lines(p.read_text()) for p in
                                          (HOST, ROOT / "tests/cosmwasm/contract/examples/two_approvals.rs")}}, indent=2))


if __name__ == "__main__":
    main()
