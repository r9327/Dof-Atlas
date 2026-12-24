"""Mutation of the critical modules: which test notices when the code is wrong?

The application files are never written. For each test module, a parent process
imports the tests and the critical code once; every mutant then lives in its
own forked child, where the mutated function's code object replaces the
original one. Only tests that execute the mutated line are run, and all of
them are run, so each test gets its own detection count.

POSIX only (``fork``). Module-level statements are not mutated.
"""
from __future__ import annotations

import argparse
import ast
import copy
import gc
import importlib
import json
import os
import select
import signal
import subprocess
import sys
import time
import types
import unittest
from collections import defaultdict
from collections.abc import Collection, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

from tools.test_audit import measure
from tools.test_audit.runner import FIXTURE, RAW, ROOT

SERVICES = "app/modules/encyclopedia/services/"
PROVIDERS = "app/modules/encyclopedia/providers/"
# First matching domain wins. Views and widgets are out of scope: their tests
# check rendering, which statement-level mutants judge poorly.
CRITICAL: dict[str, tuple[str, ...]] = {
    "progression": (SERVICES + "*progress*.py", "app/core/progress_coordinator.py",
                    "app/network/progress_bridge.py", SERVICES + "guide_auto_validation_contract.py"),
    "sauvegardes": ("app/core/json_store.py", "app/core/cache_write_lock.py", "app/core/character_identity.py",
                    "app/core/settings.py", "app/core/profile_settings.py", "app/storage.py",
                    "app/distribution/user_data.py", "app/services/character_data_service.py",
                    "app/services/profile_settings_service.py", "app/services/character_order_*.py"),
    "capture_reseau": ("app/network/*.py",),
    "quetes": ("app/quest*.py", SERVICES + "quest_*.py", PROVIDERS + "quest_provider.py",
               "app/services/quest_character_cache.py"),
    "guides": (SERVICES + "guide_*.py", SERVICES + "adventure_route_*.py", PROVIDERS + "*guide_provider.py",
               "app/services/guide_participant_service.py"),
    "mise_a_jour": ("app/distribution/*.py",),
}
_COMPARE = {ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE,
            ast.GtE: ast.Gt, ast.Is: ast.IsNot, ast.IsNot: ast.Is, ast.In: ast.NotIn, ast.NotIn: ast.In}
_ARITHMETIC = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.FloorDiv, ast.FloorDiv: ast.Mult}
_LOGGING = {"debug", "info", "warning", "error", "exception", "critical", "log"}


def domain_of(path: str) -> str | None:
    return next((name for name, patterns in CRITICAL.items()
                 if any(fnmatch(path, pattern) for pattern in patterns)), None)


GUARDS = ("drop_guard", "drop_clause")


def _is_guard(node: ast.AST) -> bool:
    """``if condition: return/raise/continue`` without ``else``."""
    return (isinstance(node, ast.If) and not node.orelse
            and isinstance(node.body[-1], (ast.Return, ast.Raise, ast.Continue)))


def _variants(node: ast.AST) -> Iterator[tuple[str, ast.AST]]:
    if _is_guard(node):
        yield "drop_guard", ast.copy_location(ast.Pass(), node)
    if isinstance(node, ast.BoolOp):
        for index in range(len(node.values)):
            rest = [copy.deepcopy(value) for place, value in enumerate(node.values) if place != index]
            kept = rest[0] if len(rest) == 1 else ast.BoolOp(copy.deepcopy(node.op), rest)
            yield f"drop_clause_{index}", ast.copy_location(kept, node)
    if isinstance(node, ast.Compare) and type(node.ops[0]) in _COMPARE:
        new = copy.deepcopy(node)
        new.ops[0] = _COMPARE[type(node.ops[0])]()
        yield "compare", new
    elif isinstance(node, ast.BoolOp):
        new = copy.deepcopy(node)
        new.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
        yield "and_or", new
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        yield "drop_not", copy.deepcopy(node.operand)
    elif isinstance(node, (ast.If, ast.While, ast.IfExp)) and isinstance(node.test, (ast.Name, ast.Call, ast.Attribute)):
        new = copy.deepcopy(node)
        new.test = ast.copy_location(ast.UnaryOp(ast.Not(), new.test), node.test)
        yield "negate", new
    elif isinstance(node, ast.BinOp) and type(node.op) in _ARITHMETIC:
        new = copy.deepcopy(node)
        new.op = _ARITHMETIC[type(node.op)]()
        yield "arithmetic", new
    elif isinstance(node, ast.Constant) and isinstance(node.value, int):
        value = not node.value if isinstance(node.value, bool) else node.value + 1
        yield "constant", ast.copy_location(ast.Constant(value), node)
    elif isinstance(node, ast.Return) and node.value is not None and not (
            isinstance(node.value, ast.Constant) and node.value.value is None):
        yield "return_none", ast.copy_location(ast.Return(ast.copy_location(ast.Constant(None), node)), node)
    elif isinstance(node, ast.Raise) or (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and not (
            isinstance(node.value.func, ast.Attribute) and node.value.func.attr in _LOGGING)):
        yield "drop_statement", ast.copy_location(ast.Pass(), node)


def mutants(source: str, *, guards: bool = False) -> list[dict[str, Any]]:
    """Every mutant of the functions of a file, in source order.

    ``guards`` adds the removal of a guard or of one clause of a condition: too
    many to sample a module, but the right question for a test expecting a refusal.
    """
    tree = ast.parse(source)
    found = []

    def inside(function: ast.FunctionDef | ast.AsyncFunctionDef, qualname: str) -> None:
        stack: list[Any] = list(reversed(function.body))
        while stack:
            node = stack.pop()
            for operator, _new in _variants(node):
                if operator.startswith(GUARDS) and not guards:
                    continue
                found.append({"function": qualname, "line": node.lineno, "column": node.col_offset,
                              "operator": operator})
            if isinstance(node, (ast.arg, ast.arguments)):
                continue
            stack.extend(reversed([child for field, value in ast.iter_fields(node)
                                   if field not in {"annotation", "returns", "decorator_list", "args"}
                                   or isinstance(node, ast.Call)
                                   for child in (value if isinstance(value, list) else [value])
                                   if isinstance(child, ast.AST)]))

    def visit(body: list[ast.stmt], owner: str) -> None:
        for node in body:
            if isinstance(node, ast.ClassDef):
                visit(node.body, f"{owner}{node.name}.")
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                inside(node, owner + node.name)

    visit(tree.body, "")
    return found


class _Replace(ast.NodeTransformer):
    def __init__(self, mutant: dict[str, Any]) -> None:
        self.mutant = mutant
        self.done = False

    def visit(self, node: ast.AST) -> ast.AST:
        if not self.done and (getattr(node, "lineno", None), getattr(node, "col_offset", None)) == (
                self.mutant["line"], self.mutant["column"]):
            for operator, new in _variants(node):
                if operator == self.mutant["operator"]:
                    self.done = True
                    return new
        return super().generic_visit(node)


def mutated_code(source: str, filename: str, mutant: dict[str, Any]) -> types.CodeType:
    """Compiled code of the outermost function holding the mutant."""
    transformer = _Replace(mutant)
    tree = ast.parse(source)
    transformer.visit(tree)
    ast.fix_missing_locations(tree)
    if not transformer.done:
        raise ValueError(f"Mutant not found: {mutant}")
    pending = [compile(tree, filename, "exec")]
    while pending:
        code = pending.pop()
        for constant in code.co_consts:
            if isinstance(constant, types.CodeType):
                if constant.co_qualname == mutant["function"]:
                    first = constant.co_firstlineno
                    if first <= mutant["line"]:
                        return constant
                pending.append(constant)
    raise ValueError(f"Function not found: {mutant}")


def _live_functions(files: set[str]) -> dict[tuple[str, str, int], list[types.FunctionType]]:
    found: dict[tuple[str, str, int], list[types.FunctionType]] = defaultdict(list)
    for item in gc.get_objects():
        if isinstance(item, types.FunctionType) and item.__code__.co_filename in files:
            code = item.__code__
            found[code.co_filename, code.co_qualname, code.co_firstlineno].append(item)
    return found


class _Stream(unittest.TestResult):
    """Sends each verdict as soon as it is known, so a hang loses nothing."""

    def __init__(self, descriptor: int) -> None:
        super().__init__()
        self.descriptor = descriptor
        self.bad = False

    def _send(self, test: str, state: str) -> None:
        os.write(self.descriptor, f"{state} {test}\n".encode())

    def startTest(self, test: unittest.TestCase) -> None:
        super().startTest(test)
        self.bad = False
        self._send(test.id(), "start")

    def stopTest(self, test: unittest.TestCase) -> None:
        self._send(test.id(), "bad" if self.bad else "ok")
        super().stopTest(test)

    def addError(self, test: Any, err: Any) -> None:
        self.bad = True

    def addFailure(self, test: Any, err: Any) -> None:
        self.bad = True

    def addSubTest(self, test: Any, subtest: Any, err: Any) -> None:
        self.bad = self.bad or err is not None

    def addSkip(self, test: Any, reason: str) -> None:
        self.bad = True


def _run_swapped(tests: list[str], swaps: list[tuple[types.FunctionType, types.CodeType]], descriptor: int) -> None:
    """Run tests against the mutated functions, then give them their code back."""
    originals = [(function, function.__code__) for function, _code in swaps]
    try:
        for function, code in swaps:
            function.__code__ = code
        unittest.defaultTestLoader.loadTestsFromNames(tests).run(_Stream(descriptor))
    finally:
        for function, code in originals:
            function.__code__ = code


def _child(tests: list[str], swaps: list[tuple[types.FunctionType, types.CodeType]], timeout: float) -> dict[str, str]:
    """Verdict of each test in a fork: ``ok``, ``bad`` or ``timeout``."""
    if not hasattr(os, "fork"):
        raise RuntimeError("Mutation needs os.fork to isolate mutants: run it on Linux")
    reader, writer = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(reader)
        os.setpgid(0, 0)
        null = os.open(os.devnull, os.O_RDWR)
        for target in (0, 1, 2):
            os.dup2(null, target)
        try:
            _run_swapped(tests, swaps, writer)
        finally:
            os._exit(0)
    os.close(writer)
    data, limit, hung = b"", time.monotonic() + timeout, False
    while True:
        ready = select.select([reader], [], [], max(0.0, limit - time.monotonic()))[0]
        if not ready:
            hung = True
            break
        chunk = os.read(reader, 65536)
        if not chunk:
            break
        data += chunk
    os.close(reader)
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    os.waitpid(pid, 0)
    verdicts: dict[str, str] = {}
    for line in data.decode().splitlines():
        state, _, test = line.partition(" ")
        verdicts[test] = state
    if hung:
        # Tests after the hang never ran: no verdict for them.
        return {test: "timeout" if state == "start" else state for test, state in verdicts.items()}
    # A test that never finished crashed; one that never started lost its fixture.
    return {test: verdicts.get(test, "bad").replace("start", "bad") for test in tests}


def run_module(module: str, plan: Path, output: Path) -> int:
    """Child process: all the mutants planned for one test module."""
    task = json.loads(plan.read_text(encoding="utf-8"))
    importlib.import_module(module)
    sources = {}
    for name in task["files"]:
        try:
            importlib.import_module(name.removesuffix(".py").removesuffix("/__init__").replace("/", "."))
        except ImportError:
            continue
        sources[name] = (ROOT / name).read_text(encoding="utf-8-sig")
    live = _live_functions({str(ROOT / name) for name in sources})
    tests = sorted({test for mutant in task["mutants"] for test in mutant["tests"]})
    started = time.monotonic()
    first = _child(tests, [], 300)
    again = _child(tests, [], 300)
    baseline = time.monotonic() - started
    stable = {test for test in tests if first.get(test) == again.get(test) == "ok"}
    rows = []
    gc.collect()
    gc.freeze()
    for mutant in task["mutants"]:
        selected = [test for test in mutant["tests"] if test in stable]
        name = str(ROOT / mutant["file"])
        if not selected or mutant["file"] not in sources:
            continue
        code = mutated_code(sources[mutant["file"]], name, mutant)
        targets = live.get((name, code.co_qualname, code.co_firstlineno), [])
        if not targets:
            rows.append({"id": mutant["id"], "status": "not_reachable"})
            continue
        verdicts = _child(selected, [(target, code) for target in targets], max(10.0, 3 * baseline))
        rows.append({"id": mutant["id"], "status": "run",
                     "killed_by": sorted(test for test, state in verdicts.items() if state != "ok"),
                     "survived": sorted(test for test, state in verdicts.items() if state == "ok")})
    (output / f"{module}.json").write_text(json.dumps(
        {"module": module, "unstable": sorted(set(tests) - stable),
         "left_out": task["left_out"], "mutants": rows}), encoding="utf-8")
    return 0


def build_plan(coverage: Path, prefixes: list[Path], *, per_function: int, minimum: int,
               only: Mapping[str, Collection[int]] | None = None) -> dict[str, Any]:
    """Pick mutants on executed lines, evenly spread, and at least ``minimum`` per test when possible.

    ``only`` limits them to these lines of these files, whatever their domain.
    """
    modules = measure.load(coverage, prefixes)
    by_line: dict[tuple[str, int], set[str]] = defaultdict(set)
    for payload in modules.values():
        passing = {test for test, row in payload["tests"].items() if row["outcome"] == "ok"}
        for test, files in payload["coverage"].items():
            if test == FIXTURE or test not in passing:
                continue
            for name, lines in files.items():
                if domain_of(name) if only is None else name in only:
                    for line in lines:
                        by_line[name, line].add(test)
    chosen: dict[str, dict[str, Any]] = {}
    spare: dict[str, list[dict[str, Any]]] = defaultdict(list)
    counts: dict[str, int] = defaultdict(int)
    total = uncovered = 0
    files = sorted({path.relative_to(ROOT).as_posix() for path in (ROOT / "app").rglob("*.py")})
    for name in filter(domain_of, files) if only is None else sorted(only):
        functions: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for mutant in mutants((ROOT / name).read_text(encoding="utf-8-sig")):
            if only is not None and mutant["line"] not in only[name]:
                continue
            total += 1
            mutant |= {"file": name, "domain": domain_of(name) or "autre",
                       "id": f"{name}:{mutant['line']}:{mutant['column']}:{mutant['operator']}"}
            mutant["tests"] = sorted(by_line.get((name, mutant["line"]), ()))
            if mutant["tests"]:
                functions[mutant["function"]].append(mutant)
            else:
                uncovered += 1
        for rows in functions.values():
            step = max(1.0, len(rows) / per_function)
            picked = {int(index * step) for index in range(min(per_function, len(rows)))}
            for index, mutant in enumerate(rows):
                if index in picked:
                    chosen[mutant["id"]] = mutant
                    for test in mutant["tests"]:
                        counts[test] += 1
                else:
                    for test in mutant["tests"]:
                        spare[test].append(mutant)
    for test in sorted(spare):
        for mutant in spare[test]:
            if counts[test] >= minimum:
                break
            if mutant["id"] not in chosen:
                chosen[mutant["id"]] = mutant
                for other in mutant["tests"]:
                    counts[other] += 1
    return {"possible": total, "never_executed": uncovered, "mutants": [chosen[key] for key in sorted(chosen)]}


def by_module(plan: dict[str, Any], timing: Path, budget: float) -> dict[str, dict[str, Any]]:
    """One task per test module, slow modules bounded to about ``budget`` seconds.

    A bounded module keeps the mutants that serve its least-served tests first.
    Every (mutant, test) pair left out is counted in ``left_out``: a mutant that
    survives there is undecided, not proven undetected.
    """
    tasks: dict[str, dict[str, Any]] = {}
    for mutant in plan["mutants"]:
        split: dict[str, list[str]] = defaultdict(list)
        for test in mutant["tests"]:
            split[".".join(test.split(".")[:2])].append(test)
        for module, tests in split.items():
            tasks.setdefault(module, {"mutants": []})["mutants"].append({**mutant, "tests": tests})
    for module, task in tasks.items():
        payload = json.loads((timing / f"{module}.json").read_text(encoding="utf-8"))
        seconds = {test: row["seconds"] for test, row in payload["tests"].items()}
        fixture = max(0.0, payload["total_seconds"] - sum(seconds.values())) + 0.02
        cost = {row["id"]: fixture + sum(seconds.get(test, 0.0) for test in row["tests"]) for row in task["mutants"]}
        task["left_out"] = {}
        if sum(cost.values()) > budget:
            served: dict[str, int] = defaultdict(int)
            remaining, kept, spent = list(task["mutants"]), [], 0.0
            while remaining and (spent < budget or len(kept) < 5):
                row = min(remaining, key=lambda item: (min(served[test] for test in item["tests"]), cost[item["id"]]))
                remaining.remove(row)
                kept.append(row)
                spent += cost[row["id"]]
                for test in row["tests"]:
                    served[test] += 1
            task["mutants"] = kept
            task["left_out"] = {row["id"]: len(row["tests"]) for row in remaining}
        task["files"] = sorted({row["file"] for row in task["mutants"]})
        task["cost"] = round(sum(cost[row["id"]] for row in task["mutants"]), 1)
    return tasks


def campaign(tasks: dict[str, dict[str, Any]], roots: list[Path], output: Path, timeout: int) -> list[dict[str, Any]]:
    output.mkdir(parents=True, exist_ok=True)
    pending = sorted(tasks, key=lambda module: -tasks[module]["cost"])
    failures: list[dict[str, Any]] = []

    def worker(root: Path) -> None:
        while pending:
            module = pending.pop(0)
            path = output / f"{module}.plan"
            path.write_text(json.dumps(tasks[module]), encoding="utf-8")
            (output / f"{module}.json").unlink(missing_ok=True)
            environment = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONDONTWRITEBYTECODE": "1",
                           "QTWEBENGINE_DISABLE_SANDBOX": "1"}
            try:
                done = subprocess.run(
                    [sys.executable, "-X", "utf8", "-m", "tools.test_audit.mutation", "--child", module,
                     "--plan", str(path), "--output", str(output)], cwd=root, env=environment,
                    capture_output=True, text=True, errors="replace", timeout=timeout, check=False)
                if done.returncode:
                    failures.append({"module": module, "error": done.stderr[-600:]})
            except subprocess.TimeoutExpired:
                failures.append({"module": module, "error": "timeout"})

    with ThreadPoolExecutor(len(roots)) as pool:
        list(pool.map(worker, roots))
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coverage", type=Path, default=RAW / "coverage")
    parser.add_argument("--timing", type=Path, default=RAW / "timing")
    parser.add_argument("--budget", type=float, default=240, help="seconds of tests per slow module")
    parser.add_argument("--checkout", action="append", type=Path, help="independent checkout per worker")
    parser.add_argument("--output", type=Path, default=RAW / "mutation")
    parser.add_argument("--per-function", type=int, default=6)
    parser.add_argument("--minimum", type=int, default=10, help="mutants wanted per test")
    parser.add_argument("--timeout", type=int, default=1800, help="seconds per test module")
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument("--plan", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--child", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.child:
        return run_module(args.child, args.plan, args.output)
    roots = [path.resolve() for path in args.checkout or [ROOT]]
    plan = build_plan(args.coverage, [ROOT, *roots], per_function=args.per_function, minimum=args.minimum)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    tasks = by_module(plan, args.timing, args.budget)
    (output / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    print(json.dumps({"possible": plan["possible"], "never_executed": plan["never_executed"],
                      "selected": len(plan["mutants"]),
                      "test_runs": sum(len(row["tests"]) for task in tasks.values() for row in task["mutants"]),
                      "left_out": sum(sum(task["left_out"].values()) for task in tasks.values()),
                      "estimated_seconds": round(sum(task["cost"] for task in tasks.values()))}, indent=1))
    if args.plan_only:
        return 0
    failures = campaign(tasks, roots, output, args.timeout)
    (output / "failures.json").write_text(json.dumps(failures, indent=1), encoding="utf-8")
    print(json.dumps({"failed_modules": failures}, indent=1))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
