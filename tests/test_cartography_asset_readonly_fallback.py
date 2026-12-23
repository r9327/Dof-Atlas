"""Windows read-only install: cartography must not crash or write on missing map artwork."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from app.cartography import map_asset_loader
from app.cartography.map_asset_loader import load_map_image


class CartographyReadonlyFallbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._app = QApplication.instance() or QApplication([])

    def test_missing_map_gives_in_memory_placeholder_without_writing(self):
        missing_map = "data/cartography/assets/caves/__doctor_nonexistent_map__.png"
        with patch.object(Path, "mkdir", side_effect=AssertionError("no write")), patch.object(
            QImage, "save", side_effect=AssertionError("no write")
        ):
            image, path, is_placeholder = load_map_image(missing_map, "#0D1724")
        self.assertTrue(is_placeholder)
        self.assertEqual((image.width(), image.height()), (1400, 880))
        self.assertEqual(image.pixelColor(0, 0).name(), QColor("#0D1724").name())
        self.assertTrue(path.endswith("__doctor_nonexistent_map__.png"))

    def test_empty_path_and_unreadable_file_are_placeholders(self):
        image, path, is_placeholder = load_map_image("", "#123456")
        self.assertEqual(path, "")
        self.assertTrue(is_placeholder)
        with tempfile.TemporaryDirectory() as temporary:
            corrupt = Path(temporary) / "map.png"
            corrupt.write_bytes(b"not a png")
            image, path, is_placeholder = load_map_image(str(corrupt), "#123456")
        self.assertTrue(is_placeholder)
        self.assertEqual(image.pixelColor(5, 5).name(), "#123456")

    def test_real_map_is_loaded(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = QImage(20, 10, QImage.Format_ARGB32)
            source.fill(QColor("#336699"))
            target = Path(temporary) / "map.png"
            self.assertTrue(source.save(str(target), "PNG"))
            image, path, is_placeholder = load_map_image(str(target), "#000000")
        self.assertFalse(is_placeholder)
        self.assertEqual((image.width(), image.height()), (20, 10))
        self.assertEqual(path, str(target))

    def test_world_scan_panel_uses_the_canonical_loader(self):
        from app.ui import world_scan_panel

        self.assertFalse(hasattr(world_scan_panel.WorldScanPanel, "_load_map_image"))
        self.assertFalse(hasattr(map_asset_loader, "load_map_pixmap"))
        self.assertFalse(hasattr(map_asset_loader, "ensure_placeholder_asset"))
        self.assertIs(world_scan_panel.load_map_image, load_map_image)


if __name__ == "__main__":
    unittest.main()
