"""« Validation automatique inactive »: said in the guide while this version of Dofus is not recognised."""
from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QWidget

from app.core.live_network import LiveNetwork, live_network
from app.core.network_presentation import automatic_validation_inactive, capture_retry_allowed
from app.ui.components import AtlasButton, AtlasDialog
from app.ui.guide_fields import AtlasGuideNote

INACTIVE = "Validation automatique inactive"
QUESTS_NEEDED = 2  # different ends of quest the calibration waits for


class CalibrationDialog(AtlasDialog):
    """What the calibration waits for, and the button that starts it."""

    def __init__(self, bridge: LiveNetwork, parent: QWidget | None = None) -> None:
        super().__init__(parent, density="compact")
        self.bridge = bridge
        self.setWindowTitle(INACTIVE)
        self.add_header(INACTIVE, "Atlas ne reconnaît pas encore cette version de Dofus : aucune étape n'est cochée toute seule.")
        self.state = AtlasGuideNote("", self)
        self.content_layout.addWidget(self.state)
        self.start_button = AtlasButton("Lancer la calibration", size="compact")
        self.start_button.clicked.connect(self._start)
        close = AtlasButton("Fermer", size="compact")
        close.clicked.connect(self.accept)
        self.add_action_row(self.start_button, close)
        bridge.statusChanged.connect(self.show_status)
        self.show_status(bridge.last_status)

    def show_status(self, status: Any) -> None:
        if not automatic_validation_inactive(status):
            self.state.setText("Version reconnue : la validation automatique est de nouveau active."
                               if status.running else "Dofus n'est plus suivi pour l'instant.")
            self.start_button.hide()
            return
        self.start_button.setVisible(not status.calibrating)
        self.start_button.setEnabled(capture_retry_allowed(status.reason))
        seen = min(status.distinct_completion_count, QUESTS_NEEDED)
        self.state.setText(
            "Calibration en cours. Dans Dofus :\n"
            "1. Reconnecter un personnage\n"
            f"2. Terminer {QUESTS_NEEDED} quêtes différentes ({seen} sur {QUESTS_NEEDED})\n"
            "Ensuite, tout reprend tout seul." if status.calibrating else
            "La calibration apprend cette version pendant que vous jouez. En attendant, cochez les étapes à la main.")

    def _start(self) -> None:
        if self.bridge.request_verified_runtime():
            self.start_button.setEnabled(False)
            self.state.setText("Calibration demandée…")
        else:
            self.state.setText("Le suivi du jeu est arrêté : relancez Atlas pour calibrer.")


class AutoValidationNotice(AtlasButton):
    """Only there while nothing can be ticked alone; a click opens the calibration."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(INACTIVE, parent, size="compact")
        self.setToolTip("Version de Dofus non reconnue. Cliquer pour voir la calibration")
        self.clicked.connect(self._open)
        self.bridge = live_network()
        if self.bridge is not None:
            self.bridge.statusChanged.connect(self.show_status)
        self.show_status(self.bridge.last_status if self.bridge is not None else None)

    def show_status(self, status: Any) -> None:
        self.setVisible(status is not None and automatic_validation_inactive(status))

    def _open(self) -> None:
        if self.bridge is not None:
            CalibrationDialog(self.bridge, self.window()).exec()


__all__ = ["AutoValidationNotice", "CalibrationDialog"]
