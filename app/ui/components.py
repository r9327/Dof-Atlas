from __future__ import annotations

from functools import lru_cache
from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPixmap, QTransform, QPainter, QPen
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.constants import APP_ICON_PATH
from app.ui.splash_image import clear_connected_dark_background
from app.ui.unity_skin import sprite_icon_path, unity_guide_chevron_path


# Mirrored from Dev UI's indexed guide_character_button / guide_character_icon
# until PR #365 is merged into this metadata-only Guide branch.
GUIDE_CHARACTER_BUTTON_PX = 24
GUIDE_CHARACTER_ICON_PX = 20


BUTTON_OBJECT_NAMES = {
    "primary": "PrimaryActionButton",
    "secondary": "SecondaryButton",
    "danger": "DangerButton",
}

_APPLICATION_ICON: QIcon | None = None


def atlas_application_icon() -> QIcon:
    """Return a cheap copy of the product icon from the canonical source asset."""

    global _APPLICATION_ICON
    if _APPLICATION_ICON is None:
        if APP_ICON_PATH.exists():
            source = QImage(str(APP_ICON_PATH))
            if source.isNull():
                _APPLICATION_ICON = QIcon(str(APP_ICON_PATH))
            else:
                # The splash already removes the edge-connected dark square
                # from this exact artwork. Do the same for the brand, tray,
                # dialogs and taskbar instead of showing a black tile.
                image = clear_connected_dark_background(source)
                _APPLICATION_ICON = QIcon(QPixmap.fromImage(image))
        else:
            _APPLICATION_ICON = QIcon()
    # QIcon is implicitly shared; copying preserves caller value semantics while
    # avoiding repeated file-backed icon construction during shell/dialog setup.
    return QIcon(_APPLICATION_ICON)


class AtlasButton(QPushButton):
    """Shared push button whose visual variants are owned by the global theme."""

    def __init__(
        self,
        text: str,
        parent: QWidget | None = None,
        *,
        variant: str | None = None,
    ) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(24)
        if variant:
            self.set_variant(variant)

    def set_variant(self, variant: str) -> None:
        try:
            object_name = BUTTON_OBJECT_NAMES[variant]
        except KeyError as exc:
            raise ValueError(f"Unknown AtlasButton variant: {variant}") from exc
        self.setObjectName(object_name)


@lru_cache(maxsize=8)
def atlas_guide_character_icon(size: int) -> QIcon:
    """Render the original Unity Character sprite without transparent padding.

    The original icon occupies only a fraction of its PNG; cropping transparent
    pixels gives the existing artwork a legible size without recoloring it.
    """
    path = sprite_icon_path("character")
    if path is None:
        return QIcon()
    source = QPixmap(str(path))
    if source.isNull():
        return QIcon()
    # Reuse the existing Atlas algorithm to make edge-connected near-black
    # Unity PNG backgrounds transparent, then trim only transparent margins.
    image = clear_connected_dark_background(source.toImage())
    source = QPixmap.fromImage(image)
    if image.hasAlphaChannel():
        left, top = image.width(), image.height()
        right, bottom = -1, -1
        for y in range(image.height()):
            for x in range(image.width()):
                if image.pixelColor(x, y).alpha() > 32:
                    left, top = min(left, x), min(top, y)
                    right, bottom = max(right, x), max(bottom, y)
        if right >= left and bottom >= top:
            source = source.copy(QRect(
                left, top, right - left + 1, bottom - top + 1
            ))
    pixmap = source.scaled(
        QSize(size, size), Qt.KeepAspectRatio, Qt.SmoothTransformation
    )
    icon = QIcon()
    icon.addPixmap(pixmap, QIcon.Normal)
    icon.addPixmap(pixmap, QIcon.Disabled)
    return icon


def atlas_guide_arrow_icon(direction: str) -> QIcon:
    """Reuse the indexed Unity chevron for Guide drawers and navigation."""
    if direction not in {"up", "down", "left", "right"}:
        raise ValueError("Unknown Guide arrow direction")
    path = unity_guide_chevron_path("down" if direction in {"left", "right"} else direction)
    if path is None:
        return QIcon()
    pixmap = QIcon(str(path)).pixmap(QSize(14, 14))
    if direction in {"left", "right"}:
        pixmap = pixmap.transformed(
            QTransform().rotate(90 if direction == "left" else -90),
            Qt.SmoothTransformation,
        )
    icon = QIcon()
    icon.addPixmap(pixmap, QIcon.Normal)
    icon.addPixmap(pixmap, QIcon.Disabled)
    return icon


class AtlasGuideProgressDonut(QWidget):
    """Small palette-aware route progress indicator used in the fixed header."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._percent: int | None = None
        self.setObjectName("GuideCompactDonut")
        self.setFixedSize(66, 66)

    def set_percent(self, value: int | None) -> None:
        value = None if value is None else max(0, min(100, int(value)))
        if value == self._percent:
            return
        self._percent = value
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        ring = self.rect().adjusted(7, 7, -7, -7)
        pen = QPen(self.palette().mid().color(), 6)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.drawArc(ring, 0, 360 * 16)
        pen.setColor(self.palette().highlight().color())
        painter.setPen(pen)
        if self._percent is not None:
            painter.drawArc(ring, 90 * 16, -round(360 * 16 * self._percent / 100))
        painter.setPen(self.palette().text().color())
        painter.drawText(self.rect(), Qt.AlignCenter,
                         f"{self._percent} %" if self._percent is not None else "—")


class AtlasGuideParticipantPortrait(QToolButton):
    """Real class portrait button with a compact individual progress ring."""

    def __init__(
        self,
        character_key: str,
        *,
        progress: int | None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.character_key = str(character_key)
        self.progress = None if progress is None else max(0, min(100, int(progress)))
        self.setObjectName("GuideParticipantPortrait")
        self.setCheckable(True)
        self.setFixedSize(42, 42)
        self.setIconSize(QSize(32, 32))
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        # Keep the ring in Unity accents; gray looks like a disabled portrait.
        from app.ui.theme import PALETTE

        color = QColor(
            PALETTE["GREEN"] if self.isChecked() else PALETTE["BORDER_STRONG"]
        )
        pen = QPen(color, 3)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        if self.progress is not None:
            painter.drawArc(
                self.rect().adjusted(2, 2, -2, -2),
                90 * 16,
                -round(360 * 16 * self.progress / 100),
            )



class AtlasGuideCharacterButton(QToolButton):
    """Use indexed Unity portrait even when an empty Guide disables selection."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("GuideParticipantsButton")

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt
        super().paintEvent(event)
        if self.isEnabled() or self.icon().isNull():
            return
        # Render the *original* image on top of Qt's disabled icon
        # transformation. The button remains non-interactive.
        glyph = self.icon().pixmap(self.iconSize(), QIcon.Normal)
        if glyph.isNull():
            return
        ratio = glyph.devicePixelRatio()
        painter = QPainter(self)
        painter.drawPixmap(
            int((self.width() - glyph.width() / ratio) / 2),
            int((self.height() - glyph.height() / ratio) / 2),
            glyph,
        )
        painter.end()


class AtlasGuideDisclosure(QToolButton):
    """Shared Guide dropdown: down opens, up closes, with indexed Unity QSS."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("GuideMetricDropdown")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setIconSize(QSize(14, 14))
        self.toggled.connect(self._sync_direction)
        self._sync_direction(False)

    def _sync_direction(self, opened: bool) -> None:
        icon = atlas_guide_arrow_icon("up" if opened else "down")
        self.setArrowType(Qt.NoArrow if not icon.isNull() else
                          Qt.UpArrow if opened else Qt.DownArrow)
        self.setIcon(icon)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().paintEvent(event)
        if self.isEnabled() or self.icon().isNull():
            return
        # Windows may omit disabled QToolButton icons even though the vector
        # QIcon has a Disabled pixmap. Keep the UI-only Guide arrows visible.
        glyph = self.icon().pixmap(self.iconSize(), QIcon.Disabled)
        if glyph.isNull():
            return
        painter = QPainter(self)
        painter.drawPixmap(
            (self.width() - glyph.width()) // 2,
            (self.height() - glyph.height()) // 2,
            glyph,
        )
        painter.end()


class AtlasPageTitle(QLabel):
    """Shared page heading using the canonical PageTitle theme token."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("PageTitle")


class AtlasDialog(QDialog):
    """Common themed dialog surface with consistent spacing."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AtlasDialog")
        self.setModal(True)
        self.content_layout = QVBoxLayout(self)
        self.content_layout.setContentsMargins(24, 22, 24, 22)
        self.content_layout.setSpacing(16)


class AtlasDialogHeader(QWidget):
    """Reusable application-dialog header with optional product icon."""

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        *,
        icon: QIcon | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("DialogHeader")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        self.icon_label = QLabel()
        self.icon_label.setObjectName("DialogLogo")
        self.icon_label.setFixedSize(QSize(52, 52))
        self.icon_label.setAlignment(Qt.AlignCenter)
        if icon is not None and not icon.isNull():
            self.icon_label.setPixmap(icon.pixmap(QSize(44, 44)))
        self.icon_label.setVisible(self.icon_label.pixmap() is not None)
        layout.addWidget(self.icon_label, 0, Qt.AlignTop)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 1, 0, 0)
        text_layout.setSpacing(5)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("DialogTitle")
        self.title_label.setWordWrap(True)
        text_layout.addWidget(self.title_label)
        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("DialogSubtitle")
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setVisible(bool(subtitle))
        text_layout.addWidget(self.subtitle_label)
        layout.addLayout(text_layout, 1)
