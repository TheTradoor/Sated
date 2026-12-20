"""Materialize the funded APT release as a buildable Move package."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "examples/portable/release.sated"
HOST = ROOT / "examples/aptos/release.move.in"
HANDWRITTEN = ROOT / "tests/move/funded_handwritten.move.inc"
sys.path.insert(0, str(ROOT))
from sated.finite import sparse_cases, two_flag_set
from sated.modules import load_project
from sated.move import move_kernel
from sated.portable_ir import lower_entry

DEFAULT_TRANSITION = """        let who = signer::address_of(caller);
        let next = sated_rule(escrow.state, who == escrow.first, who == escrow.second);"""


def funded_policy(program):
    """Specialize only the complete four-row set relation in this distinct-address adapter."""
    fn = program.functions[program.entry]
    roles = two_flag_set(sparse_cases(program) or {}, fn.parameters, fn.returns)
    if roles != (0, 1, 2):
        return move_kernel(program), DEFAULT_TRANSITION
    # open() rejects coincident approvers, and neither address can change after opening.
    # A first approval only records a role. A final approval falls through to the host payout.
    ingress = """        let state = escrow.state;
        if (state == 0) {
            let who = signer::address_of(caller);
            if (who == escrow.first) { escrow.state = 1 }
            else { assert!(who == escrow.second, E_APPROVAL); escrow.state = 2 };
            return
        };
        let expected = if (state == 1) { escrow.second } else { assert!(state == 2, E_APPROVAL); escrow.first };
        assert!(signer::address_of(caller) == expected, E_APPROVAL);
        let next = 3;"""
    return "", ingress


def load_funded_policy(source=SOURCE):
    functions = load_project(source)
    return funded_policy(lower_entry(functions, functions["approve"]))


def emit(source=SOURCE):
    return subprocess.check_output([sys.executable, "-m", "sated", "emit-move", source, "approve", "--stateful"],
                                   cwd=ROOT, text=True)


def package(dest, framework, address, policy, *, host=HOST, transition=DEFAULT_TRANSITION):
    if not re.fullmatch(r"0x[0-9a-fA-F]{1,64}", address) or int(address, 16) == 0:
        raise ValueError("expected a nonzero Aptos publisher address")
    framework = framework.resolve()
    if not (framework / "aptos-framework/Move.toml").is_file():
        raise ValueError("expected an aptos-framework checkout containing aptos-framework/Move.toml")
    if dest.exists() or dest.is_symlink():
        raise ValueError(f"output already exists: {dest}")
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        work = Path(tmp) / "package"
        (work / "sources").mkdir(parents=True)
        (work / "framework").symlink_to(framework, target_is_directory=True)
        (work / "Move.toml").write_text(
            '[package]\nname = "FundedRelease"\nversion = "1.0.0"\nupgrade_policy = "immutable"\n'
            f'[addresses]\nrelease_addr = "{address}"\n'
            '[dependencies]\nAptosFramework = { local = "framework/aptos-framework" }\n')
        template = host.read_text()
        if policy is None:
            if "// POLICY" in template or "// TRANSITION" in template:
                raise ValueError("standalone Move package still requires a policy")
            source = template
        else:
            if template.count("    // POLICY") != 1 or template.count("        // TRANSITION") != 1:
                raise ValueError("expected one policy definition and one call site")
            source = template.replace("    // POLICY", policy.rstrip()).replace("        // TRANSITION", transition)
        (work / "sources/two_approvals.move").write_text(source)
        work.rename(dest)
