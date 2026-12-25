"""One click copies a text, and says so beside the pointer."""
from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication, QToolTip, QWidget

SHOWN_MS = 800


def copy_text(text: str, widget: QWidget | None = None, said: str = "Copié") -> None:
    QApplication.clipboard().setText(text)
    say(said, widget)


def say(text: str, widget: QWidget | None = None, shown_ms: int = SHOWN_MS) -> None:
    QToolTip.showText(QCursor.pos(), text, widget)
    QTimer.singleShot(shown_ms, QToolTip.hideText)


__all__ = ["copy_text", "say"]
