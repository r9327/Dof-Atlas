"""The versioned registry of tests: what each one protects, costs, caught, and its verdict.

``docs/audits/tests/registry`` holds one JSON per module (split below 1,000
lines), one test per line. Readers such as Doctor only need :func:`load`:

* ``test_files["tests.test_x"]`` gives the measured cost and the application
  files really executed by that test module;
* ``tests["tests.test_x.Class.test"]`` gives verdict, proof, cost and history.

The registry is measured evidence of a past commit. A caller may use it to
order or ADD tests, never to leave one out: an absent file or test is unknown,
not unrelated.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from tools.test_audit import measure
from tools.test_audit.runner import ROOT

REGISTRY = ROOT / "docs" / "audits" / "tests" / "registry"
VERDICTS = ("garder", "fusionner", "réécrire", "supprimer", "à mesurer")
MAX_LINES = 900
UNMEASURED = {"verdict": "à mesurer", "reason": "Ajouté depuis la dernière mesure."}


def load(folder: Path = REGISTRY) -> dict[str, dict[str, Any]]:
    """Every part merged: ``{"tests": {...}, "test_files": {...}}``; empty when absent."""
    merged: dict[str, dict[str, Any]] = {"tests": {}, "test_files": {}}
    for path in sorted(folder.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("kind") != "test_registry" or payload.get("schema_version") != 1:
            raise ValueError(f"Unknown registry format: {path.name}")
        for key in merged:
            for name, row in payload[key].items():
                if name in merged[key]:
                    raise ValueError(f"{name} is registered twice")
                merged[key][name] = {**row, "module": payload["module"]}
    return merged


def tests_executing(registry: dict[str, dict[str, Any]], paths: list[str]) -> dict[str, float]:
    """Test modules measured as running one of these files, with their cost in seconds."""
    wanted = set(paths)
    return {name: row["seconds"] for name, row in registry["test_files"].items() if wanted & set(row["executes"])}


def _lines(rows: dict[str, Any]) -> str:
    body = ",\n".join(f"  {json.dumps(name, ensure_ascii=False)}: {json.dumps(row, ensure_ascii=False)}"
                      for name, row in sorted(rows.items()))
    return "{\n" + body + "\n }" if rows else "{}"


def _parts(tests: dict[str, dict[str, Any]], files: list[str]) -> list[list[str]]:
    """Consecutive test files, never split, each part below the line limit."""
    size = Counter(name.split(".")[1] for name in tests)
    parts: list[list[str]] = [[]]
    used = 0
    for name in sorted(files):
        lines = 1 + size[name.split(".")[1]]
        if parts[-1] and used + lines > MAX_LINES:
            parts.append([])
            used = 0
        parts[-1].append(name)
        used += lines
    return parts


def write(registry: dict[str, dict[str, Any]], folder: Path = REGISTRY) -> list[Path]:
    """One file per module, deterministic; files of vanished modules are removed."""
    modules: dict[str, list[str]] = defaultdict(list)
    for name, row in registry["test_files"].items():
        modules[row["module"]].append(name)
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for module, files in sorted(modules.items()):
        inside = {name: row for name, row in registry["tests"].items() if ".".join(name.split(".")[:2]) in set(files)}
        parts = _parts(inside, files)
        for number, part in enumerate(parts, 1):
            keep = set(part)
            path = folder / (f"{module}.{number}.json" if len(parts) > 1 else f"{module}.json")
            tests = {name: {key: value for key, value in row.items() if key != "module"}
                     for name, row in inside.items() if ".".join(name.split(".")[:2]) in keep}
            costs = {name: {key: value for key, value in registry["test_files"][name].items() if key != "module"}
                     for name in part}
            path.write_text('{\n "schema_version": 1,\n "kind": "test_registry",\n'
                            f' "module": {json.dumps(module)},\n "test_files": {_lines(costs)},\n'
                            f' "tests": {_lines(tests)}\n}}\n', encoding="utf-8", newline="\n")
            written.append(path)
    for path in set(folder.glob("*.json")) - set(written):
        path.unlink()
    return written


def current_tests(root: Path = ROOT) -> dict[str, set[str]]:
    """``{"tests.test_x": {full test ids}}`` declared in the tree."""
    return {f"tests.{path.stem}": {f"tests.{path.stem}.{name}" for name in measure.test_bodies(path)}
            for path in sorted((root / "tests").glob("test_*.py"))}


def drift(registry: dict[str, dict[str, Any]], current: dict[str, set[str]]) -> tuple[set[str], set[str]]:
    """(tests of the tree without an entry, entries whose test is gone)."""
    declared = set().union(*current.values()) if current else set()
    gone = {name for name, row in registry["tests"].items() if name not in declared
            and not (row.get("inherited") and ".".join(name.split(".")[:2]) in current)}
    return declared - registry["tests"].keys(), gone


def sync(registry: dict[str, dict[str, Any]], current: dict[str, set[str]]) -> dict[str, int]:
    """Add new tests as unmeasured and drop vanished ones; measured rows never change."""
    new, gone = drift(registry, current)
    for name in gone:
        del registry["tests"][name]
    for name in new:
        registry["tests"][name] = dict(UNMEASURED)
    vanished = registry["test_files"].keys() - current.keys()
    for name in vanished:
        del registry["test_files"][name]
    unknown = {name for name in current if current[name] and name not in registry["test_files"]}
    scopes = measure.owners([name.replace(".", "/") + ".py" for name in unknown]) if unknown else {}
    for name in unknown:
        scope = scopes[name.replace(".", "/") + ".py"]
        registry["test_files"][name] = {
            "seconds": 0.0, "executes": [], "module": "quality_ci" if scope == "unowned" else scope}
    return {"added": len(new), "removed": len(gone)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lire ou mettre à jour le registre des tests.")
    parser.add_argument("action", choices=("status", "sync"))
    args = parser.parse_args(argv)
    registry = load()
    if args.action == "sync":
        change = sync(registry, current_tests())
        write(registry)
        print(json.dumps(change))
        return 0
    new, gone = drift(registry, current_tests())
    print(json.dumps({"tests": len(registry["tests"]), "unregistered": len(new), "gone": len(gone),
                      "verdicts": Counter(row["verdict"] for row in registry["tests"].values())}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
