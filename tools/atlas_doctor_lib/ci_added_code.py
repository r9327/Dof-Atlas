"""Code added by a PR that none of its tests executes: named, never blocking.

`sys.monitoring` reports each line of the changed files once, then goes silent, so
the certificate keeps its speed. Only lines inside functions count: importing a
file proves nothing. Code that tests run in another process, in a specialised job
or in a certificate reused from an earlier commit is not seen; the text says so.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
import os
from pathlib import Path
import re
import subprocess
import sys
import types
from typing import Any

PRODUCT = ("app/", "local_dofus_data/", "tools/", "scripts/", "main.py", "launch.py")
TOOL_IDS = (4, 3)  # Free in Python; two, since the certificate also runs this probe's own tests.
TOOL_NAME = "atlas-added-code"
MAX_ANNOTATIONS = 10
HUNK = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def added_lines(git: Callable[..., str], base_sha: str, head: str) -> dict[str, set[int]]:
    """Lines added or changed since the merge-base, per product Python file."""
    result: dict[str, set[int]] = {}
    path, content = "", 0
    diff = git("-c", "core.quotepath=off", "diff", "-U0", "--no-renames", "--no-color", "--no-ext-diff",
               "--src-prefix=a/", "--dst-prefix=b/", f"{base_sha}...{head}", "--", "*.py")
    for line in diff.split("\n"):
        if content:  # A changed line may itself look like a header.
            content -= not line.startswith("\\")
        elif line.startswith("+++ "):
            name = line[4:].rstrip("\t")
            path = name[2:] if name.startswith("b/") and name[2:].startswith(PRODUCT) else ""
        elif hunk := HUNK.match(line):
            start, count = int(hunk[2]), int(hunk[3] or 1)
            content = count + int(hunk[1] or 1)
            if path:
                result.setdefault(path, set()).update(range(start, start + count))
    return {name: lines for name, lines in result.items() if lines}


def function_lines(source: str, filename: str = "<source>") -> dict[int, str]:
    """Executable lines inside functions, with the innermost function's name."""
    found: dict[int, str] = {}

    def walk(code: types.CodeType) -> None:
        # Function bodies only: module and class bodies run at import.
        if code.co_flags & 0x2 and not code.co_name.startswith("<"):
            for _start, _end, line in code.co_lines():
                if line and line != code.co_firstlineno:
                    found[line] = code.co_qualname.replace(".<locals>", "")
        for constant in code.co_consts:
            if isinstance(constant, types.CodeType):
                walk(constant)

    walk(compile(source, filename, "exec", dont_inherit=True))
    return found


class LineProbe:
    """Executed lines of the given files, in every thread of this process."""

    def __init__(self, root: Path, files: Iterable[str], reason: str = "") -> None:
        self.reason = reason
        self.names = {os.path.normcase(str(root.resolve() / name)): name for name in files}
        self.seen: dict[str, set[int]] = {name: set() for name in self.names.values()}
        self.known: dict[str, str | None] = {}
        self.tool: int | None = None

    @property
    def active(self) -> bool:
        return self.tool is not None

    def _line(self, code: types.CodeType, line: int) -> object:
        filename = code.co_filename
        if filename not in self.known:
            self.known[filename] = self.names.get(os.path.normcase(os.path.abspath(filename)))
        if name := self.known[filename]:
            self.seen[name].add(line)
        return sys.monitoring.DISABLE  # Each line is reported once.

    def __enter__(self) -> LineProbe:
        monitoring = sys.monitoring
        free = [tool for tool in TOOL_IDS if monitoring.get_tool(tool) is None]
        if self.names and free:
            self.tool = free[0]
            monitoring.use_tool_id(self.tool, TOOL_NAME)
            monitoring.register_callback(self.tool, monitoring.events.LINE, self._line)
            monitoring.restart_events()
            monitoring.set_events(self.tool, monitoring.events.LINE)
        return self

    def __exit__(self, *_error: object) -> None:
        if self.tool is not None:  # `tool` stays: it says that the measure took place.
            sys.monitoring.set_events(self.tool, 0)
            sys.monitoring.register_callback(self.tool, sys.monitoring.events.LINE, None)
            sys.monitoring.free_tool_id(self.tool)


def prepare(git: Callable[..., str], root: Path, base_sha: str, head: str) -> tuple[dict[str, set[int]], LineProbe]:
    """This report never blocks a certificate: a failed measure is NOT_MEASURED."""
    try:
        added = added_lines(git, base_sha, head)
        return added, LineProbe(root, added)
    except (OSError, ValueError, LookupError, subprocess.SubprocessError) as error:
        return {}, LineProbe(root, (), type(error).__name__)


def review(root: Path, added: Mapping[str, set[int]], probe: LineProbe, *,
           complete: bool, reused: int = 0) -> dict[str, Any]:
    """Added lines that no test of this run executed, grouped by function."""
    if not added and not probe.reason:
        return {"status": "NOT_REQUIRED", "added_lines": 0, "unexecuted_lines": 0, "functions": []}
    if not probe.active or not complete:
        return {"status": "NOT_MEASURED", "added_lines": 0, "unexecuted_lines": 0, "functions": [],
                "reason": probe.reason or ("Tests en échec ou incomplets" if probe.active else "Mesure indisponible")}
    try:
        bodies = {path: function_lines((root / path).read_text(encoding="utf-8-sig"), path) for path in sorted(added)}
    except (OSError, SyntaxError, ValueError, RecursionError) as error:  # Never blocks a certificate.
        return {"status": "NOT_MEASURED", "added_lines": 0, "unexecuted_lines": 0, "functions": [],
                "reason": type(error).__name__}
    total = 0
    groups: dict[tuple[str, str], list[int]] = {}
    for path, body in bodies.items():
        lines = added[path]
        for line in sorted(lines & body.keys()):
            total += 1
            if line not in probe.seen[path]:
                groups.setdefault((path, body[line]), []).append(line)
    functions = [{"path": path, "function": name, "lines": lines} for (path, name), lines in groups.items()]
    return {"status": "PARTIAL" if reused else "MEASURED", "reused_modules": reused, "added_lines": total,
            "unexecuted_lines": sum(len(lines) for lines in groups.values()),
            "functions": sorted(functions, key=lambda row: (-len(row["lines"]), row["path"], row["lines"]))}


def _escape(text: str, *, value: bool = False) -> str:
    """Names come from the PR: they must not start another workflow command."""
    text = text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return text.replace(":", "%3A").replace(",", "%2C") if value else text


def _markdown(text: str) -> str:
    return "`" + re.sub(r"[`\r\n|<>]", "?", text)[:200] + "`"


def announce(report: Mapping[str, Any]) -> None:
    """Annotations on the PR and a summary table. Never changes a verdict."""
    rows = list(report["functions"])
    if report["status"] not in {"MEASURED", "PARTIAL"}:
        print(f"Added code: {report['status']} {report.get('reason', '')}")
        return
    print(f"Added code: {report['status']}, {report['unexecuted_lines']} of {report['added_lines']}",
          "added lines in functions not executed by these tests")
    if not rows or report["status"] == "PARTIAL":
        return  # Reused modules may cover them; the earlier run already said what was missing.
    for row in rows[:MAX_ANNOTATIONS]:
        print(f"::warning file={_escape(row['path'], value=True)},line={row['lines'][0]},"
              f"title=Code ajouté sans test::{len(row['lines'])} lignes de {_escape(row['function'])}"
              " ne sont exécutées par aucun test de ce certificat.")
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        table = [f"## Code ajouté qu'aucun test n'exécute : {report['unexecuted_lines']} lignes"
                 f" sur {report['added_lines']}", "",
                 "Signalement seulement, sans effet sur le verdict. Le code lancé dans un autre processus"
                 " ou un job spécialisé n'est pas vu.", "", "| Fichier | Fonction | Lignes |", "|---|---|---|"]
        table += [f"| {_markdown(row['path'])} | {_markdown(row['function'])} | {row['lines'][0]}"
                  f" ({len(row['lines'])}) |" for row in rows[:50]]
        with open(summary, "a", encoding="utf-8") as stream:
            stream.write("\n".join(table) + "\n")
