"""Benchmark command: measure size, speed and complexity metrics and compare with a baseline.

Usage: uv run python scripts/bench.py [--save-baseline] [--only GROUP]...
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import json
import re
import statistics
import subprocess
import sys
import tempfile
import time
import tomllib
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "bench"
BRANCHES = (
    ast.If,
    ast.For,
    ast.While,
    ast.Try,
    ast.ExceptHandler,
    ast.BoolOp,
    ast.IfExp,
    ast.comprehension,
    ast.match_case,
)


def note(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def measure(name: str, unit: str, fn: Callable[[], float], n: int) -> dict:
    note(f"  {name} (n={n})")
    fn()
    values = [fn() for _ in range(n)]
    q = statistics.quantiles(values, n=4, method="inclusive") if n > 1 else [0, 0, 0]
    return {"median": statistics.median(values), "spread": q[2] - q[0], "unit": unit, "n": n}


def once(value: float, unit: str = "count") -> dict:
    return {"median": value, "spread": 0, "unit": unit, "n": 1}


def timed(cmd: list[str]) -> Callable[[], float]:
    def fn() -> float:
        t = time.perf_counter()
        subprocess.run(cmd, check=True, capture_output=True, cwd=ROOT)
        return time.perf_counter() - t

    return fn


def timed_ms(cmd: list[str]) -> Callable[[], float]:
    return lambda: timed(cmd)() * 1000


def py_files(folder: str) -> list[Path]:
    return sorted((ROOT / folder).rglob("*.py"))


def code_stats(prefix: str, folder: str) -> dict[str, dict]:
    files = py_files(folder)
    sloc = statements = branches = 0
    for path in files:
        text = path.read_text(encoding="utf-8")
        sloc += sum(1 for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#"))
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, BRANCHES):
                branches += 1
            if isinstance(node, ast.stmt):
                is_doc = (
                    isinstance(node, ast.Expr)
                    and isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str)
                )
                statements += not is_doc
    values = {"files": len(files), "sloc": sloc, "statements": statements, "branches": branches}
    return {f"{prefix}_{k}": once(v) for k, v in values.items()}


def complexity() -> dict[str, dict]:
    metrics = code_stats("src", "src/mvw") | code_stats("tests", "tests")
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    metrics["deps_runtime"] = once(len(project["project"]["dependencies"]))
    metrics["deps_dev"] = once(len(project["dependency-groups"]["dev"]))
    lock = (ROOT / "uv.lock").read_text(encoding="utf-8")
    metrics["deps_locked"] = once(len(re.findall(r"^\[\[package\]\]", lock, re.M)))
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.splitlines()
    lines = 0
    for name in tracked:
        if name == "uv.lock":
            continue
        with contextlib.suppress(UnicodeDecodeError, OSError):
            lines += len((ROOT / name).read_text(encoding="utf-8").splitlines())
    metrics["repo_files"] = once(len(tracked))
    metrics["repo_lines"] = once(lines)
    return metrics


def import_cli_ms() -> float:
    cmd = [sys.executable, "-X", "importtime", "-c", "import mvw.cli"]
    err = subprocess.run(cmd, check=True, capture_output=True, text=True).stderr
    for line in err.splitlines():
        parts = line.split("|")
        if len(parts) == 3 and parts[2].strip() == "mvw.cli":
            return int(parts[1]) / 1000
    raise RuntimeError("mvw.cli not found in importtime output")


def startup() -> dict[str, dict]:
    script = str(Path(sys.executable).parent / "mvw")
    return {
        "startup_help_ms": measure("startup_help_ms", "ms", timed_ms([script, "--help"]), 15),
        "startup_version_ms": measure(
            "startup_version_ms", "ms", timed_ms([script, "--version"]), 15
        ),
        "import_cli_ms": measure("import_cli_ms", "ms", import_cli_ms, 10),
    }


def suite() -> dict[str, dict]:
    cmd = [sys.executable, "-m", "pytest", "-q"]

    def fn() -> float:
        t = time.perf_counter()
        done = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
        if done.returncode:
            note(done.stdout[-2000:])
            sys.exit(1)
        return time.perf_counter() - t

    return {"test_suite_s": measure("test_suite_s", "s", fn, 3)}


def build() -> dict[str, dict]:
    with tempfile.TemporaryDirectory() as tmp:
        seconds = measure("build_s", "s", timed(["uv", "build", "-o", tmp]), 3)
        wheel = next(Path(tmp).glob("*.whl")).stat().st_size
        sdist = next(Path(tmp).glob("*.tar.gz")).stat().st_size
    return {
        "build_s": seconds,
        "wheel_bytes": once(wheel, "bytes"),
        "sdist_bytes": once(sdist, "bytes"),
    }


def workload() -> dict[str, dict]:
    sys.path.insert(0, str(Path(__file__).parent))
    import bench_workload

    return bench_workload.run()


GROUPS: dict[str, Callable[[], dict[str, dict]]] = {
    "complexity": complexity,
    "startup": startup,
    "suite": suite,
    "build": build,
    "workload": workload,
}


def table(metrics: dict[str, dict], baseline: dict[str, dict]) -> None:
    for name, cur in metrics.items():
        base = baseline.get(name)
        if base is None:
            print(f"{name:24} {'-':>12} {cur['median']:>12.2f} {'new':>8}")
            continue
        diff = cur["median"] - base["median"]
        pct = diff / base["median"] * 100 if base["median"] else 0.0
        if abs(diff) <= max(cur["spread"], base["spread"]):
            verdict = "noise"
        else:
            verdict = "better" if diff < 0 else "worse"
        row = f"{name:24} {base['median']:>12.2f} {cur['median']:>12.2f} {pct:>+7.1f}% {verdict}"
        print(row)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save-baseline", action="store_true")
    parser.add_argument("--only", action="append", choices=list(GROUPS), default=[])
    args = parser.parse_args()

    metrics: dict[str, dict] = {}
    for name in args.only or GROUPS:
        note(f"group {name}")
        metrics |= GROUPS[name]()
    if args.only:
        for name, m in sorted(metrics.items()):
            print(f"{name:24} {m['median']:>12.2f} {m['unit']:>6} (spread {m['spread']:.2f})")
        return 0

    run = {
        "schema": 1,
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "metrics": metrics,
    }
    BENCH.mkdir(exist_ok=True)
    text = json.dumps(run, indent=2, sort_keys=True) + "\n"
    (BENCH / "latest.json").write_text(text, encoding="utf-8")
    baseline_path = BENCH / "baseline.json"
    if args.save_baseline:
        baseline_path.write_text(text, encoding="utf-8")
        note(f"saved {baseline_path}")
        return 0
    if not baseline_path.exists():
        note("no baseline: run with --save-baseline")
        return 2
    table(dict(sorted(metrics.items())), json.loads(baseline_path.read_text())["metrics"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
