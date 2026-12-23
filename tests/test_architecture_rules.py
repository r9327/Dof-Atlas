"""Blocking Atlas architecture rules counted by the static-debt ratchet."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from tools.atlas_doctor_lib import architecture_rules as rules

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
                     "ui-hardcoded-color", rules.SIZE_RULE):
            self.assertTrue(rules.rule_help(rule), rule)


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
