from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from app.constants import ROOT_DIR

if TYPE_CHECKING:
    from PySide6.QtGui import QImage

PLACEHOLDER_SIZE = (1400, 880)


def resolve_asset_path(asset_path: str | None) -> Path | None:
    if not asset_path:
        return None
    path = Path(str(asset_path).strip())
    if path.is_absolute():
        return path
    return ROOT_DIR / path


def load_map_image(asset_path: str | None, placeholder_color: str) -> tuple["QImage", str, bool]:
    """Load map artwork as a QImage, safe to call from a worker thread.

    Read-only: a missing or unreadable file gives an in-memory placeholder
    filled with ``placeholder_color``; nothing is ever written to disk.
    """
    # Qt only to decode pixels: path helpers stay importable without it.
    from PySide6.QtGui import QColor, QImage

    resolved = resolve_asset_path(asset_path)
    image = QImage()
    is_placeholder = True
    if resolved is not None:
        try:
            if resolved.is_file():
                image = QImage(str(resolved))
                is_placeholder = image.isNull()
        except OSError:
            image = QImage()
    if image.isNull():
        image = QImage(*PLACEHOLDER_SIZE, QImage.Format_ARGB32)
        image.fill(QColor(placeholder_color))
        is_placeholder = True
    return image, str(resolved or ""), is_placeholder
