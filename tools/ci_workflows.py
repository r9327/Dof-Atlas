"""Static check: no workflow names a file, module or test that does not exist.

Reads tracked files only and executes nothing. Names built at run time and data
files produced by a job are out of reach. docs/performance/ci-workflows.md must
list every workflow, so the map cannot go stale silently.
"""
from __future__ import annotations

import argparse
import ast
import fnmatch
import json
from pathlib import Path, PurePosixPath
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ".github/workflows"
MAP = "docs/performance/ci-workflows.md"

_CODE_PATH = re.compile(
    r"(?<![\w./*$}-])(?:\./)?((?:app|scripts|tests|tools|\.github)/[\w./-]+\.(?:py|ps1|sh|bat|ya?ml))(?![\w*])"
)
_REQUIREMENTS = re.compile(r"(?<![\w./-])(requirements[\w-]*\.txt)\b")
_MODULE = re.compile(r"(?<![\w./\\-])((?:tests\.test_|(?:tools|scripts)\.(?=[a-z_]))\w+(?:\.\w+)*)(?![\w*/])")
_IMPORT = re.compile(
    r"(?:-m|\bfrom|\bimport|--hidden-import|--exclude-module)\s+((?:app|scripts|tests|tools)(?:\.\w+)+)"
)
_TEST_FILE = re.compile(r"(?:-p\s+[\"']?|[\"'])(test_[\w*?]*\.py)")
_FILTER_KEY = re.compile(r"^(\s*)paths(?:-ignore)?:\s*$")
_FILTER_ITEM = re.compile(r"^(\s*)-\s+[\"']?!?([^\"'#\s]+)")


def tracked_files(root: Path) -> set[str]:
    output = subprocess.run(["git", "ls-files", "-z"], cwd=root, check=True, capture_output=True).stdout
    return {name for name in output.decode("utf-8").split("\0") if name}


def _glob(pattern: str) -> re.Pattern[str]:
    """GitHub path filter: `*` stops at a slash, `**` does not."""
    parts = re.split(r"(\*\*/|\*\*|\*|\?)", pattern)
    table = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}
    return re.compile("".join(table.get(part, re.escape(part)) for part in parts) + r"\Z")


def _members(source: str) -> dict[str, tuple[set[str], bool]]:
    """Class -> (own names, True when a base class may add others)."""
    return {
        node.name: (
            {item.name for item in node.body if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))},
            any(ast.unparse(base).split(".")[-1] not in {"TestCase", "IsolatedAsyncioTestCase"} for base in node.bases),
        )
        for node in ast.walk(ast.parse(source)) if isinstance(node, ast.ClassDef)
    }


def _module_error(name: str, files: set[str], root: Path) -> str | None:
    parts = name.split(".")
    for size in range(len(parts), 1, -1):
        path = "/".join(parts[:size])
        if f"{path}.py" in files:
            break
        if any(known.startswith(f"{path}/") for known in files):
            return None if size == len(parts) else "module not found"
    else:
        return "module not found"
    rest = parts[size:]
    if not rest or parts[0] != "tests":
        return None
    classes = _members((root / f"{path}.py").read_text(encoding="utf-8"))
    if rest[0] not in classes:
        return "test class not found"
    names, inherits = classes[rest[0]]
    if len(rest) > 1 and rest[1] not in names and not inherits:
        return "test method not found"
    return None


def dead_references(text: str, files: set[str], root: Path = ROOT) -> list[tuple[int, str, str]]:
    """(line, reference, reason) for each reference that leads nowhere."""
    found: list[tuple[int, str, str]] = []
    filter_indent: int | None = None
    for number, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("#") or not line.strip():
            continue
        key = _FILTER_KEY.match(line)
        if key:
            filter_indent = len(key[1])
            continue
        if filter_indent is not None:
            item = _FILTER_ITEM.match(line)
            if item and len(item[1]) >= filter_indent:
                if not any(map(_glob(item[2]).match, files)):
                    found.append((number, item[2], "path filter matches no file"))
                continue
            filter_indent = None
        posix = re.sub(r"\\(?=\w)", "/", line)  # PowerShell paths
        for match in (*_CODE_PATH.finditer(posix), *_REQUIREMENTS.finditer(line)):
            if match[1] not in files:
                found.append((number, match[1], "file not found"))
        for name in dict.fromkeys(m[1] for regex in (_MODULE, _IMPORT) for m in regex.finditer(line)):
            reason = _module_error(name, files, root)
            if reason:
                found.append((number, name, reason))
        for match in _TEST_FILE.finditer(line):
            if not any(name.startswith("tests/") and fnmatch.fnmatchcase(PurePosixPath(name).name, match[1])
                       for name in files):
                found.append((number, match[1], "test pattern matches no file"))
    return found


def check(root: Path = ROOT) -> list[dict[str, object]]:
    files = tracked_files(root)
    workflows = sorted(name for name in files if re.fullmatch(rf"{re.escape(WORKFLOWS)}/[^/]+\.ya?ml", name))
    errors: list[dict[str, object]] = [
        {"file": name, "line": line, "reference": reference, "reason": reason}
        for name in workflows
        for line, reference, reason in dead_references((root / name).read_text(encoding="utf-8"), files, root)
    ]
    present = {PurePosixPath(name).name for name in workflows}
    listed: dict[str, int] = {}
    if MAP in files:
        for number, line in enumerate((root / MAP).read_text(encoding="utf-8").splitlines(), 1):
            row = re.match(r"\| `([\w.-]+\.ya?ml)` \|", line)
            if row:
                listed.setdefault(row[1], number)
    errors += [{"file": MAP, "line": 1, "reference": name, "reason": "workflow missing from the map"}
               for name in sorted(present - set(listed))]
    errors += [{"file": MAP, "line": listed[name], "reference": name, "reason": "mapped workflow does not exist"}
               for name in sorted(set(listed) - present)]
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("check",))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    errors = check()
    if args.json:
        print(json.dumps({"status": "FAIL" if errors else "PASS", "errors": errors}, ensure_ascii=False, indent=2))
    else:
        for error in errors:
            print(f"{error['file']}:{error['line']}: {error['reason']}: {error['reference']}")
        print(f"Workflow references: {'FAIL' if errors else 'PASS'} ({len(errors)} error(s))")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
