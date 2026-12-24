"""In-place editor of an Atlas guide: one clicked line at a time, its words and its picture."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QBuffer, QEvent, QIODevice, QObject, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app.modules.encyclopedia.services.guide_atlas_route import OWN_TIP, TO_DO, LineView
from app.ui.components import AtlasButton
from app.ui.guide_fields import AtlasGuideField, AtlasGuideNote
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
    """The clicked line, and only it: the owner's words and picture, written on "Enregistrer"."""

    def __init__(self, service: Any, index: int, view: LineView, closed: Callable[[bool], None],
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("GuideManualLineRow")
        self.service, self.index, self.view, self._closed = service, index, view, closed
        self._capture = view.edit.get("capture")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(GUIDE_READING_METRICS["row_spacing"])
        row = QHBoxLayout()
        layout.addLayout(row)
        self.text = AtlasGuideField("".join(run[0] for run in view.runs), "Texte de la ligne", parent=self)
        self.text.returnPressed.connect(self.save)
        row.addWidget(self.text, 1)
        self.save_button = _button(row, "Enregistrer", self.save)
        self.save_button.setToolTip("Garder cette ligne. Sans rien changer : elle est bonne comme ça.")
        self.paste_button = _button(row, "Coller une capture", self.paste_capture)
        self.paste_button.setToolTip("L'image copiée ; s'il n'y en a pas, choisir un fichier.")
        self.cancel_button = _button(row, "Annuler", lambda: closed(False))
        if view.edit:
            self.reset_button = _button(row, "Revenir à Atlas", self.reset)
        self.state = AtlasGuideNote("", self)
        layout.addWidget(self.state)
        self._say(" · ".join([*(TO_DO[kind] for kind in view.to_do), *filter(None, [view.line.get("gap")])]))

    def _say(self, text: str) -> None:
        self.state.setText(text)
        self.state.setVisible(bool(text))

    def save(self) -> None:
        self.service.save_line(self.index, self.view, text=self.text.text(), capture=self._capture, done=True)
        self._closed(True)

    def reset(self) -> None:
        own = "".join(run[0] for run in self.view.line["t"])
        self.service.save_line(self.index, self.view, text=own, capture=None, done=False)
        self._closed(True)

    def paste_capture(self) -> None:
        image = QGuiApplication.clipboard().image()
        if image.isNull():
            path, _ = QFileDialog.getOpenFileName(self, "Ma capture", "", "Images (*.png *.jpg *.jpeg *.webp)")
            if not path:
                return
            image = QImage(path)
        self.add_capture(image)

    def add_capture(self, image: QImage) -> bool:
        data = capture_bytes(image)
        if not data:
            self._say("Image illisible : rien n'est changé.")
            return False
        self._capture = self.service.library.edits.add_capture(data, "jpg")
        self._say("Capture prête : « Enregistrer » pour la garder.")
        return True


class TipEditor(QFrame):
    """The owner's own tip for a step."""

    def __init__(self, service: Any, index: int, closed: Callable[[bool], None], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("GuideManualLineRow")
        self.service, self.index, self._closed = service, index, closed
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(GUIDE_READING_METRICS["row_spacing"])
        self.text = AtlasGuideField(service.own_tip(index), "Mon astuce", "Mon astuce pour cette étape", self)
        self.text.returnPressed.connect(self.save)
        row.addWidget(self.text, 1)
        self.save_button = _button(row, "Enregistrer", self.save)
        self.cancel_button = _button(row, "Annuler", lambda: closed(False))

    def save(self) -> None:
        self.service.save_tip(self.index, self.text.text())
        self._closed(True)


def _button(row: QHBoxLayout, text: str, action: Callable[[], None]) -> AtlasButton:
    button = AtlasButton(text, size="compact")
    button.clicked.connect(lambda _checked=False: action())
    row.addWidget(button)
    return button


class StepInPlace(QObject):
    """Makes the lines of one drawn sheet clickable, and opens one of them where it stands."""

    def __init__(self, service: Any, index: int, sheet: Any, opened: str, open_line: Callable[[int, str], None],
                 closed: Callable[[bool], None]) -> None:
        super().__init__(sheet)
        self.index, self._open = index, open_line
        self.editor: LineEditor | TipEditor | None = None
        self._keys: dict[QObject, str] = {}
        step = service.atlas_guide["steps"][index]
        tip = f"{step['id']}/{OWN_TIP}"
        views = {view.key: view for view in service.step_lines(index)}
        rows = [(key, layout, layout.itemAt(place).widget())
                for key, (layout, place) in zip(service.shown_rows(index), sheet.source_rows, strict=True)]
        self.rows = {key: row for key, _, row in rows if key}
        for key, _, row in rows:
            if key and key != opened:
                self._make_clickable(key, row)
        end_layout, end = rows[-1][1:]
        self.tip_button = AtlasButton("Mon astuce" if service.own_tip(index) else "+ Astuce", size="compact")
        self.tip_button.clicked.connect(lambda _checked=False: open_line(index, tip))
        end_layout.insertWidget(end_layout.indexOf(end) + 1, self.tip_button, 0, Qt.AlignLeft)
        if opened == tip:
            self.editor = TipEditor(service, index, closed, sheet)
        elif opened in views:
            self.editor = LineEditor(service, index, views[opened], closed, sheet)
        if self.editor is None:
            return
        drawn = next(((layout, row) for key, layout, row in rows if key == opened), None)
        if drawn:
            drawn[0].insertWidget(drawn[0].indexOf(drawn[1]), self.editor)
            drawn[1].hide()
        elif opened == tip:
            end_layout.insertWidget(end_layout.indexOf(self.tip_button), self.editor)
            self.tip_button.hide()
        else:  # an advice still to write has no row of its own: after the line it follows
            before = list(views)[:list(views).index(opened)]
            layout, row = next(((layout, row) for key, layout, row in reversed(rows) if key in before), rows[0][1:])
            layout.insertWidget(layout.indexOf(row) + 1, self.editor)

    def _make_clickable(self, key: str, row: QWidget) -> None:
        for widget in (row, *row.findChildren(QLabel)):
            self._keys[widget] = key
            widget.setCursor(Qt.PointingHandCursor)
            widget.setToolTip("Cliquer pour modifier cette ligne")
            widget.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt API
        """While editing, a click on a line edits it: it neither copies nor leaves the guide."""
        key = self._keys.get(watched)
        if key is None or event.type() not in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease):
            return False
        if event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
            QTimer.singleShot(0, self, lambda: self._open(self.index, key))  # the row is redrawn: leave its event first
        return True


__all__ = ["LineEditor", "StepInPlace", "TipEditor", "capture_bytes"]
