"""Allowed links between app modules, counted for the static-debt ratchet.

A module may import shared code, and only the public files of the modules listed
for it. Shared code imports no module. ``docs/architecture.md`` explains the
table in plain words; change both together.
"""
from __future__ import annotations

import ast
import re

RULE = "module-forbidden-link"
_E = "app/modules/encyclopedia/"
# First match wins. A file matching nothing is shared code.
MODULES: tuple[tuple[str, str], ...] = (
    ("réseau", r"app/network/|app/ui/network_bridge"),
    ("distribution", r"app/distribution/"),
    ("organizer", r"app/(macros|input)/|app/pages/organizer"),
    ("carte", r"app/cartography/|app/services/maps/|app/ui/(map_canvas|world_scan)"),
    ("socle", r"app/(core|ui|windows)/"),
    ("guides", r"guide|adventure_route|shared_manual"),
    ("succès", r"achievement"),
    ("quêtes", r"quest"),
    ("almanax", r"almanax"),
    ("crafts", r"craft"),
    ("stuffs", r"app/pages/equipment"),
    ("accueil", r"app/pages/home"),
    ("personnages", r"character"),
)
# Module -> modules whose public files (and data models) it may import.
ALLOWED: dict[str, frozenset[str]] = {
    "guides": frozenset({"quêtes", "succès"}),
    "succès": frozenset({"quêtes"}),
    "réseau": frozenset({"quêtes", "succès"}),
    "personnages": frozenset({"quêtes", "succès", "guides", "réseau"}),
    "accueil": frozenset({"quêtes", "succès", "guides", "réseau", "personnages"}),
    "organizer": frozenset({"personnages"}),
}
PUBLIC: dict[str, frozenset[str]] = {
    "quêtes": frozenset({
        "app/quest_catalog.py", "app/quest_source_index.py", "app/services/quest_character_cache.py",
        _E + "providers/quest_provider.py", _E + "services/quest_progress_service.py"}),
    "succès": frozenset({
        _E + "providers/achievement_provider.py", _E + "providers/memory_bound_achievement_provider.py",
        _E + "services/memory_bound_achievement_progress_service.py",
        _E + "services/serialized_achievement_progress_service.py"}),
    "guides": frozenset({
        _E + "providers/guide_provider.py", _E + "services/guide_progress_service.py",
        _E + "services/guide_ultime_manual_runtime_service.py"}),
    "réseau": frozenset({"app/network/contracts.py", "app/network/character_runtime_state.py"}),
    "personnages": frozenset({"app/services/character_order_service.py",
                              "app/services/character_data_service.py"}),
}
# These files assemble the modules (startup, pages, developer tools).
_ASSEMBLY = re.compile(
    r"(main|launch)\.py$|app/(session_manager\w*|startup_\w+|preload|dev_runtime)\.py$"
    r"|app/pages/dev_ui_page\.py$|.*/__init__\.py$|" + _E + r"tools/|" + _E + r"views/(memory_bound_)?encyclopedia_page\.py$")
_DOTTED = re.compile(r"app(\.\w+)+")


def module_of(path: str) -> str:
    return next((name for name, pattern in MODULES if re.search(pattern, path)), "socle")


def _file(name: str, files: frozenset[str]) -> str:
    base = name.replace(".", "/")
    return next((path for path in (base + ".py", base + "/__init__.py") if path in files), "")


def _exports(tree: ast.AST) -> dict[str, str]:
    """Names a package re-exports, eagerly or through its lazy tables."""
    found: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for alias in node.names:
                found[(alias.asname or alias.name).removeprefix("Real")] = node.module
        elif isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                first = value.elts[0] if isinstance(value, ast.Tuple) and value.elts else value
                if (isinstance(key, ast.Constant) and isinstance(key.value, str)
                        and isinstance(first, ast.Constant) and isinstance(first.value, str)):
                    found[key.value] = first.value
    return found


def imports(path: str, trees: dict[str, ast.AST]) -> set[str]:
    """Repository files a source names: imports, local ones included, and dotted strings."""
    files = frozenset(trees)
    package = path.split("/")[:-1]
    found: set[str] = set()
    for node in ast.walk(trees[path]):
        if isinstance(node, ast.Import):
            found.update(_file(alias.name, files) for alias in node.names)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and _DOTTED.fullmatch(node.value):
            found.add(_file(node.value, files))
        elif isinstance(node, ast.ImportFrom):
            parts = package[:len(package) - node.level + 1] if node.level else []
            base = ".".join([*parts, *([node.module] if node.module else [])])
            target = _file(base, files)
            exported = _exports(trees[target]) if target.endswith("/__init__.py") else {}
            for alias in node.names:
                found.add(_file(f"{base}.{alias.name}", files)
                          or _file(exported.get(alias.name, ""), files) or target)
    return found - {"", path}


def forbidden_links(sources: dict[str, str]) -> dict[str, list[str]]:
    """Return ``source -> forbidden targets`` for the given app sources."""
    trees: dict[str, ast.AST] = {path: ast.parse(text, filename=path) for path, text in sources.items()}
    result: dict[str, list[str]] = {}
    for path in trees:
        if _ASSEMBLY.match(path):
            continue
        source = module_of(path)
        bad = []
        for target in imports(path, trees):
            owner = module_of(target)
            if owner in {source, "socle"}:
                continue
            public = target.startswith(_E + "models/") or target in PUBLIC.get(owner, ())
            if owner not in ALLOWED.get(source, ()) or not public:
                bad.append(target)
        if bad:
            result[path] = sorted(bad)
    return result
