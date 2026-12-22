"""Doctor's single impact engine.

Graphify proposes dependencies; one AST import verifier (``static_imports``)
confirms them against the current source. Every impact question is a view of
this engine:

* ``source_view``    current-source reverse imports, no Graphify;
* ``graph_view``     Graphify candidates confirmed by the same AST verifier;
* ``consumer_view``  one target's static and dynamic consumer leads;
* ``change_view``    a Git diff plan combining the views above;
* ``tests``          test modules a committed diff can reach (``impact_tests``);
* ``analyze``        the default composition used by ``explain``.

All views are read-only: they never import application modules, rebuild
Graphify, start Qt or execute tests. Dynamic consumers are never inferred to
be absent merely because static imports have no matches.
"""
from __future__ import annotations

import ast
import subprocess
from collections import deque
from collections.abc import Callable, Container
from pathlib import Path
from typing import Any

VIEWS = ("auto", "source", "graph", "consumers", "change", "tests")

MAX_SOURCE_FILES = 1600
MAX_TOTAL_BYTES = 40 * 1024 * 1024
MAX_FILE_BYTES = 512 * 1024
MAX_CHANGED = 32
MAX_RESULTS = 160


def _tracked_python(root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "-z", "--", "*.py"], cwd=root,
        capture_output=True, timeout=15, check=False,
    )
    if result.returncode:
        raise RuntimeError("Could not enumerate Git-tracked Python sources")
    return sorted({row.decode("utf-8", "replace").replace("\\", "/")
                   for row in result.stdout.split(b"\0") if row})


def _safe_relative(root: Path, raw: str) -> str | None:
    if not isinstance(raw, str) or "\\" in raw or "\0" in raw:
        return None
    path = Path(raw)
    if path.is_absolute() or ".." in path.parts or path.suffix != ".py":
        return None
    selected = root / path
    if selected.is_symlink() or not selected.is_file():
        return None
    try:
        if not selected.resolve().is_relative_to(root):
            return None
    except (OSError, RuntimeError):
        return None
    return path.as_posix()


def _module_path(parts: list[str], available: Container[str]) -> str | None:
    if not parts or not all(part.isidentifier() for part in parts):
        return None
    stem = "/".join(parts)
    for path in (stem + ".py", stem + "/__init__.py"):
        if path in available:
            return path
    return None


class _ExistingFiles:
    """Container view of repository files present on disk (tracked or not)."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def __contains__(self, path: object) -> bool:
        return isinstance(path, str) and (self.root / path).is_file()


def static_imports(source: str, tree: ast.AST, available: Container[str]) -> tuple[list[tuple[str, int]], int, list[tuple[str, int]]]:
    """The engine's only AST import verifier.

    Returns ``(static, unresolved, dynamic)``: confirmed ``(module_path, line)``
    imports, the count of sites whose target cannot be resolved statically,
    and literal ``import_module``/``__import__`` candidates (never executed).
    """
    parent = source.removesuffix(".py").split("/")
    package = parent[:-1]  # Both foo/bar.py and foo/__init__.py live in foo
    found: set[tuple[str, int]] = set()
    dynamic: set[tuple[str, int]] = set()
    unresolved = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                target = _module_path(alias.name.split("."), available)
                if target and target != source:
                    found.add((target, node.lineno))
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                if node.level > len(package):
                    unresolved += 1
                    continue
                origin = package[:len(package) - node.level + 1]
            else:
                origin = []
            if node.module:
                origin += node.module.split(".")
            matches = []
            package_names = bool(node.module)
            for alias in node.names:
                submodule = None
                if alias.name != "*":
                    submodule = _module_path(origin + alias.name.split("."), available)
                if submodule:
                    matches.append(submodule)
                else:
                    package_names = True
            # ``from . import child`` depends on the child module only; any
            # other imported name (or a named module) depends on the package.
            target = _module_path(origin, available) if package_names else None
            if target:
                matches.append(target)
            for dest in matches:
                if dest != source:
                    found.add((dest, node.lineno))
            if not matches and node.level:
                unresolved += 1
        elif isinstance(node, ast.Call):
            name = node.func.id if isinstance(node.func, ast.Name) else (
                node.func.attr if isinstance(node.func, ast.Attribute) else "")
            if name in {"import_module", "__import__"}:
                unresolved += 1
                first = node.args[0] if node.args else next(
                    (arg.value for arg in node.keywords if arg.arg == "name"), None)
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    resolved = _module_path(first.value.split("."), available)
                    if resolved and resolved != source:
                        dynamic.add((resolved, node.lineno))
            elif name == "getattr":
                unresolved += 1
    return sorted(found), unresolved, sorted(dynamic)


def source_view(root: Path, changed_paths: list[str], *, depth: int = 2) -> dict[str, Any]:
    """Confirm static source imports by AST; return bounded reverse impact.

    No result can declare an unobserved module safe to delete. A graph from a
    previous SHA is not consulted, preventing misleading stale "PASS" results.
    """
    root = root.resolve()
    if depth not in {1, 2} or not 1 <= len(changed_paths) <= MAX_CHANGED:
        raise ValueError("Expected 1..32 paths and depth 1 or 2")
    requested = sorted(set(changed_paths))
    changed = [_safe_relative(root, raw) for raw in requested]
    invalid = [raw for raw, result in zip(requested, changed) if result is None]
    if invalid:
        return {
            "status": "BLOCKED", "reason": "Changed Python files are missing or unsafe",
            "invalid_paths": invalid[:MAX_CHANGED], "read_only": True,
            "tests_executed": False, "safe_to_delete": False,
        }
    changed = [path for path in changed if path is not None]
    tracked = _tracked_python(root)
    available = set(tracked)
    if any(path not in available for path in changed):
        return {
            "status": "REVIEW", "reason": "Untracked change paths require separate source review",
            "untracked": sorted(set(changed) - available),
            "read_only": True, "tests_executed": False, "safe_to_delete": False,
        }
    backwards: dict[str, list[tuple[str, int]]] = {}
    dynamic_backwards: dict[str, list[tuple[str, int]]] = {}
    budget = 0
    errors: list[dict[str, str]] = []
    inspected = 0
    dynamic_sites = 0
    for path in tracked[:MAX_SOURCE_FILES]:
        selected = root / path
        try:
            if selected.is_symlink() or not selected.is_file() or not selected.resolve().is_relative_to(root):
                raise ValueError("UNSAFE_SOURCE")
            size = selected.stat().st_size
            if size > MAX_FILE_BYTES or budget + size > MAX_TOTAL_BYTES:
                raise ValueError("SOURCE_BUDGET_EXCEEDED")
            budget += size
            tree = ast.parse(selected.read_text(encoding="utf-8-sig"), filename=path)
        except (OSError, UnicodeError, SyntaxError, ValueError) as exc:
            errors.append({"path": path, "reason": type(exc).__name__})
            continue
        inspected += 1
        deps, unresolved, dynamic = static_imports(path, tree, available)
        dynamic_sites += unresolved
        for target, line in deps:
            backwards.setdefault(target, []).append((path, line))
        for target, line in dynamic:
            dynamic_backwards.setdefault(target, []).append((path, line))

    reached = {path: 0 for path in changed}
    chain = deque(changed)
    evidence: list[dict[str, Any]] = []
    while chain:
        imported = chain.popleft()
        level = reached[imported]
        if level >= depth:
            continue
        for importer, line in sorted(backwards.get(imported, [])):
            next_depth = level + 1
            if importer in changed:
                continue
            if importer not in reached or next_depth < reached[importer]:
                reached[importer] = next_depth
                chain.append(importer)
            if len(evidence) < MAX_RESULTS:
                evidence.append({
                    "importer": importer, "imported": imported,
                    "line": line, "depth": next_depth,
                    "confidence": "CURRENT_SOURCE_AST_STATIC_IMPORT",
                })
    # Literal importlib/__import__ calls are source candidates, never
    # treated as successful imports or static edges for transitive traversal.
    dynamic_candidates = [
        {"importer": importer, "imported": target, "line": line,
         "confidence": "LITERAL_DYNAMIC_IMPORT_CALL_NOT_EXECUTED"}
        for target in changed
        for importer, line in sorted(dynamic_backwards.get(target, []))
        if importer != target
    ]
    consumers = sorted(({"path": path, "depth": level}
                        for path, level in reached.items() if path not in changed),
                       key=lambda item: (item["depth"], item["path"]))
    domains = sorted({"/".join(item["path"].split("/")[:3])
                      if item["path"].startswith("app/modules/")
                      else "/".join(item["path"].split("/")[:2])
                      for item in consumers})
    incomplete = (len(tracked) > MAX_SOURCE_FILES or bool(errors)
                  or len(evidence) >= MAX_RESULTS or len(consumers) > MAX_RESULTS
                  or len(dynamic_candidates) > MAX_RESULTS)
    return {
        "schema_version": 1, "kind": "doctor_source_reverse_impact",
        "status": "REVIEW" if incomplete else "SOURCE_CONFIRMED",
        "changed_files": changed, "depth": depth,
        "inspected_files": inspected, "tracked_files": len(tracked),
        "direct_consumers": sum(row["depth"] == 1 for row in consumers),
        "indirect_consumers": sum(row["depth"] == 2 for row in consumers),
        "consumer_files": consumers[:MAX_RESULTS],
        "import_evidence": evidence[:MAX_RESULTS],
        "literal_dynamic_import_candidates": dynamic_candidates[:MAX_RESULTS],
        "literal_dynamic_import_candidate_count": len(dynamic_candidates),
        "affected_domains": domains[:MAX_RESULTS],
        "potential_dynamic_import_sites": dynamic_sites,
        "source_errors": errors[:32], "truncated": incomplete,
        "read_only": True, "tests_executed": False, "graph_rebuilt": False,
        "safe_to_delete": False, "runtime_coverage_proven": False,
        "limits": "Static imports are source-confirmed; literal importlib calls are unexecuted candidate consumers. Two levels, 1600 files/40 MiB. Reflective Qt receivers, plugins and external users remain unknown.",
    }


def file_imports(root: Path, relative: str, tree: ast.AST) -> list[str]:
    """Current internal imports of one parsed file, via the single verifier."""
    static, _unresolved, _dynamic = static_imports(relative, tree, _ExistingFiles(root))
    return list(dict.fromkeys(target for target, _line in sorted(static, key=lambda row: row[1])))


def graph_view(root: Path, paths: list[str], *, symbol: str | None = None,
               depth: int = 1) -> dict[str, Any]:
    """Graphify candidates, each confirmed by ``static_imports`` on current source."""
    from tools import agent
    from tools.agent_graph import reverse_impact

    try:
        # agent._internal_imports delegates to file_imports (single verifier).
        return reverse_impact(
            root, list(paths), symbol=symbol, depth=depth,
            imports_resolver=agent._internal_imports, symbols_resolver=agent._python_symbols,
            impact_resolver=agent.impact_payload,
        )
    except ValueError as exc:
        raise agent.AgentConfigError(str(exc)) from exc


def consumer_view(root: Path, target: str) -> dict[str, Any]:
    """One target's graph-confirmed consumers plus dynamic leads to review."""
    from .consumer_sites import inspect_consumer_sites
    return inspect_consumer_sites(root, target)


def change_view(root: Path, *, base_ref: str,
                cost_reports: list[Path] | None = None) -> dict[str, Any]:
    """Impact of a Git diff: source and graph views plus targeted tests."""
    from .change_intelligence import build_change_plan
    return build_change_plan(root, base_ref=base_ref, cost_reports=cost_reports)


def analyze(root: Path, paths: list[str], *, view: str = "auto", depth: int = 2,
            symbol: str | None = None, base_ref: str = "HEAD",
            graph_status: Callable[[Path], dict[str, Any]] | None = None) -> dict[str, Any]:
    """Answer an impact question with the requested view.

    ``auto`` always runs the source view and adds the graph view only when the
    Graphify cache matches the current tree, so a stale graph never decides.
    """
    if view not in VIEWS:
        raise ValueError(f"Unknown impact view: {view}")
    if view == "source":
        return source_view(root, paths, depth=depth)
    if view == "graph":
        return graph_view(root, paths, symbol=symbol, depth=min(depth, 2))
    if view == "consumers":
        if len(paths) != 1:
            raise ValueError("The consumers view expects exactly one path")
        return consumer_view(root, paths[0])
    if view == "change":
        return change_view(root, base_ref=base_ref)
    if view == "tests":
        from .impact_tests import tests_view
        return tests_view(root, base_ref=base_ref)
    python = [path for path in paths if path.endswith(".py")]
    if not python:
        return {"schema_version": 1, "kind": "doctor_impact", "view": "auto",
                "status": "NOT_REQUIRED", "reason": "No Python path to analyze.",
                "source": None, "graph": None, "safe_to_delete": False}
    source = source_view(root, python, depth=depth)
    if graph_status is None:
        from .architecture import graph_status
    graph_state = graph_status(root)
    graph: dict[str, Any] | None = None
    if graph_state.get("status") == "PASS":
        graph = graph_view(root, python, symbol=symbol, depth=min(depth, 2))
    statuses = {source.get("status"), (graph or {}).get("status")}
    status = "BLOCKED" if "BLOCKED" in statuses else (
        "CONFIRMED" if source.get("status") == "SOURCE_CONFIRMED"
        and (graph is None or graph.get("status") == "PASS") else "REVIEW")
    return {
        "schema_version": 1, "kind": "doctor_impact", "view": "auto",
        "status": status, "paths": python, "depth": depth,
        "source": source,
        "graph": graph if graph is not None else {
            "status": graph_state.get("status"), "reason": graph_state.get("reason"),
            "rebuild_command": graph_state.get("rebuild_command")},
        "read_only": True, "tests_executed": False, "graph_rebuilt": False,
        "safe_to_delete": False,
        "limits": "Graphify proposes, current-source AST confirms. Reflective Qt receivers, plugins and external users remain unknown.",
    }
