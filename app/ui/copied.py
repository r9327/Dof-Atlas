"""One click copies a text, and says so beside the pointer."""
from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication, QToolTip

SHOWN_MS = 800


def copy_text(text: str, said: str = "Copié") -> None:
    QApplication.clipboard().setText(text)
    say(said)


def say(text: str, shown_ms: int = SHOWN_MS) -> None:
    QToolTip.showText(QCursor.pos(), text)  # owned by no page: it may outlive one
    QTimer.singleShot(shown_ms, QToolTip.hideText)


__all__ = ["copy_text", "say"]
