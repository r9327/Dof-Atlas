"""Small fields shared by the Atlas guide header and its in-place editor.

They only carry roles the global theme already paints; no style lives here.
"""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QMoveEvent, QPainter, QPaintEvent, QResizeEvent
from PySide6.QtWidgets import QCheckBox, QFrame, QLabel, QLineEdit, QSizePolicy, QWidget

from app.ui.unity_palette import UNITY_PALETTE


class AtlasGuideNote(QLabel):
    """One quiet line of plain text that wraps."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("GuidePreparationEmpty")
        self.setTextFormat(Qt.PlainText)
        self.setWordWrap(True)


class AtlasGuideRichLine(QLabel):
    """One line of the guide with clickable game entities."""

    def __init__(self, markup: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("GuideManualLine")
        self.setTextFormat(Qt.RichText)
        self.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.setOpenExternalLinks(False)
        self.setWordWrap(True)
        self.setText(markup)


class AtlasGuideQuestLine(AtlasGuideRichLine):
    """The quest under way: small, on one line, cut when the window is narrow."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("", parent)
        self.setObjectName("GuidePreparationEmpty")
        self.setWordWrap(False)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)


class AtlasGuideField(QLineEdit):
    """One editable line, named for screen readers."""

    def __init__(self, text: str, name: str, hint: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setAccessibleName(name)
        self.setPlaceholderText(hint)


class AtlasGuideTick(QCheckBox):
    """The tick of one step, for everyone taking part."""

    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(label, parent)
        self.setObjectName("GuidePreparationReady")


class AtlasGuideAutoMark(AtlasGuideNote):
    """Under a tick Atlas gave by itself: one small quiet word."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("auto", parent)
        self.setWordWrap(False)
        self.setToolTip("Cochée automatiquement : le jeu a confirmé la fin de ses quêtes")


class _StepMark(QWidget):
    """The thin line itself, in the margin: it moves nothing and takes no click."""

    def __init__(self, parent: QWidget | None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.strength = 0.0

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 - Qt API
        color = QColor(UNITY_PALETTE["GUIDE_TOGGLE_ACTIVE_BORDER"])
        color.setAlphaF(self.strength)
        QPainter(self).fillRect(self.rect(), color)


class AtlasGuideStepRow(QFrame):
    """One step of the page; a link that opens it draws a thin line on its left, which then fades."""

    MARK_WIDTH, MARK_GAP = 2, 4
    FADE_MS = 450

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("GuideManualLineRow")
        self._mark: _StepMark | None = None
        self._fade = QVariantAnimation(self)
        self._fade.setDuration(self.FADE_MS)
        self._fade.setStartValue(1.0)
        self._fade.setEndValue(0.0)
        self._fade.setEasingCurve(QEasingCurve.Type.InOutQuad)
        self._fade.valueChanged.connect(self._draw_mark)

    @property
    def mark_strength(self) -> float:
        return self._mark.strength if self._mark is not None else 0.0

    def mark(self) -> None:
        self._mark = _StepMark(self.parentWidget())
        self.destroyed.connect(self._mark.deleteLater)
        self._draw_mark(1.0)
        self._place_mark()
        self._mark.show()

    def fade_mark(self) -> None:
        self._fade.start()

    def _draw_mark(self, strength: float) -> None:
        if self._mark is not None:
            self._mark.strength = strength
            self._mark.update()

    def _place_mark(self) -> None:
        if self._mark is not None:
            self._mark.setGeometry(self.x() - self.MARK_GAP - self.MARK_WIDTH, self.y(), self.MARK_WIDTH, self.height())

    def moveEvent(self, event: QMoveEvent) -> None:  # noqa: N802 - Qt API
        super().moveEvent(event)
        self._place_mark()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(event)
        self._place_mark()


class AtlasGuideDivider(QFrame):
    """The thin line between two steps."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Divider")
        self.setFixedHeight(1)


__all__ = ["AtlasGuideDivider", "AtlasGuideField", "AtlasGuideNote", "AtlasGuideQuestLine", "AtlasGuideRichLine", "AtlasGuideStepRow", "AtlasGuideTick"]
