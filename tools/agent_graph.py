from __future__ import annotations

"""Bounded reverse impact over the canonical Doctor/Graphify cache.

Graph relationships are candidates, not evidence of runtime binding. Only
current Python source confirms file dependencies. Inferred uses require
a direct import and an exact source reference; symbol precision stays advisory. No graph generation or repository-wide source scan.
"""
import ast
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Callable

from tools.atlas_doctor_lib import architecture as graph_architecture

MAX_FILES = 100
RELATIONS = {"imports", "imports_from", "re_exports", "calls", "inherits", "references", "uses"}


def _source_path(root: Path, value: Any) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        return None
    try:
        resolved = (root / path).resolve()
        relative = resolved.relative_to(root).as_posix()
    except (OSError, ValueError):
        return None
    return relative if resolved.is_file() and resolved.suffix == ".py" else None



def _explicit_use_line(tree: ast.Module, module: str, symbol: str, line: int) -> int | None:
    """Prove a narrow source reference; never infer dynamic or lexical bindings."""
    definitions = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    scopes = (*definitions, ast.Module)
    complex_scopes = (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
    nodes = list(ast.walk(tree))
    parents = {child: node for node in nodes for child in ast.iter_child_nodes(node)}
    imports, loads = [], []
    for node in nodes:
        if isinstance(node, ast.Name) and node.id == symbol:
            if not isinstance(node.ctx, ast.Load):
                return None
            if node.lineno == line:
                loads.append(node)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for name in node.names:
                if name.name == "*":
                    return None
                if (name.asname or name.name.split(".")[0]) == symbol:
                    if not (isinstance(node, ast.ImportFrom) and node.level == 0
                            and node.module == module and name.name == symbol):
                        return None
                    imports.append(node)
        elif isinstance(node, ast.arg) and node.arg == symbol:
            return None
        elif isinstance(node, (*definitions, ast.ExceptHandler, ast.MatchAs, ast.MatchStar,
                               ast.TypeVar, ast.ParamSpec, ast.TypeVarTuple)) and node.name == symbol:
            return None
        elif isinstance(node, ast.MatchMapping) and node.rest == symbol:
            return None
        elif isinstance(node, (ast.Global, ast.Nonlocal)) and symbol in node.names:
            return None
    if len(loads) != 1:
        return None

    def enclosing_scope(node: ast.AST) -> ast.AST:
        while not isinstance(node, scopes):
            node = parents[node]
        return node

    import_scopes = {enclosing_scope(node) for node in imports}
    current = loads[0]
    while current in parents:
        parent = parents[current]
        if isinstance(parent, complex_scopes):
            return None
        if isinstance(parent, scopes) and current in parent.body and parent in import_scopes:
            # A local import shadows an outer binding, even if it is later
            # or conditional. Only direct preceding statements count.
            if isinstance(parent, ast.ClassDef):
                return None
            anchors = [node.lineno for node in imports if node in parent.body
                       and node.end_lineno < line and parent.body.index(node) < parent.body.index(current)]
            return max(anchors, default=None)
        current = parent
    return None


def reverse_impact(
    root: Path, paths: list[str], *,
    imports_resolver: Callable[[Path, str], list[str]],
    symbols_resolver: Callable[[Path, str], list[dict[str, Any]]],
    impact_resolver: Callable[[Path, list[str]], dict[str, Any]],
    symbol: str | None = None, depth: int = 1,
) -> dict[str, Any]:
    root = root.resolve()
    if depth not in (1, 2):
        raise ValueError("reverse impact depth must be 1 or 2")
    requested = sorted(set(paths))
    graph = graph_architecture.graph_status(root)
    payload: dict[str, Any] = {
        "schema_version": 1, "kind": "reverse_impact", "status": "REVIEW",
        "read_only": True, "paths": requested, "symbol": symbol, "depth": depth,
        "graph": graph, "direct_dependencies": {}, "reverse_dependencies": {},
        "impacted_files": [], "confirmed_relationships": [],
        "unconfirmed_relationships": [], "source_errors": [],
        "scopes": [], "recommended_tests": [],
        "source_files_parsed": 0, "truncated": False,
        "coverage": "Graph candidates confirmed against current Python imports; not a complete runtime consumer inventory.",
        "symbol_precision": "MODULE_DEPENDENCY_ONLY" if symbol else "FILE_IMPORTS",
        "next_action": "Confirm consumers, contracts and Atlas Integrity before structural edits.",
    }
    if graph["status"] != "PASS":
        payload["reason"] = graph.get("reason", "Current Graphify cache required.")
        return payload
    normalized = [_source_path(root, path) for path in requested]
    if None in normalized or len(requested) > MAX_FILES:
        payload["reason"] = "Expected at most 100 existing repository Python files."
        return payload
    requested = sorted(set(normalized))
    payload["paths"] = requested
    if symbol:
        if len(requested) != 1 or symbol not in {
            row["name"] for row in symbols_resolver(root, requested[0])
        }:
            payload["reason"] = "Symbol must identify a current top-level definition in one requested file."
            return payload
    # graph_status already validates actual nodes/links and HEAD/worktree provenance.
    content = Path(graph["graph"]).read_bytes()
    if hashlib.sha256(content).hexdigest() != graph["graph_signature"]:
        payload["reason"] = "Graph changed during impact inspection; retry with a current cache."
        return payload
    raw = json.loads(content.decode("utf-8"))
    nodes = {node["id"]: node for node in raw["nodes"]}
    candidate_edges: dict[str, list[tuple[str, dict[str, Any], dict[str, Any]]]] = {}
    source_paths: dict[str, str | None] = {}

    def node_path(value: Any) -> str | None:
        if not isinstance(value, str):
            return None
        if value not in source_paths:
            source_paths[value] = _source_path(root, value)
        return source_paths[value]
    for edge in raw["links"]:
        if edge.get("relation") not in RELATIONS:
            continue
        source, target = nodes[edge["source"]], nodes[edge["target"]]
        first = node_path(source.get("source_file"))
        second = node_path(target.get("source_file"))
        if first and second and first != second:
            candidate_edges.setdefault(second, []).append((first, edge, target))
    imports: dict[str, list[str]] = {}
    trees: dict[str, ast.Module | None] = {}

    def current_tree(path: str) -> ast.Module | None:
        if path not in trees:
            trees[path] = None
            try:
                # The impact search is bounded by file count and source size.
                with (root / path).open("rb") as source:
                    data = source.read(512 * 1024 + 1)
                if len(data) <= 512 * 1024:
                    trees[path] = ast.parse(data.decode("utf-8-sig"), filename=path)
            except (OSError, UnicodeError, SyntaxError):
                pass  # No proof leaves the relationship under REVIEW.
        return trees[path]

    def current_use(consumer: str, dependency: str, row: dict[str, Any], node: dict[str, Any]) -> int | None:
        name = row["symbol_candidate"]
        location = row["source_location"]
        if node.get("_origin") != "ast" or not isinstance(name, str) or not isinstance(location, str):
            return None
        name = name.removesuffix("()")
        match = re.fullmatch(r"L([1-9][0-9]{0,7})", location)
        module = Path(dependency).with_suffix("").parts
        if not match or not name.isidentifier() or not all(part.isidentifier() for part in module):
            return None
        if module[-1] == "__init__":
            return None
        source, target = current_tree(consumer), current_tree(dependency)
        if source is None or target is None:
            return None
        definitions = [n for n in target.body
                       if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == name]
        if len(definitions) != 1 or node.get("source_location") != f"L{definitions[0].lineno}":
            return None
        return _explicit_use_line(source, ".".join(module), name, int(match[1]))

    def current_imports(path: str) -> list[str]:
        if path not in imports:
            try:
                imports[path] = imports_resolver(root, path)
            except RuntimeError as exc:
                imports[path] = []
                payload["source_errors"].append({"path": path, "reason": str(exc)})
        return imports[path]

    for path in requested:
        payload["direct_dependencies"][path] = current_imports(path)
    covered = {node_path(node.get("source_file")) for node in nodes.values()}
    missing = sorted(set(requested) - covered)
    if missing:
        payload["missing_graph_paths"] = missing
        payload["source_files_parsed"] = len(imports)
        payload["reason"] = "Graph coverage is missing requested files; absence is not evidence of zero consumers."
        return payload
    impacted = set(requested)
    frontier = set(requested)
    examined = set(requested)
    seen_edges: set[tuple[str, ...]] = set()
    for distance in range(1, depth + 1):
        following: set[str] = set()
        for target_file in sorted(frontier):
            for consumer, edge, target in sorted(candidate_edges.get(target_file, []), key=lambda row: row[0]):
                if symbol and distance == 1 and target.get("label", "").removesuffix("()") != symbol:
                    continue
                key = consumer, target_file, str(edge.get("relation"))
                if edge.get("relation") == "uses":
                    # One valid use must not hide a different unproved use.
                    key += (str(edge.get("source_location")), str(target.get("label")),
                            str(target.get("source_location")), str(edge.get("confidence")), str(edge.get("_origin")))
                if key in seen_edges:
                    continue
                seen_edges.add(key)
                if consumer not in examined:
                    if len(examined) >= MAX_FILES:
                        payload["truncated"] = True
                        continue
                    examined.add(consumer)
                row = {"consumer": consumer, "dependency": target_file,
                       "relation": edge.get("relation"), "distance": distance,
                       "symbol_candidate": target.get("label"),
                       "consumer_symbol_candidate": nodes[edge["source"]].get("label"),
                       "source_location": edge.get("source_location")}
                extracted = edge.get("_origin") == "ast" and edge.get("confidence") == "EXTRACTED"
                import_line = None
                if (not symbol and edge.get("_origin") == "ast" and edge.get("confidence") == "INFERRED"
                        and edge.get("relation") == "uses" and target_file in current_imports(consumer)):
                    import_line = current_use(consumer, target_file, row, target)
                if (extracted and target_file in current_imports(consumer)) or import_line is not None:
                    row["evidence"] = "CURRENT_PYTHON_IMPORT"
                    if import_line is not None:
                        row["evidence"] = "CURRENT_PYTHON_IMPORT_AND_USE"
                        row["import_line"] = import_line
                    payload["confirmed_relationships"].append(row)
                    values = payload["reverse_dependencies"].setdefault(target_file, [])
                    if consumer not in values:
                        values.append(consumer)
                    if consumer not in impacted:
                        following.add(consumer)
                    impacted.add(consumer)
                else:
                    row["reason"] = "Graph binding not confirmed by a current Python import."
                    payload["unconfirmed_relationships"].append(row)
        frontier = following
    payload["impacted_files"] = sorted(impacted)
    impact = impact_resolver(root, payload["impacted_files"])
    payload["scopes"] = impact["scopes"]
    payload["recommended_tests"] = impact["recommended_tests"]
    payload["source_files_parsed"] = len(imports)
    payload["ownership_review_paths"] = sorted({
        path for path in [*impact["unowned_paths"], *impact["ambiguous_paths"]]
        if path in requested
    })
    payload["unowned_consumer_paths"] = sorted(set(impact["unowned_paths"]) - set(requested))
    payload["ambiguous_consumer_paths"] = sorted(set(impact["ambiguous_paths"]) - set(requested))
    review = bool(symbol or payload["unconfirmed_relationships"] or payload["source_errors"]
                  or payload["truncated"] or payload["ownership_review_paths"])
    payload["status"] = "REVIEW" if review else "PASS"
    payload["reason"] = "Bounded file import evidence collected; inspect limits and unconfirmed candidates."
    return payload
