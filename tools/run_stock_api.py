"""Build and benchmark all three stock API variants against an empty PostgreSQL database."""

import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import unquote, urlsplit

from check_stock_api import server

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "examples/stock-api"
FIXTURES = ROOT / "tests/stock-api"


def run(*args):
    subprocess.run(list(map(str, args)), cwd=ROOT, check=True)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(target, *features):
    run(
        "cargo",
        "build",
        "--release",
        "--locked",
        "--manifest-path",
        APP / "Cargo.toml",
        "--target-dir",
        target,
        *features,
    )
    return target / "release/sated-stock-api"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    if not os.environ.get("DATABASE_URL"):
        parser.error("set DATABASE_URL to an empty local PostgreSQL database")
    # All processes, including the independent psql state checks, use the same database.
    address = urlsplit(os.environ["DATABASE_URL"])
    if (
        address.scheme not in {"postgres", "postgresql"}
        or not address.hostname
        or not address.path[1:]
        or address.query
        or address.fragment
    ):
        parser.error(
            "use a TCP PostgreSQL URL with a database name and no query or fragment"
        )
    os.environ.update(
        PGHOST=address.hostname,
        PGPORT=str(address.port or 5432),
        PGDATABASE=unquote(address.path[1:]),
    )
    if address.username is not None:
        os.environ["PGUSER"] = unquote(address.username)
    if address.password is not None:
        os.environ["PGPASSWORD"] = unquote(address.password)
    os.environ["PYTHON"] = sys.executable
    run("psql", "-X", "-v", "ON_ERROR_STOP=1", "-f", APP / "schema.sql")
    target = Path(os.environ.get("CARGO_TARGET_DIR", APP / "target")).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        test_binary = shutil.copy(
            build(target, "--features", "fault-injection"), Path(tmp) / "stock-test"
        )
        run(
            sys.executable,
            "tools/check_stock_api.py",
            "--binary",
            test_binary,
            "--output",
            output / "correctness.json",
        )
    binary = build(target)
    with ExitStack() as services:
        urls = []
        for mode in ["sated", "rust", "sql"]:
            _, port = services.enter_context(server(binary, mode))
            urls.extend(["--" + mode, f"http://127.0.0.1:{port}"])
        run(
            sys.executable,
            "tools/benchmark_stock.py",
            "--profile",
            FIXTURES / "load.json",
            *urls,
            "--output",
            output / "load",
        )
    run(sys.executable, "tools/audit_stock_results.py", output / "load")
    run(
        sys.executable,
        "tools/benchmark_stock_wire.py",
        "--profile",
        FIXTURES / "load.json",
        "--wire-profile",
        FIXTURES / "wire.json",
        "--output",
        output / "wire",
    )
    for name in ["scenarios.json", "load.json", "wire.json"]:
        shutil.copy(FIXTURES / name, output / name)
    metadata = {
        "git_revision": (
            subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
            ).strip()
            if (ROOT / ".git").exists()
            else None
        ),
        "github_run_id": os.getenv("GITHUB_RUN_ID"),
        "rustc": subprocess.check_output(["rustc", "-Vv"], text=True).strip(),
        "cargo_lock_sha256": digest(APP / "Cargo.lock"),
        "api_binary_sha256": digest(binary),
        "schema_sha256": digest(APP / "schema.sql"),
        "scenarios_sha256": digest(FIXTURES / "scenarios.json"),
        "profile_sha256": digest(FIXTURES / "load.json"),
        "host": platform.platform(),
        "machine": platform.machine(),
        "logical_cpus_available": (
            len(os.sched_getaffinity(0))
            if hasattr(os, "sched_getaffinity")
            else os.cpu_count()
        ),
        "cpu_model": next(
            (
                line.split(":", 1)[1].strip()
                for line in Path("/proc/cpuinfo").read_text().splitlines()
                if line.startswith("model name")
            ),
            None,
        ),
        "database_pool_per_variant": 8,
        "tokio_workers": 2,
    }
    (output / "environment.json").write_text(json.dumps(metadata, indent=2) + "\n")
    print("Stock API evidence:", output)


if __name__ == "__main__":
    main()
