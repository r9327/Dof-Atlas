"""Direct Craft page regressions for safe leveling selection writes."""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
from app.pages.craft_page import CraftPage, LevelingDialog
from app.ui.components import AtlasButton


class CraftPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_invalid_leveling_amount_never_mutates_selection(self):
        status = Mock()
        page = CraftPage(status, defer_runtime=True)
        self.addCleanup(page.deleteLater)
        item = {"id": 8, "ankama_id": 42, "id_dofus": 42, "name": "Objet fictif"}
        craft = {"name": item["name"], "ankama_id": 42}
        with tempfile.TemporaryDirectory() as root:
            self._assert_selection_contract(page, status, item, craft, Path(root))

    def _assert_selection_contract(self, page, status, item, craft, root):
        with (
            patch("app.pages.craft_page.CRAFT_SELECTION_FILE", root / "selection.json"),
            patch("app.pages.craft_page.local_data_cache.get_item", return_value=item) as lookup,
            patch.object(page, "refresh_selection"),
        ):
            path = root / "selection.json"
            for value in (False, True, 0, -1, 1.5, "invalid", "2.5", "", 2**31):
                with self.subTest(value=value):
                    page.add_leveling_craft({**craft, "quantity": value})
                    self.assertFalse(page.selection)
                    self.assertFalse(path.exists())
                    self.assertIn("Quantité leveling invalide", status.call_args.args[0])
            lookup.assert_not_called()
            page.add_leveling_craft({**craft, "quantity": "2"})
            page.add_leveling_craft(craft)
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["items"], [{
                "item_id": 42, "ankama_id": 42, "name": item["name"], "quantity": 3,
            }])

    def test_dialog_disables_invalid_amount_but_preserves_legacy_default(self):
        item = {"id_dofus": 42, "ankama_id": 42, "name": "Objet fictif"}
        add = Mock()
        with patch("app.pages.craft_page.local_data_cache.get_item", return_value=item):
            guide = {"entries": [
                {"craft": {"name": item["name"], "ankama_id": 42, "quantity": -1}},
                {"craft": {"name": item["name"], "ankama_id": 42}},
            ]}
            dialog = LevelingDialog("Forgeron", guide, Mock(return_value=item), add)
            self.addCleanup(dialog.deleteLater)
            invalid, valid = [b for b in dialog.findChildren(AtlasButton) if b.text() == "+"]
            self.assertFalse(invalid.isEnabled())
            self.assertIn("Quantité", invalid.toolTip())
            invalid.click()
            add.assert_not_called()
            self.assertTrue(valid.isEnabled())
            valid.click()
            add.assert_called_once_with(guide["entries"][1]["craft"])


if __name__ == "__main__":
    unittest.main()
