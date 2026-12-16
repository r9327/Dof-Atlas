"""Organizer backdrop and Unity styling for its Qt controls."""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QFontDatabase, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QGraphicsDropShadowEffect, QWidget

from app.constants import USER_DATA_ROOT
from app.ui.unity_palette import (
    UNITY_GLASS_INTENSITY,
    UNITY_PALETTE,
    UNITY_PANEL_SHADOW,
    UNITY_RADII,
    resolve_unity_colors,
)

_ASSETS = Path(__file__).resolve().parents[1] / "assets" / "themes" / "dofus_unity"
# A personal theme survives every transactional EXE update and is never
# part of the publicly downloadable runtime.
_PERSONAL_ASSETS = USER_DATA_ROOT / "themes" / "dofus_unity" if USER_DATA_ROOT else _ASSETS

PERSONAL_THEME_FILES = (
    Path("background_selection_clean.png"),
    *(Path("fonts") / name for name in (
        "Lexend-Regular.ttf", "Lexend-Medium.ttf", "Lexend-SemiBold.ttf",
        "Lexend-Bold.ttf", "Rowdies-Regular.ttf",
    )),
)

def _asset_file(relative: Path) -> Path | None:
    """Prefer durable personal assets; keep existing DEV checkout behavior."""
    for root in (_PERSONAL_ASSETS, _ASSETS):
        candidate = root / relative
        if candidate.is_file():
            return candidate
    return None


def wallpaper_path() -> Path | None:
    """Never show original HUD icons; only use a locally cleaned background."""
    return _asset_file(Path("background_selection_clean.png"))


def register_unity_fonts() -> tuple[str, ...]:
    """Load the bundled Lexend font and any personal theme fonts."""
    families: list[str] = []
    for relative in (Path("fonts/Lexend-Variable.ttf"), *PERSONAL_THEME_FILES[1:]):
        path = _asset_file(relative)
        if path:
            font_id = QFontDatabase.addApplicationFont(str(path))
            if font_id >= 0:
                families.extend(QFontDatabase.applicationFontFamilies(font_id))
    return tuple(dict.fromkeys(families))


def apply_unity_panel_shadow(
    widget: QWidget, *,
    blur: int = UNITY_PANEL_SHADOW["blur"],
    vertical: int = UNITY_PANEL_SHADOW["vertical"],
    alpha: int = UNITY_PANEL_SHADOW["alpha"],
) -> None:
    """Reuse the existing Unity panel relief on *static* surfaces only.

    The default remains untouched for current Guide callers. A low-alpha
    variant can be opted into elsewhere without a second shadow system or
    any per-row graphics effects.
    """
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, vertical)
    effect.setColor(QColor(0, 0, 0, max(0, min(255, alpha))))
    widget.setGraphicsEffect(effect)


def unity_skin_stylesheet(palette: Mapping[str, str] | None = None) -> str:
    """Global Qt controls, with optional preview overrides for Unity tokens."""
    colors = resolve_unity_colors(palette)
    radii = {
        **UNITY_RADII,
        **{key: value for key, value in (palette or {}).items() if key in UNITY_RADII},
    }

    def translucent(role: str, alpha: float) -> str:
        """Keep current glass opacity while following live Unity color tokens."""
        color = QColor(colors[role])
        return f"rgba({color.red()}, {color.green()}, {color.blue()}, {alpha:.2f})"

    rules = [
        "QWidget#AtlasUnityBackdrop { background: transparent; }",
        "QWidget#organizerPage { background: transparent; }",
        "QScrollArea { background: %s; border: none; }" %
        translucent("SCROLL_SURFACE", 0.35),
        "QScrollArea > QWidget#qt_scrollarea_viewport, "
        "QScrollArea > QWidget > QWidget { background: transparent; }",
        "QListWidget { "
        "background: %s; color: %s; "
        "alternate-background-color: %s; "
        "selection-background-color: %s; selection-color: %s; "
        "border: 1px solid %s; }" % (
            translucent("PANEL", 0.95), colors["TEXT"],
            translucent("PANEL", 0.95), colors["PANEL_ACTIVE"],
            colors["TEXT"], colors["BORDER"],
        ),
        "QToolTip { background: %s; color: %s; "
        "border: 1px solid %s; padding: 4px; }" % (
            colors["TOOLTIP_SURFACE"], colors["TEXT"], colors["BORDER_STRONG"],
        ),
        "QFrame#card { "
        "background: qlineargradient(x1:0,y1:0,x2:0,y2:1,"
        "stop:0 %s,stop:1 %s); border: 1px solid %s; "
        "border-top: 1px solid %s; border-radius: %s; }" % (
            translucent("PANEL_2", 0.82), translucent("PANEL", 0.88),
            colors["BORDER_SOFT"], translucent("TEXT_SOFT", 0.16),
            radii["RADIUS_MD"],
        ),
        "QMenu { "
        "background: qlineargradient(x1:0,y1:0,x2:0,y2:1,"
        "stop:0 %s,stop:1 %s); color: %s; "
        "border: 1px solid %s; border-top: 1px solid %s; "
        "border-radius: %s; }" % (
            translucent("PANEL_2", 0.82), translucent("PANEL", 0.88),
            colors["TEXT"], colors["BORDER_SOFT"],
            translucent("TEXT_SOFT", UNITY_GLASS_INTENSITY),
            radii["RADIUS_MD"],
        ),
        "QLineEdit { "
        "background: %s; color: %s; border: 1px solid %s; "
        "border-radius: %s; }" % (
            translucent("PANEL_2", 0.96), colors["TEXT"], colors["BORDER"],
            radii["RADIUS_SM"],
        ),
        "QLineEdit:read-only { "
        "background: %s; color: %s; border: 1px solid %s; }" % (
            translucent("PANEL", 0.96), colors["TEXT_SOFT"], colors["BORDER_SOFT"],
        ),
        "QLineEdit:disabled { "
        "background: %s; color: %s; border: 1px solid %s; }" % (
            translucent("PANEL", 0.94), colors["TEXT_DISABLED"], colors["BORDER_SOFT"],
        ),
        "QPushButton:focus, QToolButton:focus, QLineEdit:focus, QListWidget:focus { "
        "border: 2px solid %s; }" % colors["TEXT_SOFT"],
        "QPushButton#PrimaryActionButton:focus, QPushButton#primaryButton:focus, "
        "QPushButton#SecondaryButton:focus, QPushButton#secondaryButton:focus { "
        "border: 2px solid %s; border-image: none; }" % colors["TEXT_SOFT"],
    ]
    return "\n".join(rules)



class UnityBackdrop(QWidget):
    """One cached pixmap per shell; paint a centered cover crop without stretching."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AtlasUnityBackdrop")
        image = wallpaper_path()
        self._pixmap = QPixmap(str(image)) if image else QPixmap()

    @property
    def has_wallpaper(self) -> bool:
        """Whether the cleaned Unity image was successfully decoded."""
        return not self._pixmap.isNull()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        # Official cleaned wallpaper when installed; otherwise the usual
        # Unity blue gradient. No painted/fictional fallback stars.
        gradient = QLinearGradient(0, 0, self.width(), self.height())
        gradient.setColorAt(0.0, QColor(UNITY_PALETTE["BG_GRADIENT_START"]))
        # Keep the fallback in the same blue Unity panel family instead of
        # fading to the nearly-black window BG. Personal wallpaper still wins.
        gradient.setColorAt(0.52, QColor(UNITY_PALETTE["PANEL_2"]))
        gradient.setColorAt(1.0, QColor(UNITY_PALETTE["SIDEBAR"]))
        painter.fillRect(self.rect(), gradient)
        if self.has_wallpaper and self.width() > 0 and self.height() > 0:
            source_w = self._pixmap.width()
            source_h = self._pixmap.height()
            dest_w, dest_h = self.width(), self.height()
            # Crop an unchanged image; its celestial objects retain exact proportions.
            ratio = max(dest_w / source_w, dest_h / source_h)
            crop_w, crop_h = dest_w / ratio, dest_h / ratio
            src = QRectF((source_w - crop_w) / 2, (source_h - crop_h) / 2, crop_w, crop_h)
            painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
            painter.drawPixmap(QRectF(self.rect()), self._pixmap, src)
        painter.end()
