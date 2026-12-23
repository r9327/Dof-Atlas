"""Second opinion on the tests that detected no mutant in the fork campaign.

The fork swaps functions in memory, so it cannot reach code started in another
Python process. Here the mutant is written in a *separate checkout* and the
test runs in a fresh process: slower, but it sees subprocesses and import-time
code. Each file is first rewritten without any mutation; a test that does not
pass then depends on the text of the file and stays undecided.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from tools.test_audit import measure
from tools.test_audit.mutation import _Replace, domain_of, mutants
from tools.test_audit.runner import RAW, ROOT

ENOUGH = 10


def results(output: Path) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """Mutants detected and survived by each test in the fork campaign."""
    killed: dict[str, set[str]] = defaultdict(set)
    survived: dict[str, set[str]] = defaultdict(set)
    for path in output.glob("tests.*.json"):
        for mutant in json.loads(path.read_text(encoding="utf-8"))["mutants"]:
            for test in mutant.get("killed_by", ()):
                killed[test].add(mutant["id"])
            for test in mutant.get("survived", ()):
                survived[test].add(mutant["id"])
    return killed, survived


def choose(lines: dict[str, set[int]], targets: list[str], limit: int, *, guards: bool = False) -> list[dict[str, Any]]:
    """Mutants on the lines a test executes, its real targets first, evenly spread."""
    groups: tuple[list[dict[str, Any]], list[dict[str, Any]]] = ([], [])
    for name in sorted(filter(domain_of, lines)):
        for mutant in mutants((ROOT / name).read_text(encoding="utf-8-sig"), guards=guards):
            if mutant["line"] in lines[name]:
                mutant |= {"file": name, "id": f"{name}:{mutant['line']}:{mutant['column']}:{mutant['operator']}"}
                groups[name not in targets].append(mutant)
    chosen: list[dict[str, Any]] = []
    for rows in groups:
        room = min(limit - len(chosen), len(rows))
        chosen += [rows[int(index * len(rows) / room)] for index in range(room)]
    return chosen


def rewritten(source: str, mutant: dict[str, Any] | None) -> str:
    tree = ast.parse(source)
    if mutant:
        transformer = _Replace(mutant)
        transformer.visit(tree)
        if not transformer.done:
            raise ValueError(f"Mutant not found: {mutant}")
    return ast.unparse(ast.fix_missing_locations(tree))


def passed(tests: list[str], root: Path, timeout: int) -> set[str]:
    """Tests that pass in a fresh process of that checkout."""
    environment = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONDONTWRITEBYTECODE": "1",
                   "QTWEBENGINE_DISABLE_SANDBOX": "1"}
    code = ("import json,sys,unittest\n"
            "class R(unittest.TestResult):\n"
            "    good=set()\n"
            "    def addSuccess(self,test): self.good.add(test.id())\n"
            "r=R();unittest.defaultTestLoader.loadTestsFromNames(sys.argv[1:]).run(r)\n"
            "print('\\nPASSED '+json.dumps(sorted(r.good)))")
    try:
        done = subprocess.run([sys.executable, "-X", "utf8", "-c", code, *tests], cwd=root, env=environment,
                              capture_output=True, text=True, errors="replace", timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return set()
    row = next((line for line in reversed(done.stdout.splitlines()) if line.startswith("PASSED ")), "PASSED []")
    return set(json.loads(row.removeprefix("PASSED ")))


def confirm_module(tests: dict[str, list[dict[str, Any]]], root: Path, timeout: int) -> dict[str, dict[str, Any]]:
    """Stop working on a test as soon as it detects a mutant."""
    if root == ROOT:
        raise ValueError("Mutants are only written in a separate checkout")
    verdicts: dict[str, dict[str, Any]] = {
        test: {"survived": 0, "killed": None, "text_dependent": []} for test in tests}
    plan: dict[str, dict[str, Any]] = {row["id"]: row for rows in tests.values() for row in rows}
    users = {key: [test for test, rows in tests.items() if any(row["id"] == key for row in rows)] for key in plan}
    by_file: dict[str, list[str]] = defaultdict(list)
    for key, row in plan.items():
        by_file[row["file"]].append(key)
    for name, keys in by_file.items():
        path = root / name
        original = path.read_bytes()
        source = original.decode("utf-8-sig")
        try:
            path.write_text(rewritten(source, None), encoding="utf-8")
            concerned = sorted({test for key in keys for test in users[key]})
            usable = passed(concerned, root, timeout)
            for test in set(concerned) - usable:
                verdicts[test]["text_dependent"].append(name)
            for key in keys:
                active = [test for test in users[key] if test in usable and not verdicts[test]["killed"]]
                if not active:
                    continue
                path.write_text(rewritten(source, plan[key]), encoding="utf-8")
                good = passed(active, root, timeout)
                for test in active:
                    if test in good:
                        verdicts[test]["survived"] += 1
                    else:
                        verdicts[test]["killed"] = key
        finally:
            path.write_bytes(original)
    return verdicts


def subprocess_survivors(output: Path, coverage: Path, prefixes: list[Path]) -> list[dict[str, Any]]:
    """Undetected mutants on lines that a covering test runs in another process.

    Those already undecided for lack of time are not retried: they stay so.
    """
    plan = json.loads((output / "plan.json").read_text(encoding="utf-8"))["mutants"]
    killed, survived = results(output)
    detected = set().union(*killed.values())
    tried = set().union(*survived.values())
    left_out = {mutant for path in output.glob("tests.*.json")
                for mutant in json.loads(path.read_text(encoding="utf-8"))["left_out"]}
    remote: dict[tuple[str, int], set[str]] = defaultdict(set)
    for database in coverage.glob("*.sub.*"):
        for test, files in measure.read_coverage(database, prefixes).items():
            for name, lines in files.items():
                for line in lines:
                    remote[name, line].add(test)
    return [row for row in plan if row["id"] in tried - detected - left_out
            and remote.get((row["file"], row["line"]), set()) & set(row["tests"])]


def confirm_mutants(rows: list[dict[str, Any]], root: Path, timeout: int) -> dict[str, bool | None]:
    """Whether any covering test detects each mutant; None when none can be judged."""
    if root == ROOT:
        raise ValueError("Mutants are only written in a separate checkout")
    verdicts: dict[str, bool | None] = {}
    for row in rows:
        path = root / row["file"]
        original = path.read_bytes()
        source = original.decode("utf-8-sig")
        try:
            path.write_text(rewritten(source, None), encoding="utf-8")
            usable = passed(row["tests"], root, timeout)
            path.write_text(rewritten(source, row), encoding="utf-8")
            verdicts[row["id"]] = bool(usable - passed(sorted(usable), root, timeout)) if usable else None
        finally:
            path.write_bytes(original)
    return verdicts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coverage", type=Path, default=RAW / "coverage")
    parser.add_argument("--output", type=Path, default=RAW / "mutation")
    parser.add_argument("--checkout", action="append", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--timeout", type=int, default=90)
    parser.add_argument("--mutants-only", action="store_true", help="only retry mutants reached by subprocesses")
    parser.add_argument("--retry-silent", action="store_true",
                        help="try every mutant, guards included, on the tests that still detect nothing")
    args = parser.parse_args(argv)
    roots = [path.resolve() for path in args.checkout]
    if ROOT in roots:
        parser.error("--checkout must not be this repository")
    killed, survived = results(args.output)
    known = args.output / "confirmed.json"
    verdicts: dict[str, dict[str, Any]] = {}
    if args.retry_silent:
        verdicts = json.loads(known.read_text(encoding="utf-8"))
        silent = sorted(test for test, row in verdicts.items() if not row["killed"])
    else:
        silent = sorted(test for test in survived if not killed.get(test))
    modules = measure.load(args.coverage, [*roots, ROOT])
    covered = {test: files for payload in modules.values() for test, files in payload["coverage"].items()}
    targets = measure.targets(covered)
    tasks: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(dict)
    for test in silent:
        tasks[".".join(test.split(".")[:2])][test] = choose(
            covered[test], targets.get(test, []), sys.maxsize if args.retry_silent else args.limit,
            guards=args.retry_silent)
    pending = sorted(tasks, key=lambda module: -sum(map(len, tasks[module].values())))

    def worker(root: Path) -> None:
        while pending:
            verdicts.update(confirm_module(tasks[pending.pop(0)], root, args.timeout))

    hidden = [] if args.retry_silent else subprocess_survivors(args.output, args.coverage, [*roots, ROOT])
    with ThreadPoolExecutor(len(roots)) as pool:
        if not args.mutants_only:
            list(pool.map(worker, roots))
            known.write_text(
                json.dumps(verdicts, indent=1, sort_keys=True), encoding="utf-8")
        shares = pool.map(lambda pair: confirm_mutants(hidden[pair[0]::len(roots)], pair[1], args.timeout),
                          enumerate(roots))
        remote = {key: value for share in shares for key, value in share.items()}
    if not args.retry_silent:
        (args.output / "confirmed_mutants.json").write_text(
            json.dumps(remote, indent=1, sort_keys=True), encoding="utf-8")
    print(json.dumps({"subprocess_mutants": len(remote), "subprocess_mutants_detected": sum(map(bool, remote.values())),
                      "tests": len(verdicts), "detected": sum(bool(row["killed"]) for row in verdicts.values()),
                      "silent": sum(not row["killed"] and row["survived"] >= ENOUGH for row in verdicts.values())}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
