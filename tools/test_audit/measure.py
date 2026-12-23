"""Turn the raw campaign into per-test and per-module facts.

Nothing here decides a verdict: identical executed lines are a *candidate*
duplicate, because two tests can run the same lines and check different things.
"""
from __future__ import annotations

import ast
import hashlib
import importlib
import json
import sqlite3
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from tools.test_audit.runner import FIXTURE, ROOT

PRODUCT = ("app/", "local_dofus_data/", "main.py", "launch.py")
SOURCE_SUFFIXES = (".py", ".yml", ".yaml", ".ps1", ".bat", ".md", ".mdc")


def _lines(blob: bytes) -> set[int]:
    return {byte * 8 + bit for byte, value in enumerate(blob) if value
            for bit in range(8) if value >> bit & 1}


def read_coverage(path: Path, prefixes: Iterable[Path]) -> dict[str, dict[str, set[int]]]:
    """``{test id: {repository path: executed lines}}`` from one coverage database."""
    roots = [prefix.as_posix().rstrip("/") + "/" for prefix in prefixes]
    result: dict[str, dict[str, set[int]]] = defaultdict(dict)
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as database:
        rows = database.execute(
            "select context.context, file.path, line_bits.numbits from line_bits"
            " join context on context.id = line_bits.context_id"
            " join file on file.id = line_bits.file_id")
        for context, filename, bits in rows:
            filename = filename.replace("\\", "/")
            for root in roots:
                if filename.startswith(root):
                    lines = result[context or FIXTURE].setdefault(filename[len(root):], set())
                    lines |= _lines(bits)
                    break
    return result


def load(output: Path, prefixes: Iterable[Path]) -> dict[str, dict[str, Any]]:
    """Merge outcomes and coverage of a campaign, keyed by test module."""
    prefixes = list(prefixes)
    modules = {}
    for path in sorted(output.glob("tests.*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        covered: dict[str, dict[str, set[int]]] = defaultdict(dict)
        for database in [output / f"{payload['module']}.coverage",
                         *output.glob(f"{payload['module']}.sub.*")]:
            if not database.is_file():
                continue
            for test, files in read_coverage(database, prefixes).items():
                for name, lines in files.items():
                    covered[test].setdefault(name, set()).update(lines)
        payload["coverage"] = covered
        modules[payload["module"]] = payload
    return modules


def product_only(files: dict[str, set[int]]) -> dict[str, set[int]]:
    return {name: lines for name, lines in files.items() if name.startswith(PRODUCT)}


def signature(files: dict[str, set[int]]) -> str:
    """Stable digest of the exact lines executed; empty when nothing was."""
    if not files:
        return ""
    text = ";".join(f"{name}:{','.join(map(str, sorted(lines)))}" for name, lines in sorted(files.items()))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def test_bodies(path: Path) -> dict[str, str]:
    """``{Class.test: digest}`` of each test body, ignoring its name and docstring."""
    bodies = {}
    for node in ast.parse(path.read_text(encoding="utf-8-sig")).body:
        if not isinstance(node, ast.ClassDef):
            continue
        for item in node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith("test"):
                body = item.body[1:] if ast.get_docstring(item) else item.body
                text = "\n".join(ast.dump(part) for part in [*body, *item.decorator_list])
                bodies[f"{node.name}.{item.name}"] = hashlib.sha256(text.encode()).hexdigest()[:16]
    return bodies


def functions(source: str) -> list[dict[str, Any]]:
    """Functions of a file with the lines that only run when they are called."""
    found: list[dict[str, Any]] = []

    def visit(node: ast.AST, owner: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                visit(child, f"{owner}{child.name}.")
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                body = child.body[1:] if ast.get_docstring(child) else child.body
                lines = {part.lineno for item in body for part in ast.walk(item) if isinstance(part, ast.stmt)}
                if lines:
                    found.append({"name": owner + child.name, "line": child.lineno, "body": lines})
                visit(child, f"{owner}{child.name}.")
            else:
                visit(child, owner)

    visit(ast.parse(source), "")
    return found


def file_coverage(root: Path, executed: dict[str, set[int]], paths: Iterable[str]) -> dict[str, dict[str, Any]]:
    """Executed share of each file and functions no test ever enters."""
    PythonParser = importlib.import_module("coverage.parser").PythonParser

    result = {}
    for name in paths:
        source = (root / name).read_text(encoding="utf-8-sig")
        parser = PythonParser(text=source)
        parser.parse_source()
        statements = set(parser.statements)
        lines = executed.get(name, set())
        dead = [{"name": row["name"], "line": row["line"], "statements": len(row["body"])}
                for row in functions(source) if not row["body"] & lines]
        result[name] = {"statements": len(statements), "executed": len(statements & lines),
                        "functions": len(functions(source)), "never_entered": dead}
    return result


def owners(paths: Iterable[str], root: Path = ROOT) -> dict[str, str]:
    """Primary ``.ai`` scope of each path, ``unowned`` when there is none."""
    from tools import agent

    details = agent.ownership_payload(root, sorted(paths))["paths"]
    return {path: detail.get("primary_scope") or "unowned" for path, detail in details.items()}


def is_text_test(reads: Iterable[str], files: dict[str, set[int]]) -> bool:
    """Reads repository sources or documents and runs no product code."""
    return not product_only(files) and any(
        name.endswith(SOURCE_SUFFIXES) and not name.startswith("tests/fixtures/") for name in reads)


def targets(coverage: dict[str, dict[str, set[int]]]) -> dict[str, list[str]]:
    """Up to three files each test is really about, most specific first.

    A file run by almost every test (logging, constants) says nothing about
    one test, so executed lines are weighted by how rare the file is.
    """
    spread: dict[str, int] = defaultdict(int)
    for files in coverage.values():
        for name in files:
            spread[name] += 1
    return {test: sorted(files, key=lambda name: (-len(files[name]) / spread[name], name))[:3]
            for test, files in coverage.items()}
