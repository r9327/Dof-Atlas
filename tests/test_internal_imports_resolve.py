"""Every internal import must name something that exists.

Atlas imports many modules late, inside the function that needs them, to keep
startup light. Python only reports a moved name when that function runs, often
in a disposable worker that no unit test starts.
"""

from __future__ import annotations

import ast
import importlib
from pathlib import Path
import re
import unittest


ROOT_DIR = Path(__file__).resolve().parents[1]
MODULE_NAME = re.compile(r"app(?:\.[a-z_][a-z0-9_]*)+")


def _module_file(module: str) -> Path | None:
    base = ROOT_DIR.joinpath(*module.split("."))
    return next(
        (path for path in (base / "__init__.py", base.with_suffix(".py")) if path.is_file()),
        None,
    )


def _parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))


def _bound_names(tree: ast.Module) -> set[str]:
    """Names bound at module level, including inside ``if`` and ``try``."""
    names: set[str] = set()
    pending: list[ast.AST] = list(tree.body)
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update((alias.asname or alias.name).split(".")[0] for alias in node.names)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
        pending.extend(ast.iter_child_nodes(node))
    return names


def _imported_module(node: ast.ImportFrom, path: Path) -> str:
    if not node.level:
        return node.module or ""
    package = path.relative_to(ROOT_DIR).with_suffix("").parts[:-node.level]
    return ".".join((*package, *(node.module or "").split("."))).strip(".")


class InternalImportsResolveTests(unittest.TestCase):
    def setUp(self) -> None:
        self._names: dict[str, set[str] | None] = {}

    def _exists(self, module: str, name: str) -> bool:
        if module not in self._names:
            path = _module_file(module)
            self._names[module] = _bound_names(_parse(path)) if path else None
        if _module_file(f"{module}.{name}") is not None:
            return True  # a submodule, also in a package without __init__.py
        names = self._names[module]
        if names is None:
            return False
        if name in names:
            return True
        # Packages with a lazy ``__getattr__`` answer only at run time.
        return "__getattr__" in names and hasattr(importlib.import_module(module), name)

    def test_every_internal_import_names_something_that_exists(self) -> None:
        checked = 0
        missing: list[str] = []
        for path in (ROOT_DIR / "main.py", *sorted((ROOT_DIR / "app").rglob("*.py"))):
            for node in ast.walk(_parse(path)):
                if not isinstance(node, ast.ImportFrom):
                    continue
                module = _imported_module(node, path)
                if module.split(".")[0] != "app":
                    continue
                for alias in node.names:
                    checked += 1
                    if alias.name != "*" and not self._exists(module, alias.name):
                        relative = path.relative_to(ROOT_DIR).as_posix()
                        missing.append(f"{relative}:{node.lineno} {module}.{alias.name}")
        self.assertGreater(checked, 1000)
        self.assertEqual(missing, [])

    def test_every_module_named_in_a_string_exists(self) -> None:
        # Lazy package tables, ``python -m`` workers and import_module().
        checked = 0
        missing: list[str] = []
        for path in (ROOT_DIR / "main.py", *sorted((ROOT_DIR / "app").rglob("*.py"))):
            for node in ast.walk(_parse(path)):
                if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
                    continue
                if not MODULE_NAME.fullmatch(node.value):
                    continue
                checked += 1
                if _module_file(node.value) is None:
                    relative = path.relative_to(ROOT_DIR).as_posix()
                    missing.append(f"{relative}:{node.lineno} {node.value}")
        self.assertGreater(checked, 50)
        self.assertEqual(missing, [])

    def test_a_moved_name_is_reported(self) -> None:
        self.assertTrue(self._exists("app.core.text", "normalize_key"))
        self.assertFalse(self._exists("app.core.text", "name_moved_elsewhere"))
        self.assertFalse(self._exists("app.core.module_moved_elsewhere", "anything"))


if __name__ == "__main__":
    unittest.main()
