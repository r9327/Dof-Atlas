"""« Paramètres »: the window, and what the guides copy."""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app.core.hotkey_owners import COPY_POSITION_LABEL
from app.services.copy_options import CopyOptions
from app.storage import key_sequence_to_hotkey
from app.ui.components import AtlasButton, AtlasPageTitle

_MODIFIERS = frozenset({Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_AltGr, Qt.Key_Meta})


class HotkeyButton(AtlasButton):
    """Click, then press the keys: the shortcut is saved at once."""

    NONE, WAITING = "Aucun raccourci", "Appuie sur les touches…"

    def __init__(self, options: CopyOptions, saved: Callable[[], None], said: Callable[[str], None]) -> None:
        super().__init__("", variant="secondary")
        self._options, self._saved, self._said = options, saved, said
        self._waiting = False
        self.setAccessibleName(f"Raccourci : {COPY_POSITION_LABEL}")
        self.setToolTip("Cliquer, puis appuyer sur les touches. Échap annule.")
        self.clicked.connect(lambda _checked=False: self._wait(True))
        self._wait(False)

    def _wait(self, waiting: bool) -> None:
        self._waiting = waiting
        self.setText(self.WAITING if waiting else self._options.hotkey or self.NONE)
        if waiting:
            self._said("")
            self.setFocus(Qt.ShortcutFocusReason)

    def save(self, hotkey: str) -> None:
        refused = self._options.save_hotkey(hotkey)
        self._said(refused)
        self._wait(False)
        if not refused:
            self._saved()

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt override
        if not self._waiting:
            super().keyPressEvent(event)
            return
        event.accept()
        if event.key() == Qt.Key_Escape:
            self._wait(False)
        elif event.key() not in _MODIFIERS:
            hotkey = key_sequence_to_hotkey(event.key(), event.modifiers())
            if hotkey:
                self.save(hotkey)

    def focusOutEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self._waiting:
            self._wait(False)
        super().focusOutEvent(event)


class SettingsPage(QWidget):
    def __init__(self, *, topmost: bool, set_topmost: Callable[[bool], None], shortcut_saved: Callable[[], None],
                 open_dev_ui: Callable[[], None], options: CopyOptions | None = None) -> None:
        super().__init__()
        self.setObjectName("SettingsPage")
        options = options or CopyOptions()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        layout.addWidget(AtlasPageTitle("Paramètres"))
        self.topmost_check = self._check("Toujours au premier plan", topmost, set_topmost)
        self.copy_check = self._check("Guides : copier la position suivante quand je valide", options.on_validate, options.save_on_validate)
        layout.addWidget(self.topmost_check)
        layout.addWidget(self.copy_check)
        self.hotkey_note = self._note("")
        self.hotkey_button = HotkeyButton(options, shortcut_saved, self._say)
        row = QHBoxLayout()
        row.addWidget(QLabel(f"Guides : raccourci « {COPY_POSITION_LABEL} »"))
        row.addWidget(self.hotkey_button)
        clear = AtlasButton("Effacer", size="compact")
        clear.clicked.connect(lambda _checked=False: self.hotkey_button.save(""))
        row.addWidget(clear)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addWidget(self.hotkey_note)
        self._say("")

        developer_button = AtlasButton("Dev · Bibliothèque UI Unity", variant="secondary")
        developer_button.setToolTip("Prévisualiser les vrais composants UI communs et tester leurs clics.")
        developer_button.clicked.connect(lambda _checked=False: open_dev_ui())
        layout.addWidget(developer_button)
        layout.addStretch(1)

    @staticmethod
    def _check(text: str, checked: bool, saved: Callable[[bool], None]) -> QCheckBox:
        check = QCheckBox(text)
        check.setChecked(checked)
        check.toggled.connect(saved)
        return check

    @staticmethod
    def _note(text: str) -> QLabel:
        note = QLabel(text)
        note.setObjectName("MutedLabel")
        note.setWordWrap(True)
        return note

    def _say(self, problem: str) -> None:
        self.hotkey_note.setText(problem or "Marche aussi quand Dofus est devant. Atlas met seulement /travel dans le "
                                            "presse-papiers, rien n'est envoyé au jeu.")


__all__ = ["HotkeyButton", "SettingsPage"]
