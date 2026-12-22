"""Build a deterministic source kit and check its extracted contents before delivery."""
import argparse
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZIP_STORED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sated import __version__  # noqa: E402
from sated.project_init import STARTER_PATHS  # noqa: E402


def capture(command, cwd, expected=0, *, env_overrides=None):
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("PYTHONPATH", None)
    if env_overrides:
        env.update(env_overrides)
    result = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True)
    if result.returncode != expected:
        raise RuntimeError(f"{command[0]} returned {result.returncode}, expected {expected}\n"
                           + result.stdout + result.stderr)
    return result


def source_files():
    paths = [ROOT / "README.md", ROOT / "lean-toolchain", ROOT / "pyproject.toml",
             ROOT / ".gitignore", ROOT / ".github/workflows/conformance.yml"]
    paths.extend(ROOT / name for name in (
        "editors/nvim/plugin/sated.lua", "tests/editor_neovim.lua", "tests/editor_clangd.lua",
        ".github/workflows/stock-api.yml", "examples/stock-api/Cargo.toml",
        "examples/stock-api/Cargo.lock", "examples/stock-api/build.rs",
        "examples/stock-api/src/main.rs", "examples/stock-api/schema.sql",
        "tests/stock-api/scenarios.json", "tests/stock-api/load.json",
        "tests/stock-api/wire.json", "tests/stock-api/requirements.txt",
    ))
    paths.extend(ROOT / "sated" / "starter" / Path(name).name for name in STARTER_PATHS)
    for folder, extension in (("sated", "*.py"), ("tools", "*.py"), ("tests", "*.py"),
                              ("tests", "*.satedtest"), ("tests", "*.rs"), ("tests", "*.ts"), ("tests", "*.csv"), ("tools", "*.sh"), ("tests", "Cargo.toml"), ("tests", "Cargo.lock"),
                              ("examples/aptos", "*.move.in"), ("tests/funded", "*.json"), ("tests/funded", "*.sha256"),
                              ("tests/cosmwasm", "baseline-*.json"), ("tests/move", "*.move*"), ("tests/move", "*.sated"), ("tests", "*.huff"), ("tests", "*.yul"), ("tests", "*.sol"), ("tests", "*.vy"), ("docs", "*.md"), ("docs", "*.csv"), ("examples", "*.sated"),
                              ("examples", "*.satedtest"), ("examples", "*.c"), ("examples", "*.yul"), ("formal", "*.lean"), ("formal", "*.sated")):
        paths.extend(p for p in (ROOT / folder).rglob(extension) if "target" not in p.relative_to(ROOT).parts)
    return {p.relative_to(ROOT).as_posix(): p.read_bytes() for p in sorted(paths)}


def write_archive(destination, files):
    with ZipFile(destination, "w", compression=ZIP_STORED) as archive:
        for name, data in sorted(files.items()):
            info = ZipInfo(name, date_time=(2000, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)


def portable_cli(snapshot):
    files = {name: data for name, data in snapshot.items() if name.startswith("sated/")}
    files["__main__.py"] = b"from sated.__main__ import main\nraise SystemExit(main())\n"
    output = BytesIO()
    output.write(b"#!/usr/bin/env python3\n")
    write_archive(output, files)
    return output.getvalue()


def check_packaged_tests(cli, extracted, workspace):
    tests = extracted / "tests"
    summary = "4 passed, 0 failed, 4 cases run"
    good = capture(cli + ["test", tests], workspace)
    if good.stderr or good.stdout.splitlines()[-1:] != [summary]:
        raise RuntimeError(f"unexpected packaged test summary: {good.stdout}{good.stderr}")

    # Change one known expectation in an isolated copy. Keep the extracted ZIP intact.
    fixture = tests / "attendance.satedtest"
    control = workspace / fixture.name
    data = [json.loads(line) for line in fixture.read_text(encoding="utf-8").splitlines()]
    data[0]["source"] = str((fixture.parent / data[0]["source"]).resolve())
    row = next(case for case in data[1:] if case["name"] == "three attendance rows")
    row["expect"]["total"] = 641
    control.write_text("\n".join(json.dumps(obj) for obj in data), encoding="utf-8")
    bad = capture(cli + ["test", control], workspace, expected=1)
    for detail in (f"{control}:3: three attendance rows",
                   'interpreter: expected stdout {"rows":3,"total":641}',
                   'native: expected stdout {"rows":3,"total":641}'):
        if detail not in bad.stderr:
            raise RuntimeError(f"missing negative-control diagnostic: {detail}\n{bad.stderr}")
    if (bad.stderr.count('actual stdout   {"rows":3,"total":640}') != 2 or
            bad.stdout.splitlines()[-1:] != ["3 passed, 1 failed, 4 cases run"]):
        raise RuntimeError("incorrect negative-control results: " + bad.stdout + bad.stderr)
    return {"cases": 4, "backends": ["interpreter", "native"], "negative_control":
            {"case": row["name"], "line": 3, "expected_total": 641, "actual_total": 640, "exit": 1}}


def check_packaged_init(extracted, workspace):
    home = workspace / "first project workspace"
    home.mkdir()
    shutil.copyfile(extracted / "sated.pyz", home / "sated.pyz")
    project = home / "hello sated"
    # Invoke the downloaded layout from outside the checkout, exactly as in the quickstart.
    python = [sys.executable, "-I"]
    create = python + ["sated.pyz", "init", project.name]
    cli = python + ["../sated.pyz"]
    no_cc = {"PATH": str(home / "empty-bin")}
    (home / "empty-bin").mkdir()
    capture(create, home, env_overrides=no_cc)
    expected_files = {"README.md", "src/main.sated", "tests/main.satedtest"}

    def snapshot():
        return {p.relative_to(project).as_posix(): p.read_bytes() for p in project.rglob("*")
                if p.is_file()}

    if set(snapshot()) != expected_files:
        raise RuntimeError("sated init produced an unexpected project layout")
    result = capture(cli + ["run", "src/main.sated", "double", "21"], project, env_overrides=no_cc)
    if result.stdout != "42\n" or result.stderr:
        raise RuntimeError("the starter did not return 42 for double 21")
    missing = capture(cli + ["test"], project, expected=2, env_overrides=no_cc)
    if "C99 compiler named cc on PATH" not in missing.stderr:
        raise RuntimeError("starter is missing the compiler setup diagnostic")

    def test_starter():
        result = capture(cli + ["test"], project)
        if result.stderr or result.stdout.splitlines()[-1:] != ["3 passed, 0 failed, 3 cases run"]:
            raise RuntimeError("unexpected starter test result: " + result.stdout + result.stderr)
        return result.stdout.splitlines()[-1]

    summary = test_starter()
    suite = project / "tests/main.satedtest"
    original = suite.read_bytes()
    old = b'"expect":42}'
    if original.count(old) != 1:
        raise RuntimeError("the starter must have one double-21 expectation")
    suite.write_bytes(original.replace(old, b'"expect":43}'))
    bad = capture(cli + ["test"], project, expected=1)
    if (bad.stdout.splitlines()[-1:] != ["2 passed, 1 failed, 3 cases run"] or
            "tests/main.satedtest:3: double twenty-one" not in bad.stderr or
            "interpreter: expected stdout 43" not in bad.stderr or
            "native: expected stdout 43" not in bad.stderr or bad.stderr.count("actual stdout   42") != 2):
        raise RuntimeError("wrong starter mismatch diagnostic: " + bad.stdout + bad.stderr)

    # Keep the changed expectation and edit the other two files as a developer would.
    for name in ("README.md", "src/main.sated"):
        with (project / name).open("ab") as edited:
            edited.write(b"\n// edited locally\n")
    before = snapshot()
    refused = capture(create, home, expected=2)
    if "not empty" not in refused.stderr or snapshot() != before:
        raise RuntimeError("reinitializing the starter failed to preserve developer files")
    suite.write_bytes(original)
    test_starter()
    return {"double_21": 42, "test_summary": summary, "wrong_expectation_exit": bad.returncode,
            "reinit_exit": refused.returncode, "edits_preserved": True,
            "missing_cc_test_exit": missing.returncode}


def evaluate(extracted, workspace):
    compiler = shutil.which("cc")
    if not compiler:
        raise RuntimeError("the release gate needs cc on PATH")
    cli = [sys.executable, "-I", str(extracted / "sated.pyz")]
    installed = workspace / "bin" / "sated"
    installed.parent.mkdir()
    shutil.copyfile(extracted / "sated.pyz", installed)
    installed.chmod(0o755)
    env = {"PATH": os.pathsep.join((str(installed.parent), str(Path(sys.executable).parent), os.environ["PATH"]))}
    if capture(["sated", "--version"], workspace, env_overrides=env).stdout.strip() != f"Sated {__version__}":
        raise RuntimeError("installed sated launcher reported the wrong version")
    starter = check_packaged_init(extracted, workspace)
    runner = check_packaged_tests(cli, extracted, workspace)
    industry = capture(cli + ["test", extracted / "examples/industry"], workspace)
    if industry.stderr or industry.stdout.splitlines()[-1:] != ["17 passed, 0 failed, 17 cases run"]:
        raise RuntimeError("unexpected industry suite result: " + industry.stdout + industry.stderr)
    tests = json.loads(capture([sys.executable, "tools/test_gate.py"], extracted).stdout)
    formal = json.loads(capture([sys.executable, "tools/check_formal.py", "--json"], extracted).stdout)
    schedule = str(extracted / "examples/schedule.sated")
    checks = []
    def check(args, expected, substring):
        proc = capture([sys.executable, "-m", "sated", *args], extracted, expected)
        message = (proc.stderr if expected else proc.stdout).strip()
        if substring not in message:
            raise RuntimeError(f"{args} did not produce {substring!r}: {message}")
        checks.append({"args": args, "exit": expected, "output": message})

    check(["check", "examples/vault.sated"], 0, "1 function(s)")
    check(["run", "examples/vault.sated", "withdraw", "100", "40"], 0, "60")
    check(["verify", "examples/vault.sated"], 0, "32640 admitted, 32896 excluded, 65536 total")
    check(["verify", "examples/booking.sated"], 0, "511 admitted, 1 excluded, 512 total")
    check(["verify", "examples/sensor.sated"], 0, "PASS bucket_by_remainder")
    check(["compare", "examples/sensor.sated", "bucket", "bucket_by_remainder"], 0, "256 admitted")
    check(["verify", "examples/failures/off_by_one.sated"], 1, "withdraw(balance=1, amount=1)")
    check(["verify", "examples/failures/empty_domain.sated"], 1, "VACUOUS")
    check(["compare", "examples/failures/threshold.sated", "intended", "candidate"], 1,
          "MISMATCH (80): intended=true, candidate=false")
    check(["verify", "examples/vault.sated", "--max-cases", "128"], 3, "INCONCLUSIVE")
    check(["verify", "examples/schedule.sated"], 0, "256 admitted, 0 excluded, 256 total")
    for args, expected in [(["--version"], f"Sated {__version__}"),
                           (["run", schedule, "workdays", "14"], "10"),
                           (["verify", schedule], "PASS workdays: 256 admitted, 0 excluded, 256 total")]:
        if capture(cli + args, workspace).stdout.strip() != expected:
            raise RuntimeError(f"portable CLI produced unexpected output for {args}")
    liquidity = extracted / "examples/solana/liquidity_proof.sated"
    rounded = capture(cli + ["prove", liquidity, "muldiv_up", "--witness", "5", "7", "3"], workspace)
    if not rounded.stdout.startswith("PROVED muldiv_up:"):
        raise RuntimeError(f"packaged muldiv proof failed: {rounded.stdout}")
    voucher = str(extracted / "examples/portable/voucher.sated")
    rule = capture(cli + ["prove", voucher, "transition", "--witness", "0", "true", "true", "false"], workspace)
    if not rule.stdout.startswith("PROVED transition:"):
        raise RuntimeError(f"packaged voucher proof failed: {rule.stdout}")
    inventory = str(extracted / "examples/portable/inventory.sated")
    reserve = cli + ["run", inventory, "reserve"]
    good = capture(reserve + ["12", "5", "--engine", "ir"], workspace)
    bad = capture(reserve + ["5", "12", "--engine", "ir"], workspace, expected=1)
    if good.stdout != "7\n" or good.stderr or bad.stdout or "precondition failed in reserve" not in bad.stderr:
        raise RuntimeError("packaged IR reservation did not return 7 or reject an overbooking")
    proved = capture(cli + ["prove", inventory, "reserve", "--witness", "12", "5"], workspace)
    if not proved.stdout.startswith("PROVED reserve:"):
        raise RuntimeError(f"packaged reservation proof failed: {proved.stdout}")
    shipping = str(extracted / "examples/shipping.sated")
    proof = capture(cli + ["prove", shipping, "after_shipment", "--witness", "120", "35"], workspace)
    if proof.stderr or "4,294,967,296 typed inputs" not in proof.stdout:
        raise RuntimeError("portable CLI did not prove the shipping contract: " + proof.stdout + proof.stderr)
    booking = str(extracted / "examples/booking.sated")
    booking_proof = capture(cli + ["prove", booking, "cancel", "--witness", "254", "true"], workspace)
    if booking_proof.stderr or "512 typed inputs" not in booking_proof.stdout:
        raise RuntimeError("portable CLI did not prove the booking contract: " + booking_proof.stdout)
    broken = str(extracted / "examples/failures/unguarded_cancel.sated")
    failure = capture(cli + ["prove", broken, "cancel", "--witness", "255", "true"], workspace, expected=1)
    if "COUNTEREXAMPLE cancel(255, true): precondition failed in return_seat" not in failure.stderr:
        raise RuntimeError("portable CLI missed the broken booking precondition: " + failure.stderr)
    def packaged_proofs(cases):
        checks = []
        for path, entry, args, expected, message in cases:
            result = capture(cli + ["prove", extracted / "examples" / path, entry, "--witness", *args],
                             workspace, expected=expected)
            output = (result.stderr if expected else result.stdout).strip()
            if message not in output:
                raise RuntimeError(f"unexpected packaged proof result for {path} {entry}: {output}")
            checks.append({"example": path, "entry": entry, "exit": expected, "output": output})
        return checks

    stock_checks = packaged_proofs([
        ("industry/stock.sated", "reserve", ["4", "4"], 0, "4,294,967,296 typed inputs"),
        ("industry/stock.sated", "backorder", ["4", "6"], 0, "4,294,967,296 typed inputs"),
        ("failures/reservation_boundary.sated", "reserve", ["4", "4"], 1, 'result={"err":0}'),
        ("failures/inactive_reservation.sated", "remaining", ["4", "6"], 1, "inactive variant alternative ok"),
    ])
    text_checks = packaged_proofs([
        ("industry/inspection.sated", "inspect", ["100", "110", "90"], 0, "281,474,976,710,656 typed inputs"),
        ("industry/label.sated", "check_label", ["Paket 📦"], 0, "65,535 UTF-8 bytes"),
        ("failures/label_width.sated", "fits", ["ééé"], 1, 'COUNTEREXAMPLE fits("ééé")'),
    ])
    record_checks = packaged_proofs([
        ("report.sated", "read_row", ["José,260", "7"], 0, "PROVED read_row"),
        ("failures/wrong_error_row.sated", "check_count", ["65536", "42"], 1,
         'result={"err":{"row":1,"field":"count","code":"invalid_u16"}}'),
    ])
    attendance = str(extracted / "examples/attendance.sated")
    for entry, arguments, expected_code, expected_text in [
            ("total_attendance", ["[200,180,260]"], 0, "640"),
            ("total_attendance", ["[]"], 0, "0"),
            ("total_attendance", ["[65535,0]"], 0, "65535"),
            ("total_attendance", ["[65535,1]"], 1, "u16 overflow"),
            ("attendance_at", ["[200,180,260]", "3"], 1, "list index out of bounds")]:
        check(["run", "examples/attendance.sated", entry, *arguments], expected_code, expected_text)
        native = workspace / entry
        if not native.exists():
            capture(cli + ["build", attendance, entry, "-o", str(native)], workspace)
        for command in (cli + ["run", attendance, entry], [native]):
            proc = capture(command + arguments, workspace, expected_code)
            if expected_code == 0 and proc.stdout.strip() != expected_text:
                raise RuntimeError(f"incorrect {entry} value for {arguments}")
            if expected_code and expected_text not in proc.stderr:
                raise RuntimeError(f"incorrect {entry} fault for {arguments}")
    row_source = str(extracted / "examples/report.sated")
    row_binary = workspace / "read-row"
    capture(cli + ["build", row_source, "read_row", "-o", row_binary], workspace)
    for args, expected in [
            (["check", row_source], "function(s) type-checked"),
            (["verify", row_source, "sample_count"], "PASS sample_count"),
            (["compare", row_source, "sample_count", "expected_count"], "MATCH"),
            (["emit-c", row_source, "read_row"], "int main(")]:
        if expected not in capture(cli + args, workspace).stdout:
            raise RuntimeError(f"unexpected portable module result for {args[0]}")
    row_smoke = []
    for line, expected in [
            ("José,260", '{"ok":{"name":"José","count":260}}'),
            ("José,65536", '{"err":{"row":7,"field":"count","code":"invalid_u16"}}')]:
        for command in (cli + ["run", row_source, "read_row"], [row_binary]):
            result = capture(command + [line, "7"], workspace)
            if result.stdout != expected + "\n" or result.stderr:
                raise RuntimeError(f"incorrect portable or native result for {line!r}")
        row_smoke.append({"line": line, "row": 7, "output": json.loads(expected)})
    file_app = extracted / "examples/attendance_file.sated"
    file_bin = workspace / "attendance-stream"
    capture(cli + ["build", file_app, "attendance", "-o", file_bin], workspace)
    data = workspace / "attendance.txt"
    report = workspace / "summary.json"
    for cmd in (cli + ["process", file_app, "attendance"], [file_bin]):
        data.write_bytes("José,260\nAyu,180\nBima,200\n".encode())
        result = capture(cmd + [data, "--output", report], workspace)
        expected = b'{"rows":3,"total":640}\n'
        if result.stdout or result.stderr or report.read_bytes() != expected:
            raise RuntimeError("portable stream produced an incorrect report")
        data.write_bytes(b"A,65535\nB,1")
        failed = capture(cmd + [data, "--output", report], workspace, expected=1)
        if (report.read_bytes() != expected or failed.stdout or
                failed.stderr != '{"err":{"row":2,"field":"total","code":"total_overflow"}}\n'):
            raise RuntimeError("failed stream changed the report or returned the wrong error")
    native_schedule = workspace / "workdays"
    capture(cli + ["build", schedule, "workdays", "-o", str(native_schedule)], workspace)
    if capture([native_schedule, "255"], workspace).stdout != "183\n":
        raise RuntimeError("workdays compiled from portable CLI returned the wrong result")
    binary = workspace / "withdraw"
    capture([sys.executable, "-m", "sated", "build", "examples/vault.sated", "withdraw", "-o", binary],
            extracted)
    result = capture([binary, "100", "40"], extracted)
    if result.stdout != "60\n":
        raise RuntimeError("native executable returned the wrong balance")
    return {"environment": {"system": platform.system(), "architecture": platform.machine(),
                            "python": platform.python_version(),
                            "cc": capture([compiler, "--version"], extracted).stdout.splitlines()[0]},
            "record_proofs": record_checks, "text_proofs": text_checks, "stock_proofs": stock_checks, "booking_proof": booking_proof.stdout.strip(), "scalar_proof": proof.stdout.strip(), "tests": tests, "project_init": starter, "test_runner": runner, "industry_tests": industry.stdout.splitlines()[-1], "formal": formal, "cli_checks": checks, "attendance_row_smoke": row_smoke,
            "native_smoke": {"entry": "withdraw", "args": [100, 40], "output": "60", "exit": 0}}


def release(destination):
    destination.mkdir(parents=True, exist_ok=True)
    stem = f"Sated-{__version__}"
    snapshot = source_files()
    snapshot["sated.pyz"] = portable_cli(snapshot)
    with tempfile.TemporaryDirectory(prefix=".sated-candidate-", dir=destination) as temp:
        workspace = Path(temp).resolve()
        zip_path = workspace / f"{stem}.zip"
        write_archive(zip_path, {f"{stem}/{p}": b for p, b in snapshot.items()})
        with ZipFile(zip_path) as archive:
            if archive.testzip() is not None:
                raise RuntimeError("candidate ZIP failed CRC validation")
            archive.extractall(workspace / "unpacked")
        extracted = workspace / "unpacked" / stem
        actual = {p.relative_to(extracted).as_posix(): p.read_bytes()
                  for p in extracted.rglob("*") if p.is_file()}
        if actual != snapshot:
            raise RuntimeError("extracted contents differ from source snapshot")
        evidence = evaluate(extracted, workspace)
        report = {"version": __version__, "archive": zip_path.name,
                  "sha256": hashlib.sha256(zip_path.read_bytes()).hexdigest(),
                  "files": len(snapshot), **evidence}
        cli_path = workspace / f"{stem}.pyz"
        cli_path.write_bytes((extracted / "sated.pyz").read_bytes())
        report["portable_cli"] = {"name": cli_path.name, "sha256": hashlib.sha256(cli_path.read_bytes()).hexdigest(),
                                  "checks": ["installed sated command", "version", "run", "IR reservation and source proof", "verify", "prove shipping and booking contracts", "native build and run", "test and negative control", "init project and test"]}
        receipt = workspace / f"{stem}-checks.json"
        receipt.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        for artifact in (zip_path, cli_path, receipt):
            os.replace(artifact, destination / artifact.name)
        calls = sum(evidence["formal"][section]["three_way_calls"]
                    for section in ("comparison", "wide", "text", "modules", "files"))
        print(f"PASS: {evidence['tests']['run']} tests, {evidence['tests']['skipped']} skips. "
              f"{len(evidence['formal']['proof']['theorems'])} Lean theorems, "
              f"{calls:,} three-way calls. "
              f"{evidence['formal']['modules']['three_way_calls']} modular comparisons and {evidence['formal']['files']['three_way_calls']} stream comparisons. Packaged runner: 4 cases passed; 641 negative control exited 1. "
              f"Starter double 21 = {evidence['project_init']['double_21']}, {evidence['project_init']['test_summary']}. "
              f"Re-init preserved edits. Checked kit and receipt written to {destination}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    try:
        release(args.output_dir.resolve())
    except (OSError, RuntimeError) as error:
        sys.exit(str(error))
