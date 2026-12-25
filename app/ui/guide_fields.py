"""Small fields shared by the Atlas guide header and its in-place editor.

They only carry roles the global theme already paints; no style lives here.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QFrame, QLabel, QLineEdit, QSizePolicy, QWidget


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


class AtlasGuideDivider(QFrame):
    """The thin line between two steps."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Divider")
        self.setFixedHeight(1)


__all__ = ["AtlasGuideDivider", "AtlasGuideField", "AtlasGuideNote", "AtlasGuideQuestLine", "AtlasGuideRichLine", "AtlasGuideTick"]
