"""The impact engine's tests view: what can a Git diff really reach?

Each test module gets one verdict:

* ``IMPACTED``     it can reach changed code, data or configuration;
* ``UNDECIDABLE``  it scans the repository or loads code by computed name;
* ``NOT_REACHED``  every way to the change was followed and none leads there.

Any doubt about the diff itself makes the whole view ``UNCERTAIN`` with no
verdict, and callers keep their broad selection. This view executes nothing
and certifies nothing.
"""
from __future__ import annotations

import gc
import subprocess
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .impact_units import FileChange, Reach, SourceIndex, Unit, compare_sources

IMPACTED, UNDECIDABLE, NOT_REACHED = "IMPACTED", "UNDECIDABLE", "NOT_REACHED"
# A candidate editing its own selection must not benefit from it.
ENGINE_FILES = frozenset({
    "tools/atlas_doctor_lib/impact_engine.py", "tools/atlas_doctor_lib/impact_units.py",
    "tools/atlas_doctor_lib/impact_tests.py", "tools/atlas_doctor_lib/ci_test_selection.py",
    "tools/atlas_doctor_lib/ci_proof_reuse.py", "tools/ci_domain_certification.py",
    "tools/ci_pr_proof.py", "tools/atlas_doctor_lib/ci_baseline.py",
})
# Loaded or read around every test, whatever the test itself imports.
GLOBAL_FILES = frozenset({"sitecustomize.py", "tests/__init__.py", "tests/helpers.py"})
MAPPED_ROOTS = ("app/", "data/", "docs/", "local_dofus_data/", "tests/", "tools/",
                ".agents/", ".ai/", ".github/")
MAPPED_SUFFIXES = (".md", ".json", ".yml", ".yaml", ".txt", ".csv", ".tsv", ".html",
                   ".svg", ".png", ".webp", ".jpg")


class _Doubt(Exception):
    """The diff cannot be analysed safely."""


def _git(root: Path, *args: str) -> bytes:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True,
                          timeout=60, check=False)
    if done.returncode:
        raise _Doubt("GIT_FAILED: " + args[0])
    return done.stdout


@contextmanager
def _paused_gc() -> Iterator[None]:
    """Parsing creates millions of live nodes; collecting meanwhile costs a third."""
    enabled = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if enabled:
            gc.enable()


def _is_entry(name: str) -> bool:
    return name.startswith(("test", "setUp", "tearDown", "load_tests"))


def _same_source(root: Path, commit: str, path: str) -> bool:
    """Git calls a file missing when only the snapshot of the work tree tracks it."""
    if not (root / path).is_file():
        return False
    try:
        return _git(root, "rev-parse", f"{commit}:{path}") == _git(root, "hash-object", "--", path)
    except _Doubt:
        return False


def _diff(root: Path, base_ref: str, candidate: str) -> tuple[str, str, list[tuple[str, str]]]:
    head = _git(root, "rev-parse", "--verify", candidate + "^{commit}").decode().strip()
    # Only Python is read from the working tree; the runner may materialize data.
    listed = _git(root, "diff", "--name-only", "-z", head, "--", "*.py").decode("utf-8")
    if any(not _same_source(root, head, path) for path in listed.split("\0")[:-1]):
        raise _Doubt("UNCOMMITTED_TRACKED_CHANGES")
    base = _git(root, "merge-base", base_ref, head).decode().strip()
    fields = _git(root, "diff", "--name-status", "-z", "--no-renames",
                  base, head).decode("utf-8").split("\0")[:-1]
    changes = list(zip(fields[::2], fields[1::2], strict=True))
    if not changes:
        raise _Doubt("EMPTY_DIFF")
    return base, head, changes


def _python_of(root: Path, commit: str) -> list[str]:
    listed = _git(root, "ls-tree", "-r", "-z", "--name-only", commit).decode("utf-8")
    return sorted(path for path in listed.split("\0") if path.endswith(".py"))


def _screen(changes: list[tuple[str, str]]) -> None:
    for status, path in changes:
        # A missing data file is found by its name, like a new one; removed code is not.
        if status not in {"A", "M"} and (status != "D" or path.endswith(".py")):
            raise _Doubt("REMOVED_OR_RETYPED: " + path)
        if path in ENGINE_FILES:
            raise _Doubt("SELECTION_ENGINE_CHANGED: " + path)
        if path in GLOBAL_FILES:
            raise _Doubt("GLOBAL_TEST_ENVIRONMENT: " + path)
        root_document = "/" not in path and path.endswith(".md")
        mapped = path.startswith(MAPPED_ROOTS) and path.endswith(MAPPED_SUFFIXES)
        if not (path.endswith(".py") or root_document or mapped):
            raise _Doubt("UNMAPPED_FILE: " + path)


def _python_changes(root: Path, base: str,
                    changes: list[tuple[str, str]]) -> dict[str, FileChange]:
    result = {}
    for status, path in changes:
        if not path.endswith(".py"):
            continue
        before = _git(root, "show", f"{base}:{path}") if status == "M" else None
        result[path] = compare_sources(
            before.decode("utf-8-sig") if before is not None else None,
            (root / path).read_text(encoding="utf-8-sig"))
    return result


def texts_read(reach: Reach, own: list[Unit]) -> set[str]:
    """Python files whose text may be read during this run.

    A path is named by the test, by the file that opens it, or by a module
    imported there; merely loading an inventory of paths reads nothing.
    """
    readers = {unit.path for unit in reach.units if unit.reads_files}
    named_in = readers | {unit.path for unit in own}
    named_in |= {path for unit in reach.units if unit.path in readers for path in unit.loads}
    return {path for unit in reach.units if unit.path in named_in for path in unit.reads}


class _Judge:
    """Compare what one entrypoint reaches with what changed."""

    def __init__(self, index: SourceIndex, python: dict[str, FileChange],
                 changed: Iterable[str]) -> None:
        self.index, self.python = index, python
        self.changed = frozenset(changed)
        self.other_tokens = {
            token for path in self.changed - python.keys() for token in path.split("/")}

    def verdict(self, start: str) -> tuple[str, str]:
        if start in self.changed:
            return IMPACTED, "Changed itself"
        reach = self.index.reach(start, entry_names=_is_entry)
        for path in sorted(reach.files & self.python.keys()):
            if why := self._python_reason(self.python[path], reach):
                return IMPACTED, f"{path}: {why}"
        own = [unit for unit in reach.units
               if unit.path == start or unit.path.startswith("tests/")]
        read = texts_read(reach, own) & self.changed
        if any(unit.reads_source for unit in own):
            read |= reach.files & self.changed
        if read:
            return IMPACTED, "Reads the text of " + min(read)
        if named := self.other_tokens & {t for unit in reach.units for t in unit.tokens}:
            return IMPACTED, "Names a changed file or its folder: " + min(named)
        if any(unit.opaque or unit.scans for unit in own):
            return UNDECIDABLE, "Scans the repository or loads code by computed name"
        if any(unit.scans and unit.path.startswith(("tools/", "scripts/"))
               for unit in reach.units):
            return UNDECIDABLE, "Runs a tool that scans the repository"
        return NOT_REACHED, "No path to the change"

    def _python_reason(self, change: FileChange, reach: Reach) -> str:
        if change.load_effect:
            return "importing it changed"
        special = {name for name in change.changed | change.removed if name.startswith("__")}
        used = (change.changed | change.removed) & (reach.names | self.index.callbacks)
        used |= special | (change.removed & reach.imported)
        return "uses " + min(used) if used else ""

    def direct(self, start: str) -> bool:
        """Does the test itself, without an intermediate module, use the change?"""
        return start in self.changed or any(
            (unit.loads | unit.reads) & self.changed for unit in self.index.units[start])


def tests_view(root: Path, *, base_ref: str,
               entrypoints: Iterable[str] = (), tests: bool = True) -> dict[str, Any]:
    """Verdict of every test module, and of ``entrypoints``, for base...HEAD."""
    return tests_views(root, base_refs=(base_ref,), entrypoints=entrypoints, tests=tests)[0]


def tests_views(root: Path, *, base_refs: Iterable[str], entrypoints: Iterable[str] = (),
                tests: bool = True, candidate: str = "HEAD") -> list[dict[str, Any]]:
    """One independent report per base, all read from a single index of ``candidate``.

    ``candidate`` is HEAD, or the snapshot commit of an unfinished work tree.
    """
    root, starts = root.resolve(), tuple(entrypoints)
    indexes: dict[str, SourceIndex] = {}

    def index_of(head: str) -> SourceIndex:
        if head not in indexes:
            with _paused_gc():
                indexes[head] = SourceIndex(root, _python_of(root, head))
        return indexes[head]

    return [_view(root, base_ref, candidate, starts, tests, index_of) for base_ref in base_refs]


def _view(root: Path, base_ref: str, candidate: str, entrypoints: tuple[str, ...], tests: bool,
          index_of: Callable[[str], SourceIndex]) -> dict[str, Any]:
    report: dict[str, Any] = {
        "schema_version": 1, "kind": "doctor_test_impact", "status": "UNCERTAIN",
        "reasons": [], "base_sha": None, "candidate_sha": None, "changed_paths": [],
        "tests": {}, "entrypoints": {}, "read_only": True, "tests_executed": False,
        "safe_to_delete": False,
        "limits": "Static reachability by name. It selects tests and never proves a PASS.",
    }
    try:
        base, head, changes = _diff(root, base_ref, candidate)
        paths = [path for _status, path in changes]
        report.update(base_sha=base, candidate_sha=head, changed_paths=paths)
        _screen(changes)
        try:
            python = _python_changes(root, base, changes)
            index = index_of(head)
        except (SyntaxError, UnicodeError, OSError, RecursionError) as exc:
            raise _Doubt(f"UNREADABLE_PYTHON: {type(exc).__name__}") from exc
        judge = _Judge(index, python, paths)
        for path in sorted(index.files) if tests else ():
            if path.startswith("tests/test_") and path.count("/") == 1:
                verdict, reason = judge.verdict(path)
                report["tests"]["tests." + path[6:-3]] = {
                    "verdict": verdict, "reason": reason,
                    "direct": verdict == IMPACTED and judge.direct(path)}
        for path in entrypoints:
            report["entrypoints"][path] = (
                judge.verdict(path)[0] if path in index.files else UNDECIDABLE)
        report["status"] = "CONFIRMED"
    except (_Doubt, OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        report.update(status="UNCERTAIN", tests={}, entrypoints={},
                      reasons=[str(exc) or type(exc).__name__])
    return report
