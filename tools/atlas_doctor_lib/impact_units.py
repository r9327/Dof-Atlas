"""Function-level source index used by the tests view of the impact engine.

A *unit* is one function body, or the module level of one file. A function
is live only when live code names it; a file is loaded only when live code
imports or launches it. Names are matched without types, so the result is an
over-approximation: too many live functions, never knowingly too few.

Imports are resolved by ``impact_engine.static_imports``, the only verifier.
Nothing is imported, executed or written.
"""
from __future__ import annotations

import ast
import hashlib
import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

from .impact_engine import _module_path, static_imports

FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
IDENTIFIER = re.compile(r"[A-Za-z_]\w*")
DOTTED_MODULE = re.compile(r"(?<![\w./])[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+")
PYTHON_PATH = re.compile(r"[\w\-./]*[\w\-]\.py\b")
IMPORT_IN_TEXT = re.compile(r"\b(?:from|import)\s+([\w.]+)")
FILE_TOKEN = re.compile(r"[\w.\-]+")
CAMEL_CASE = re.compile(r"[a-z]+[A-Z]\w*")
QT_CLASS = re.compile(r"Q[A-Z]")
# Code able to run other repository code by name or by path.
LAUNCHERS = frozenset({
    "subprocess", "runpy", "QProcess", "Popen", "spec_from_file_location",
    "import_module", "__import__", "multiprocessing", "run_module", "run_path",
    "exec", "compile",
})
MODULE_LOADERS = frozenset({
    "import_module", "__import__", "spec_from_file_location", "run_path", "run_module",
})
SCANNERS = frozenset({"rglob", "glob", "iterdir", "walk", "scandir", "listdir"})
TEXT_READERS = frozenset({"read_text", "read_bytes", "open"})
SOURCE_READERS = frozenset({"getsource", "getsourcelines", "getsourcefile", "findsource"})
PLAIN_BASES = frozenset({
    "object", "Exception", "ValueError", "RuntimeError", "TestCase", "Enum",
    "StrEnum", "Protocol", "NamedTuple", "TypedDict",
})
MAX_NAME_TEXT = 200


class Reach(NamedTuple):
    files: set[str]
    names: set[str]
    imported: set[str]
    units: list["Unit"]


@dataclass(slots=True)
class Unit:
    """What one function body, or one module level (``name`` None), refers to."""
    path: str
    name: str | None
    names: set[str] = field(default_factory=set)
    imported: set[str] = field(default_factory=set)
    loads: set[str] = field(default_factory=set)
    reads: set[str] = field(default_factory=set)
    tokens: set[str] = field(default_factory=set)
    scans: bool = False
    opaque: bool = False
    reads_source: bool = False
    reads_files: bool = False


def _base_names(node: ast.ClassDef) -> list[str]:
    return [getattr(b, "attr", None) or getattr(b, "id", "") for b in node.bases]


def _split(tree: ast.Module) -> Iterator[tuple[str | None, bool, list[ast.AST]]]:
    """Yield ``(function name, is method, nodes)``; the module level comes first.

    Decorators and defaults run where the function is defined, so they belong
    to the enclosing unit. A nested function is its own unit.
    """
    pending: list[tuple[str | None, bool, list[ast.stmt]]] = [(None, False, tree.body)]
    while pending:
        name, method, body = pending.pop()
        nodes: list[ast.AST] = []
        stack: list[tuple[ast.AST, bool]] = [(node, False) for node in reversed(body)]
        while stack:
            node, in_class = stack.pop()
            if isinstance(node, FUNCTIONS):
                pending.append((node.name, in_class, node.body))
                nodes.append(node.args)
                runs_here = [*node.decorator_list, *node.args.defaults,
                             *(d for d in node.args.kw_defaults if d)]
                stack.extend((child, False) for child in runs_here)
                continue
            nodes.append(node)
            is_class = isinstance(node, ast.ClassDef)
            stack.extend((child, is_class and isinstance(child, FUNCTIONS))
                         for child in ast.iter_child_nodes(node))
        yield name, method, nodes


def _docstrings(nodes: Iterable[ast.AST]) -> set[int]:
    return {
        id(node.body[0].value) for node in nodes
        if isinstance(node, (ast.Module, ast.ClassDef, *FUNCTIONS)) and node.body
        and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant)
    }


def _inert_strings(nodes: list[ast.AST]) -> set[int]:
    """Strings that never load the module they name: docs, exports, lookups."""
    inert = _docstrings(nodes)
    for node in nodes:
        if isinstance(node, ast.Call):
            if getattr(getattr(node.func, "value", None), "attr", None) == "modules":
                inert.update(map(id, node.args))
        elif isinstance(node, ast.Compare):
            if any(getattr(side, "attr", None) == "modules" for side in node.comparators):
                inert.add(id(node.left))
        elif isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(getattr(target, "id", None) == "__all__" for target in targets):
                inert.update(id(child) for child in ast.walk(node))
    return inert


# --- Semantic comparison of two versions of one file -----------------------

def _shallow(node: ast.AST) -> str:
    parts = [type(node).__name__]
    for key, value in ast.iter_fields(node):
        plain = not isinstance(value, (ast.AST, list))
        if plain or (isinstance(value, list) and value
                     and all(isinstance(item, str) for item in value)):
            parts.append(f"{key}={value!r}")
    return ",".join(parts)


def _flatten(node: ast.AST) -> list[ast.AST]:
    """Every node below ``node``, function bodies excluded."""
    nodes, stack = [], [node]
    while stack:
        current = stack.pop()
        nodes.append(current)
        if isinstance(current, FUNCTIONS):
            stack.extend([current.args, *current.decorator_list])
            continue
        stack.extend(reversed(list(ast.iter_child_nodes(current))))
    return nodes


def _bound_names(node: ast.stmt) -> list[str]:
    """Names of a plain assignment; empty when the statement does more."""
    if not isinstance(node, (ast.Assign, ast.AnnAssign)):
        return []
    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    names = [getattr(target, "id", "__") for target in targets]
    return [] if any(name.startswith("__") for name in names) else names


def _import_edges(node: ast.Import | ast.ImportFrom) -> set[str]:
    """Every module this statement may load."""
    if isinstance(node, ast.Import):
        return {alias.name for alias in node.names}
    origin = "." * node.level + (node.module or "")
    return {origin, *(f"{origin}:{alias.name}" for alias in node.names)}


@dataclass(slots=True)
class FileChange:
    """Difference between two versions of one Python file."""
    changed: set[str]
    removed: set[str]
    load_effect: bool


class _Digest:
    """Digests per bound name, plus what importing the file does."""

    def __init__(self, tree: ast.Module) -> None:
        self.names: dict[str, list[str]] = defaultdict(list)
        self.effects: list[str] = []
        self.edges: set[str] = set()
        self._documentation = _docstrings(ast.walk(tree))
        for name, _method, nodes in _split(tree):
            if name is not None:
                self.names[name].append(self._hash(nodes))
        for node in tree.body:
            self._statement(node)

    def _hash(self, nodes: Iterable[ast.AST]) -> str:
        text = "|".join(_shallow(n) for n in nodes if id(n) not in self._documentation)
        return hashlib.sha256(text.encode()).hexdigest()

    def _statement(self, node: ast.stmt) -> None:
        if isinstance(node, FUNCTIONS):
            self.names[node.name].append("signature:" + self._hash(_flatten(node)))
        elif isinstance(node, ast.ClassDef):
            header = [n for part in (*node.bases, *node.keywords, *node.decorator_list)
                      for n in _flatten(part)]
            self.names[node.name].append(self._hash(header))
            for child in node.body:
                owner = child.name if isinstance(child, FUNCTIONS) else node.name
                self.names[owner].append(self._hash(_flatten(child)))
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                bound = (alias.asname or alias.name).split(".")[0]
                self.names[bound].append(_shallow(node) + _shallow(alias))
            self.edges |= _import_edges(node)
        elif names := _bound_names(node):
            for name in names:
                self.names[name].append(self._hash(_flatten(node)))
        elif not (isinstance(node, ast.Expr) and id(node.value) in self._documentation):
            self.effects.append(self._hash(_flatten(node)))


def compare_sources(before: str | None, after: str) -> FileChange:
    """Names whose code differs. A new file has no older behaviour to compare."""
    new = _Digest(ast.parse(after))
    if before is None:
        return FileChange(set(new.names), set(), True)
    old = _Digest(ast.parse(before))
    return FileChange(
        changed={name for name in new.names if old.names.get(name) != new.names[name]},
        removed=set(old.names) - set(new.names),
        load_effect=old.effects != new.effects or bool(new.edges - old.edges))


# --- Reachability index -----------------------------------------------------

class SourceIndex:
    """Units of every tracked Python file, and what an entrypoint can reach."""

    def __init__(self, root: Path, files: Iterable[str]) -> None:
        self.root = root
        self.files = frozenset(files)
        self._by_name: dict[str, list[str]] = defaultdict(list)
        for path in self.files:
            self._by_name[path.rsplit("/", 1)[-1]].append(path)
        self._resolved: dict[tuple[str, int], str | None] = {}
        trees = {path: ast.parse((root / path).read_text(encoding="utf-8-sig"), filename=path)
                 for path in sorted(self.files)}
        self._lazy = {path: self._lazy_exports(path, tree) for path, tree in trees.items()
                      if path.endswith("/__init__.py") and _module_getattr(tree)}
        self.units: dict[str, list[Unit]] = {}
        named: set[str] = set()
        methods: set[str] = set()
        classes: list[ast.ClassDef] = []
        for path, tree in trees.items():
            self.units[path] = rows = []
            nodes = list(ast.walk(tree))
            classes.extend(node for node in nodes if isinstance(node, ast.ClassDef))
            for unit, method in _UnitReader(self, path, tree, nodes).units():
                rows.append(unit)
                named |= unit.names
                if method and unit.name:
                    methods.add(unit.name)
        # Called by Qt, unittest or another library, not by a visible name.
        self.callbacks = ((methods - named) | {m for m in methods if CAMEL_CASE.fullmatch(m)}
                          | _external_overrides(classes))

    def resolve(self, dotted: str, shortest: int = 2) -> str | None:
        """Longest prefix of ``a.b.c`` that is a repository module."""
        key = (dotted, shortest)
        if key not in self._resolved:
            parts = dotted.split(".")
            self._resolved[key] = next(
                (found for size in range(len(parts), shortest - 1, -1)
                 if (found := _module_path(parts[:size], self.files))), None)
        return self._resolved[key]

    def named_files(self, relative: str) -> list[str]:
        relative = relative.lstrip("./")
        if relative in self.files:
            return [relative]
        if "/" in relative:
            return []
        return self._by_name.get(relative, [])

    def packages(self, path: str) -> set[str]:
        """``__init__`` files Python runs before the module itself."""
        parts = path.split("/")[:-1]
        return {init for size in range(1, len(parts) + 1)
                if (init := "/".join(parts[:size]) + "/__init__.py") in self.files}

    def is_lazy(self, path: str) -> bool:
        return path in self._lazy

    def lazy_targets(self, package: str, name: str) -> set[str]:
        exports, everything = self._lazy[package]
        return exports.get(name, everything)

    def _lazy_exports(self, path: str, tree: ast.Module) -> tuple[dict[str, set[str]], set[str]]:
        """``name -> modules`` of a package resolving exports in ``__getattr__``."""
        package = path.split("/")[:-1]

        def modules(node: ast.AST) -> set[str]:
            texts = (n.value for n in ast.walk(node)
                     if isinstance(n, ast.Constant) and isinstance(n.value, str))
            found = {
                self.resolve(text) if "." in text.strip(".") and not text.startswith(".")
                else _module_path(package + text.lstrip(".").split("."), self.files)
                for text in texts if re.fullmatch(r"\.?[A-Za-z_][\w.]*", text)}
            return {item for item in found if item}

        exports: dict[str, set[str]] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict):
                for key, value in zip(node.keys, node.values):
                    if isinstance(key, ast.Constant) and isinstance(key.value, str):
                        exports.setdefault(key.value, set()).update(modules(value))
        static, _unresolved, dynamic = static_imports(
            path, _module_getattr(tree) or tree, self.files)
        return exports, modules(tree) | {target for target, _line in (*static, *dynamic)}

    def reach(self, start: str, *, entry_names: Callable[[str], bool]) -> Reach:
        """Files loaded and names used when ``start`` runs.

        ``entry_names`` selects the functions a runner calls directly.
        """
        files, names, imported = {start}, set(), set()
        waiting: dict[str, list[Unit]] = defaultdict(list)
        queue: list[Unit] = []
        live: list[Unit] = []

        def load(path: str) -> None:
            for unit in self.units[path]:
                name = unit.name
                if (name is None or name in names or name in self.callbacks
                        or name.startswith("__")
                        or (path.startswith("tests/") and entry_names(name))):
                    queue.append(unit)
                else:
                    waiting[name].append(unit)

        load(start)
        while queue:
            unit = queue.pop()
            live.append(unit)
            imported |= unit.imported
            for name in unit.names - names:
                names.add(name)
                queue.extend(waiting.pop(name, ()))
            for path in unit.loads - files:
                files.add(path)
                load(path)
        return Reach(files, names, imported, live)


def _module_getattr(tree: ast.Module) -> ast.AST | None:
    return next((node for node in tree.body
                 if isinstance(node, FUNCTIONS) and node.name == "__getattr__"), None)


def _external_overrides(classes: list[ast.ClassDef]) -> set[str]:
    """Public methods of classes extending a library class.

    The library may call any of them. Qt only calls names without underscore.
    """
    known = {node.name for node in classes} | PLAIN_BASES
    found: set[str] = set()
    for node in classes:
        external = [base for base in _base_names(node) if base not in known]
        if external:
            only_qt = all(QT_CLASS.match(base) for base in external)
            found |= {child.name for child in node.body
                      if isinstance(child, FUNCTIONS) and not child.name.startswith("_")
                      and not (only_qt and "_" in child.name)}
    return found


class _UnitReader:
    """Turn one parsed file into units."""

    def __init__(self, index: SourceIndex, path: str, tree: ast.Module,
                 nodes: list[ast.AST]) -> None:
        self.index, self.path, self.tree = index, path, tree
        self.is_test = path.startswith("tests/")
        self.inert = _inert_strings(nodes)
        mentioned: set[str] = set()
        for node in nodes:
            if isinstance(node, ast.Name):
                mentioned.add(node.id)
            elif isinstance(node, ast.Attribute):
                mentioned.add(node.attr)
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                mentioned.update(alias.name for alias in node.names)
        self.launches = bool(mentioned & LAUNCHERS)

    def units(self) -> Iterator[tuple[Unit, bool]]:
        for name, method, nodes in _split(self.tree):
            # Lazy exports are resolved name by name at the import site.
            if name == "__getattr__" and self.index.is_lazy(self.path):
                continue
            yield self._unit(name, nodes), method

    def _unit(self, name: str | None, nodes: list[ast.AST]) -> Unit:
        unit = Unit(self.path, name)
        imports: list[ast.stmt] = []
        texts: list[str] = []
        for node in nodes:
            if isinstance(node, ast.Name):
                if not isinstance(node.ctx, ast.Store):  # Defining is not using.
                    unit.names.add(node.id)
            elif isinstance(node, ast.AugAssign):
                unit.names.add(getattr(node.target, "id", ""))
            elif isinstance(node, ast.Attribute):
                unit.names.add(node.attr)
                unit.scans |= (node.attr in SCANNERS
                               and getattr(node.value, "id", None) != "ast")
                unit.reads_source |= node.attr == "__file__"
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                imports.append(node)
                for alias in node.names:
                    leaf = alias.name.split(".")[-1]
                    unit.imported.add(leaf)
                    if alias.asname and alias.asname != alias.name:
                        unit.names.add(leaf)
            elif isinstance(node, ast.keyword) and node.arg:
                unit.names.add(node.arg)
            elif isinstance(node, ast.Call):
                self._loader_call(node, unit, imports)
            elif (isinstance(node, ast.Constant) and isinstance(node.value, str)
                    and id(node) not in self.inert):
                texts.append(node.value)
        unit.scans |= bool(unit.imported & SCANNERS) or "ls-files" in texts
        unit.reads_source |= bool(unit.names & SOURCE_READERS)
        unit.reads_files = bool(unit.names & TEXT_READERS)
        runs_code = self.launches and (
            self.is_test or not self.path.startswith("app/")
            or (name is not None and bool(unit.names & LAUNCHERS)))
        for text in texts:
            self._text(text, unit, runs_code)
        if "__init__.py" in unit.tokens:
            unit.reads |= {path for path in self.index.named_files("__init__.py")
                           if path.split("/")[-2] in unit.tokens}
        self._imports(imports, unit)
        for path in list(unit.loads):
            unit.loads |= self.index.packages(path)
        if name is None:
            unit.loads |= self.index.packages(self.path)
        unit.loads.discard(self.path)
        return unit

    @staticmethod
    def _loader_call(node: ast.Call, unit: Unit, imports: list[ast.stmt]) -> None:
        called = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
        if called not in MODULE_LOADERS:
            return
        if called in {"import_module", "__import__"}:
            imports.append(ast.Expr(node))
        if not (node.args and isinstance(node.args[0], ast.Constant)):
            unit.opaque = True

    def _imports(self, imports: list[ast.stmt], unit: Unit) -> None:
        index = self.index
        static, _unresolved, dynamic = static_imports(
            self.path, ast.Module(body=imports, type_ignores=[]), index.files)
        unit.loads |= {target for target, _line in (*static, *dynamic)}
        for node in imports:
            if not isinstance(node, ast.ImportFrom):
                continue
            package = self.path.split("/")[:-1]
            origin = package[:len(package) - node.level + 1] if node.level else []
            origin = origin + (node.module.split(".") if node.module else [])
            init = "/".join(origin) + "/__init__.py"
            if index.is_lazy(init):
                for alias in node.names:
                    if not _module_path([*origin, alias.name], index.files):
                        unit.loads |= index.lazy_targets(init, alias.name)

    def _text(self, text: str, unit: Unit, runs_code: bool) -> None:
        """Strings name attributes, files, modules or child-process code."""
        index = self.index
        code = self.launches and "import" in text
        if len(text) < MAX_NAME_TEXT or code:
            unit.names.update(IDENTIFIER.findall(text))
            unit.tokens.update(FILE_TOKEN.findall(text))
        files = {path for item in PYTHON_PATH.findall(text)
                 if item not in {"__init__.py", "__main__.py"}
                 for path in index.named_files(item)}
        (unit.loads if runs_code else unit.reads).update(files)
        if index.is_lazy(self.path) or not (self.is_test or self.launches):
            return
        found = {index.resolve(item) for item in DOTTED_MODULE.findall(text)}
        if code:
            found |= {index.resolve(item, 1) for item in IMPORT_IN_TEXT.findall(text)}
        unit.loads |= {path for path in found if path}
        if self.launches and text + ".py" in index.files and "/" not in text:
            unit.loads.add(text + ".py")
        if self.is_test and self.launches and ".github/workflows/" in text:
            self._workflow(text, unit)

    def _workflow(self, relative: str, unit: Unit) -> None:
        """A test extracting and launching the code written in a workflow."""
        target = self.index.root / relative
        if not target.is_file():
            unit.opaque = True
            return
        body = target.read_text(encoding="utf-8")
        unit.names.update(IDENTIFIER.findall(body))
        unit.loads |= {path for item in DOTTED_MODULE.findall(body)
                       if (path := self.index.resolve(item))}
        unit.loads |= {path for path in PYTHON_PATH.findall(body) if path in self.index.files}
