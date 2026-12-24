"""In-place editor of one step of an Atlas guide: words, tip and captures."""
from __future__ import annotations

import html
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from app.modules.encyclopedia.services.guide_atlas_route import REVIEW_LABELS, LineView
from app.ui.components import AtlasButton
from app.ui.unity_palette import UNITY_GUIDE_READING_METRICS_PX as GUIDE_READING_METRICS

CAPTURE_SIDE = 1600
CAPTURE_BYTES = 2 * 1024 * 1024  # what the shared reader accepts for one picture


def capture_bytes(image: QImage) -> bytes:
    """A picture small enough for the reader, or nothing when it cannot be read."""
    if image.isNull():
        return b""
    if max(image.width(), image.height()) > CAPTURE_SIDE:
        image = image.scaled(CAPTURE_SIDE, CAPTURE_SIDE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    for quality in (90, 75, 55):
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        if image.convertToFormat(QImage.Format_RGB888).save(buffer, "JPG", quality):
            data = bytes(buffer.data().data())
            if len(data) <= CAPTURE_BYTES:
                return data
    return b""


class LineEditor(QFrame):
    """One line: the owner's text, a capture, and the end of its review."""

    def __init__(self, service: Any, index: int, view: LineView, changed: Callable[[], None],
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("GuidePreparationRow")
        self.service, self.index, self.view, self._changed = service, index, view, changed
        layout = QVBoxLayout(self)
        margin = GUIDE_READING_METRICS["section_vertical"]
        layout.setContentsMargins(margin, margin, margin, margin)
        if view.reasons:
            why = QLabel("* " + ", ".join(REVIEW_LABELS.get(reason, reason) for reason in view.reasons), self)
            why.setObjectName("GuidePreparationEmpty")
            why.setWordWrap(True)
            layout.addWidget(why)
        if view.line.get("gap"):
            gap = QLabel(html.escape(str(view.line["gap"])), self)
            gap.setObjectName("GuidePreparationEmpty")
            gap.setWordWrap(True)
            layout.addWidget(gap)
        self.text = QLineEdit("".join(run[0] for run in view.runs), self)
        self.text.setAccessibleName("Texte de la ligne")
        self.text.returnPressed.connect(self.validate)
        layout.addWidget(self.text)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        self.validate_button = self._button(actions, "Valider ma version", self.validate)
        self.capture_button = self._button(
            actions, "Changer ma capture" if view.edit.get("capture") else "Ajouter ma capture", self.choose_capture)
        self.paste_button = self._button(actions, "Coller une capture", self.paste_capture)
        if view.edit.get("capture"):
            self._button(actions, "Retirer la capture", lambda: self._save(capture=None))
        if view.edit:
            self.reset_button = self._button(actions, "Revenir à Atlas", self.reset)
        actions.addStretch(1)

    @staticmethod
    def _button(row: QHBoxLayout, text: str, action: Callable[[], None]) -> AtlasButton:
        button = AtlasButton(text, size="compact")
        button.clicked.connect(lambda _checked=False: action())
        row.addWidget(button)
        return button

    def validate(self) -> None:
        self._save(capture=self.view.edit.get("capture"), done=True)

    def reset(self) -> None:
        self.text.setText("".join(run[0] for run in self.view.line["t"]))
        self._save(capture=None, done=False)

    def choose_capture(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Ma capture", "", "Images (*.png *.jpg *.jpeg *.webp)")
        if path:
            self.add_capture(QImage(path))

    def paste_capture(self) -> None:
        self.add_capture(QGuiApplication.clipboard().image())

    def add_capture(self, image: QImage) -> bool:
        data = capture_bytes(image)
        if not data:
            self.paste_button.setToolTip("Aucune image lisible à coller.")
            return False
        self._save(capture=self.service.library.edits.add_capture(data, "jpg"))
        return True

    def _save(self, *, capture: str | None, done: bool | None = None) -> None:
        kept = bool(self.view.edit.get("done")) if done is None else done
        self.service.save_line(self.index, self.view, text=self.text.text(), capture=capture, done=kept)
        self._changed()


class StepEditor(QFrame):
    """Every line of the step, and the owner's own tip, under the sheet."""

    def __init__(self, service: Any, index: int, changed: Callable[[], None], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("GuideAtlasStepEditor")
        layout = QVBoxLayout(self)
        layout.setSpacing(GUIDE_READING_METRICS["row_spacing"])
        row = QHBoxLayout()
        layout.addLayout(row)
        self.tip = QLineEdit(service.own_tip(index), self)
        self.tip.setPlaceholderText("Mon astuce pour cette étape")
        self.tip.setAccessibleName("Mon astuce")
        row.addWidget(self.tip, 1)

        def save_tip() -> None:
            service.save_tip(index, self.tip.text())
            changed()

        self.tip_button = AtlasButton("Garder mon astuce", size="compact")
        self.tip_button.clicked.connect(lambda _checked=False: save_tip())
        self.tip.returnPressed.connect(save_tip)
        row.addWidget(self.tip_button)
        self.lines = [LineEditor(service, index, view, changed, self) for view in service.step_lines(index)]
        # What is left to review comes first; the rest keeps the step's order.
        for editor in sorted(self.lines, key=lambda editor: not editor.view.reasons):
            layout.addWidget(editor)


__all__ = ["LineEditor", "StepEditor", "capture_bytes"]
