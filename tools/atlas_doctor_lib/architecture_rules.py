"""Blocking Atlas architecture rules, counted for the static-debt ratchet.

Four families, each reported as ``rule -> file -> count``:

* layers: the source-confirmed imports of ``boundary_intelligence`` (a core or
  service module importing UI, app code importing tools, a domain importing
  another domain's private widgets). None is tolerated.
* UI: outside ``app/ui/``, a raw Qt widget constructor, a local
  ``setStyleSheet`` or a hard-coded color bypasses the Atlas components and
  the Unity theme. The existing count may only go down.
* modules: an import between two app modules outside ``module_links.ALLOWED``
  and ``PUBLIC``. The existing count may only go down.
* size: a Python file over 1 000 lines. Such a file may only shrink, and a
  new one may not cross the cap (compared file by file).

Bump ``RULES_VERSION`` whenever a rule's definition changes: the baseline
records it and a mismatch is refused.
"""
from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path
import re
import subprocess

from . import module_links
from .boundary_intelligence import MAX_SOURCES, layer_boundary_review

RULES_VERSION = "2"
LINE_CAP = 1000
SIZE_RULE = "file-over-1000-lines"
PER_FILE_RULES = frozenset({SIZE_RULE})
RAW_WIDGETS = (
    "QPushButton", "QToolButton", "QLabel", "QCheckBox", "QRadioButton",
    "QLineEdit", "QTextEdit", "QPlainTextEdit", "QTextBrowser", "QComboBox",
    "QSpinBox", "QDoubleSpinBox", "QSlider", "QProgressBar", "QDialog", "QMessageBox",
)
_LAYER_RULES = {
    "LOWER_LAYER_IMPORTS_UI": "layer-lower-imports-ui",
    "APP_IMPORTS_TOOLS": "layer-app-imports-tools",
    "CROSS_DOMAIN_PRIVATE_UI_IMPORT": "layer-cross-domain-private-ui",
}
_COLOR = re.compile(r"#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?\b|\brgba?\s*\(")
_SIZE_ROOTS = ("app", "tools", "scripts", "main.py", "launch.py", "sitecustomize.py")

HELP = {
    "layer-": "A core or service module may not import UI, app code may not import tools/, and a "
              "domain may not import another domain's private views or widgets. Move the shared "
              "contract down a layer (app/core or app/services) instead.",
    module_links.RULE: "A module may import shared code and the public files of the modules listed for it "
                       "(docs/architecture.md, Liens entre modules). Use the public file, or move the shared "
                       "part to app/core or app/services.",
    "ui-raw-widget-": "Outside app/ui/, build visible widgets from app/ui/components (AtlasButton, ...). "
                      "Add the missing component there and register it in Dev UI.",
    "ui-local-stylesheet": "Outside app/ui/, style through the global Unity QSS, not setStyleSheet.",
    "ui-hardcoded-color": "Outside app/ui/, take colors from the Unity palette roles, not literals.",
    SIZE_RULE: "Files over 1 000 lines may only shrink and no file may newly cross the cap: split it "
               "by responsibility.",
}


def rule_help(rule: str) -> str:
    return next((text for prefix, text in HELP.items() if rule.startswith(prefix)), "")


def _python_files(root: Path, roots: tuple[str, ...]) -> list[str]:
    listed = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard", "--", *roots],
        cwd=root, capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    return sorted(path for path in listed if path.endswith(".py") and (root / path).is_file())


def _docstring_ids(tree: ast.AST) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if (body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)):
                ids.add(id(body[0].value))
    return ids


def ui_findings(path: str, source: str) -> Counter[str]:
    """Count UI bypasses in one module outside app/ui/."""
    found: Counter[str] = Counter()
    tree = ast.parse(source, filename=path)
    docstrings = _docstring_ids(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
            if name in RAW_WIDGETS:
                found[f"ui-raw-widget-{name}"] += 1
            elif name == "setStyleSheet":
                found["ui-local-stylesheet"] += 1
            elif (name == "QColor" and node.args
                  and all(isinstance(arg, ast.Constant) and type(arg.value) is int for arg in node.args)):
                found["ui-hardcoded-color"] += 1
        elif (isinstance(node, ast.Constant) and isinstance(node.value, str)
              and id(node) not in docstrings):
            found["ui-hardcoded-color"] += len(_COLOR.findall(node.value))
    return +found


def line_count(source: str) -> int:
    return len(source.splitlines())


def collect(root: Path) -> dict[str, dict[str, int]]:
    root = root.resolve()
    grouped: dict[str, Counter[str]] = {}

    def add(rule: str, path: str, count: int = 1) -> None:
        grouped.setdefault(rule, Counter())[path] += count

    app_files = _python_files(root, ("app", "main.py"))
    for start in range(0, len(app_files), MAX_SOURCES):
        review = layer_boundary_review(root, app_files[start:start + MAX_SOURCES])
        if review["errors"] or len(review["findings"]) < review["total_findings"]:
            raise RuntimeError(f"layer review incomplete: {review['errors'][:3]}")
        for row in review["findings"]:
            add(_LAYER_RULES.get(row["rule"], f"layer-{row['rule'].lower()}"), row["source"])
    sources = {path: (root / path).read_text(encoding="utf-8-sig") for path in app_files}
    for path, targets in module_links.forbidden_links(sources).items():
        add(module_links.RULE, path, len(targets))
    for path in app_files:
        if path.startswith("app/ui/"):
            continue
        for rule, count in ui_findings(path, sources[path]).items():
            add(rule, path, count)
    for path in _python_files(root, _SIZE_ROOTS):
        lines = line_count((root / path).read_text(encoding="utf-8-sig"))
        if lines > LINE_CAP:
            add(SIZE_RULE, path, lines)
    return {rule: dict(sorted(paths.items())) for rule, paths in sorted(grouped.items())}
