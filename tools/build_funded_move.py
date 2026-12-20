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


def emit(source=SOURCE):
    return subprocess.check_output([sys.executable, "-m", "sated", "emit-move", source, "approve", "--stateful"],
                                   cwd=ROOT, text=True)


def package(dest, framework, address, policy, *, host=HOST):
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
        if template.count("    // POLICY") != 1:
            raise ValueError("expected one policy insertion point")
        (work / "sources/two_approvals.move").write_text(template.replace("    // POLICY", policy.rstrip()))
        work.rename(dest)
