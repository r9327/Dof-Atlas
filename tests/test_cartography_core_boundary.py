"""Cartography Core (DB, services, asset paths) stays importable without Qt."""
from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class CartographyCoreBoundaryTests(unittest.TestCase):
    def test_core_imports_do_not_load_qt(self) -> None:
        code = (
            "import sys\n"
            "import app.cartography\n"
            "import app.cartography.world_db, app.cartography.world_service\n"
            "import app.cartography.scan_status_service as s\n"
            "from app.cartography.map_asset_loader import resolve_asset_path\n"
            "assert s.normalize_status('VERIFIED') == 'verified'\n"
            "resolve_asset_path(None)\n"
            "print(sorted(m for m in sys.modules if m.startswith('PySide6')))\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=ROOT,
            capture_output=True,
            text=True,
            env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "[]")

    def test_status_colors_are_unchanged(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtGui import QColor

        from app.cartography.scan_status_service import get_status_color

        expected = {
            "unknown": "#303946",
            "unverified": "#d71920",
            "verified": "#16c766",
            "current": "#2f8cff",
            "suspect": "#f8c84e",
        }
        for status, hex_color in expected.items():
            with self.subTest(status):
                color = get_status_color(status, 118)
                self.assertIsInstance(color, QColor)
                self.assertEqual(color.name(), hex_color)
                self.assertEqual(color.alpha(), 118)
        self.assertEqual(get_status_color("bogus").name(), "#303946")
        self.assertEqual(get_status_color(None).alpha(), 130)


if __name__ == "__main__":
    unittest.main()
