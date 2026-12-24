"""Blocking Atlas architecture rules counted by the static-debt ratchet."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from tools.atlas_doctor_lib import architecture_rules as rules, module_links

ROOT = Path(__file__).resolve().parents[1]


class UiRuleTests(unittest.TestCase):
    def test_raw_widgets_local_styles_and_literal_colors_are_counted(self) -> None:
        source = (
            '"""Doc mentions #229 and #ffffff, which is not a color use."""\n'
            "label = QLabel('x')\n"
            "box = QtWidgets.QCheckBox()\n"
            "label.setStyleSheet('color: #12ab34;')\n"
            "pen = QColor(255, 0, 0)\n"
            "named = QColor(role_color)\n"
            "css = 'rgba(0, 0, 0, 0.5)'\n"
        )
        self.assertEqual(dict(rules.ui_findings("app/pages/x.py", source)), {
            "ui-raw-widget-QLabel": 1,
            "ui-raw-widget-QCheckBox": 1,
            "ui-local-stylesheet": 1,
            "ui-hardcoded-color": 3,
        })

    def test_atlas_components_and_imports_are_not_findings(self) -> None:
        source = "from PySide6.QtWidgets import QLabel\nbutton = AtlasButton('ok')\n"
        self.assertEqual(dict(rules.ui_findings("app/pages/x.py", source)), {})

    def test_every_rule_family_explains_itself(self) -> None:
        for rule in ("layer-lower-imports-ui", "ui-raw-widget-QLabel", "ui-local-stylesheet",
                     "ui-hardcoded-color", module_links.RULE, rules.SIZE_RULE):
            self.assertTrue(rules.rule_help(rule), rule)


class ModuleLinkTests(unittest.TestCase):
    E = "app/modules/encyclopedia/"

    def _links(self, path: str, source: str, **extra: str) -> dict[str, list[str]]:
        files = {
            "app/__init__.py": "", "app/quest_catalog.py": "", "app/quest_catalog_details.py": "",
            "app/pages/organizer/common.py": "", "app/core/text.py": "", "app/macros/zaap.py": "",
            self.E + "models/achievement.py": "",
            self.E + "services/guide_progress_service.py": "",
            self.E + "services/quest_graph_service.py": "",
            self.E + "services/__init__.py": (
                "from app.modules.encyclopedia.services.quest_graph_service import Q as RealQuests\n"
                "_LAZY = {'Progress': ('app.modules.encyclopedia.services.guide_progress_service', 'Progress')}\n"),
        }
        return module_links.forbidden_links({**files, **extra, path: source})

    def test_shared_code_and_public_files_are_allowed(self) -> None:
        guide = self.E + "services/guide_x.py"
        source = ("from app.core import text\nfrom app import quest_catalog\n"
                  f"from {self.E[:-1].replace('/', '.')}.models.achievement import A\n")
        self.assertEqual(self._links(guide, source), {})

    def test_private_files_wrong_directions_and_shared_code_are_refused(self) -> None:
        for path, source, target in (
            (self.E + "services/guide_x.py", "from app import quest_catalog_details",
             "app/quest_catalog_details.py"),
            (self.E + "views/guide_x.py", "from app.pages.organizer.common import x",
             "app/pages/organizer/common.py"),
            ("app/pages/quests_page.py", "from app.modules.encyclopedia.services import guide_progress_service",
             self.E + "services/guide_progress_service.py"),
            ("app/core/runtime.py", "def f():\n    import app.macros.zaap", "app/macros/zaap.py"),
        ):
            with self.subTest(path=path):
                self.assertEqual(self._links(path, source), {path: [target]})

    def test_package_exports_relative_imports_and_dotted_strings_do_not_hide_a_link(self) -> None:
        page = "app/pages/quests_page.py"
        progress = self.E + "services/guide_progress_service.py"
        for path, source, target in (
            (page, "from app.modules.encyclopedia.services import Progress", progress),
            (page, "NAME = 'app.modules.encyclopedia.services.guide_progress_service'", progress),
            (self.E + "services/guide_x.py", "from . import Quests", self.E + "services/quest_graph_service.py"),
        ):
            with self.subTest(source=source):
                self.assertEqual(self._links(path, source), {path: [target]})

    def test_startup_files_may_assemble_modules_and_every_public_file_exists(self) -> None:
        self.assertEqual(self._links("main.py", "import app.macros.zaap, app.quest_catalog_details"), {})
        for module, paths in module_links.PUBLIC.items():
            for path in paths:
                self.assertTrue((ROOT / path).is_file(), path)
                self.assertEqual(module_links.module_of(path), module)


class CollectTests(unittest.TestCase):
    def _repo(self, files: dict[str, str]) -> Path:
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for relative, text in files.items():
            (root / relative).parent.mkdir(parents=True, exist_ok=True)
            (root / relative).write_text(text, encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        return root

    def test_layers_ui_and_size_rules_on_a_small_tree(self) -> None:
        root = self._repo({
            "app/__init__.py": "",
            "app/ui/__init__.py": "",
            "app/ui/palette.py": "X = QLabel('allowed inside app/ui')\n",
            "app/services/__init__.py": "",
            "app/services/bad.py": "from app.ui.palette import X\n",
            "app/pages/__init__.py": "",
            "app/pages/page.py": "w = QLabel('raw')\n",
            "tools/big.py": "x = 1\n" * 1001,
        })
        self.assertEqual(rules.collect(root), {
            rules.SIZE_RULE: {"tools/big.py": 1001},
            "layer-lower-imports-ui": {"app/services/bad.py": 1},
            "ui-raw-widget-QLabel": {"app/pages/page.py": 1},
        })


class BaselineContractTests(unittest.TestCase):
    def test_no_layer_violation_is_tolerated(self) -> None:
        stored = json.loads((ROOT / "tools/static_debt_baseline.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["versions"]["atlas"], rules.RULES_VERSION)
        self.assertFalse([rule for rule in stored["findings"]["atlas"] if rule.startswith("layer-")])

    def test_size_baseline_only_lists_files_over_the_cap(self) -> None:
        stored = json.loads((ROOT / "tools/static_debt_baseline.json").read_text(encoding="utf-8"))
        sizes = stored["findings"]["atlas"][rules.SIZE_RULE]
        self.assertTrue(sizes)
        self.assertTrue(all(lines > rules.LINE_CAP for lines in sizes.values()))


if __name__ == "__main__":
    unittest.main()
