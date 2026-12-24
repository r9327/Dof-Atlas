from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QSize
from PySide6.QtGui import QImage

from app.modules.encyclopedia.services.image_service import (
    DEFAULT_IMAGE_CACHE_BYTES,
    DEFAULT_IMAGE_CACHE_ITEMS,
    read_scaled_image,
)
from app.modules.encyclopedia.views.guide_image_widgets import SOLUTION_DECODE_MAX_SIZE


class GuideImageMemoryPolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_guide_decode_never_keeps_full_source_raster(self) -> None:
        source = QImage(2048, 1024, QImage.Format_ARGB32)
        source.fill(0xFFFFFFFF)
        path = Path(self.tmp.name) / "large.png"
        assert source.save(str(path), "PNG")

        decoded = read_scaled_image(path, QSize(230, 86))

        assert not decoded.isNull()
        assert decoded.width() <= 230
        assert decoded.height() <= 86
        assert decoded.width() < source.width()
        assert decoded.height() < source.height()

    def test_solution_decode_budget_is_display_bounded(self) -> None:
        assert SOLUTION_DECODE_MAX_SIZE.width() <= 1180
        assert SOLUTION_DECODE_MAX_SIZE.height() <= 860

    def test_encyclopedia_pixmap_cache_has_small_explicit_budget(self) -> None:
        assert DEFAULT_IMAGE_CACHE_BYTES == 8 * 1024 * 1024
        assert DEFAULT_IMAGE_CACHE_ITEMS == 64
