"""Measure every test: outcome, duration and, optionally, what it executes.

Each test module runs in its own process, like the targeted CI does. With
``--coverage`` every executed line is attributed to the test that ran it;
import and class/module fixtures stay in a separate, unattributed context.
Files opened by a test are recorded too: a test that opens application source
is checking text, whatever its name says.

Raw results go to the ignored ``.ai/runtime/test_audit`` directory. ``coverage``
is a developer tool here, never an application dependency.
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / ".ai" / "runtime" / "test_audit"
FIXTURE = "(fixture)"
SOURCES = ("app", "local_dofus_data", "tools", "main.py", "launch.py")


class _Reads:
    """Repository files opened by the running test, imports excluded."""

    def __init__(self, root: Path) -> None:
        self.prefix = str(root) + os.sep
        self.current: set[str] = set()
        sys.addaudithook(self._hook)

    def _hook(self, event: str, args: tuple[Any, ...]) -> None:
        if event != "open" or not args or not isinstance(args[0], (str, bytes, os.PathLike)):
            return
        path = os.path.abspath(os.fsdecode(args[0]))
        if not path.startswith(self.prefix):
            return
        frame = sys._getframe(1)
        importer = frame.f_code.co_filename.startswith("<frozen importlib")
        if importer or frame.f_code.co_filename.endswith(("linecache.py", "tokenize.py")):
            return
        self.current.add(path[len(self.prefix):].replace(os.sep, "/"))


class _Result(unittest.TestResult):
    def __init__(self, coverage: Any, reads: _Reads) -> None:
        super().__init__()
        self.coverage = coverage
        self.reads = reads
        self.rows: dict[str, dict[str, Any]] = {}

    def startTest(self, test: unittest.TestCase) -> None:
        super().startTest(test)
        self.reads.current = set()
        os.environ["ATLAS_TEST_CONTEXT"] = test.id()
        if self.coverage:
            self.coverage.switch_context(test.id())
        self.rows[test.id()] = {"outcome": "ok", "started": time.perf_counter()}

    def stopTest(self, test: unittest.TestCase) -> None:
        row = self.rows[test.id()]
        row["seconds"] = round(time.perf_counter() - row.pop("started"), 4)
        row["reads"] = sorted(self.reads.current)
        os.environ["ATLAS_TEST_CONTEXT"] = FIXTURE
        if self.coverage:
            self.coverage.switch_context(FIXTURE)
        super().stopTest(test)

    def _mark(self, test: Any, outcome: str, detail: str) -> None:
        row = self.rows.setdefault(test.id(), {"seconds": 0.0, "reads": []})
        row["outcome"] = outcome
        row["detail"] = detail[-1500:]

    def addError(self, test: Any, err: Any) -> None:
        super().addError(test, err)
        self._mark(test, "error", self.errors[-1][1])

    def addFailure(self, test: Any, err: Any) -> None:
        super().addFailure(test, err)
        self._mark(test, "fail", self.failures[-1][1])

    def addSkip(self, test: Any, reason: str) -> None:
        super().addSkip(test, reason)
        self._mark(test, "skip", reason)

    def addExpectedFailure(self, test: Any, err: Any) -> None:
        super().addExpectedFailure(test, err)
        self._mark(test, "expected_failure", "")

    def addSubTest(self, test: Any, subtest: Any, err: Any) -> None:
        super().addSubTest(test, subtest, err)
        if err is not None:
            failed = issubclass(err[0], test.failureException)
            self._mark(test, "fail" if failed else "error", str(err[1]))


def _flatten(suite: Any) -> list[str]:
    if isinstance(suite, unittest.TestSuite):
        return [name for item in suite for name in _flatten(item)]
    return [suite.id()]


def _cover_subprocesses(output: Path, module: str) -> None:
    """Python processes started by a test report under that test's own context.

    Relies on the start-up hook installed with ``coverage``. A test that builds
    its child environment from scratch stays unmeasured there.
    """
    config = output / f"{module}.coveragerc"
    include = "".join(f"\n    {ROOT / name}" + ("" if name.endswith(".py") else "/*") for name in SOURCES)
    config.write_text(
        f"[run]\nparallel = true\ndata_file = {output / module}.sub\n"
        f"context = ${{ATLAS_TEST_CONTEXT}}\ninclude ={include}\n", encoding="utf-8")
    os.environ["ATLAS_TEST_CONTEXT"] = FIXTURE
    os.environ["COVERAGE_PROCESS_START"] = str(config)


def run_module(module: str, output: Path, *, with_coverage: bool) -> int:
    """Child process: run one module and write ``<module>.json``."""
    coverage = None
    if with_coverage:
        coverage_package = importlib.import_module("coverage")

        coverage = coverage_package.Coverage(
            data_file=str(output / f"{module}.coverage"), data_suffix=False,
            include=[str(ROOT / name) + ("" if name.endswith(".py") else "/*") for name in SOURCES],
            context=None, config_file=False)
        _cover_subprocesses(output, module)
        coverage.start()
        coverage.switch_context(FIXTURE)
    reads = _Reads(ROOT)
    started = time.perf_counter()
    suite = unittest.defaultTestLoader.loadTestsFromName(module)
    loaded = time.perf_counter()
    declared = _flatten(suite)
    result = _Result(coverage, reads)
    suite.run(result)
    finished = time.perf_counter()
    if coverage:
        coverage.stop()
        coverage.save()
    payload = {
        "module": module, "import_seconds": round(loaded - started, 4),
        "total_seconds": round(finished - started, 4),
        "declared": declared, "tests": result.rows,
    }
    (output / f"{module}.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return 0


def _spawn(root: Path, module: str, output: Path, with_coverage: bool, timeout: int) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="atlas-test-audit-") as home:
        environment = {**os.environ, "HOME": home, "XDG_RUNTIME_DIR": home, "TMPDIR": home,
                       "QT_QPA_PLATFORM": "offscreen", "PYTHONDONTWRITEBYTECODE": "1",
                       "QTWEBENGINE_DISABLE_SANDBOX": "1"}
        command = [sys.executable, "-X", "utf8", "-m", "tools.test_audit.runner",
                   "--child", module, "--output", str(output)]
        if with_coverage:
            command.append("--coverage")
        started = time.perf_counter()
        target = output / f"{module}.json"
        target.unlink(missing_ok=True)
        try:
            done = subprocess.run(command, cwd=root, env=environment, capture_output=True,
                                  text=True, errors="replace", timeout=timeout, check=False)
            code, tail = done.returncode, done.stderr[-1500:]
        except subprocess.TimeoutExpired:
            code, tail = -1, f"timeout after {timeout}s"
        return {"module": module, "exit": code, "complete": target.is_file(),
                "wall_seconds": round(time.perf_counter() - started, 2),
                "stderr": "" if target.is_file() else tail}


def test_modules(root: Path) -> list[str]:
    return sorted(f"tests.{path.stem}" for path in (root / "tests").glob("test_*.py"))


def campaign(roots: list[Path], modules: list[str], output: Path, *, with_coverage: bool,
             timeout: int) -> dict[str, Any]:
    """Run modules in parallel, one worker per checkout so tests never share files."""
    output.mkdir(parents=True, exist_ok=True)
    pending = iter(modules)

    def worker(root: Path) -> list[dict[str, Any]]:
        rows = []
        for module in pending_items():
            rows.append(_spawn(root, module, output, with_coverage, timeout))
        return rows

    import threading
    lock = threading.Lock()

    def pending_items():
        while True:
            with lock:
                module = next(pending, None)
            if module is None:
                return
            yield module

    started = time.perf_counter()
    with ThreadPoolExecutor(len(roots)) as pool:
        rows = [row for chunk in pool.map(worker, roots) for row in chunk]
    summary = {"schema_version": 1, "kind": "test_audit_campaign", "coverage": with_coverage,
               "workers": len(roots), "wall_seconds": round(time.perf_counter() - started, 1),
               "modules": sorted(rows, key=lambda row: row["module"])}
    (output / "campaign.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("modules", nargs="*", help="tests.test_x; all modules by default")
    parser.add_argument("--coverage", action="store_true")
    parser.add_argument("--checkout", action="append", type=Path,
                        help="independent checkout used by one worker (repeatable)")
    parser.add_argument("--output", type=Path, default=RAW / "run")
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--child", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    output = args.output.resolve()
    if args.child:
        return run_module(args.child, output, with_coverage=args.coverage)
    roots = [path.resolve() for path in args.checkout or [ROOT]]
    summary = campaign(roots, args.modules or test_modules(ROOT), output,
                       with_coverage=args.coverage, timeout=args.timeout)
    broken = [row["module"] for row in summary["modules"] if not row["complete"]]
    print(json.dumps({"modules": len(summary["modules"]), "incomplete": broken,
                      "wall_seconds": summary["wall_seconds"]}, indent=1))
    return 1 if broken else 0


if __name__ == "__main__":
    raise SystemExit(main())
