"""Compact, source-only manual progress panel for continuous Ganymède routes.

No invented quest completion, preparation quantities, Zaap claims or automatic
progression. Sommaire stays open until the user explicitly closes it.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QMenu, QScrollArea, QToolButton, QVBoxLayout, QWidget,
)

from app.constants import DATA_DIR
from app.core.character_identity import is_character_key
from app.core.numbers import clamped_percent
from app.modules.encyclopedia.services.guide_continuous_navigation import (
    ContinuousGuideNavigation,
)
from app.modules.encyclopedia.services.guide_continuous_preparation import (
    visible_object_references,
)
from app.modules.encyclopedia.services.guide_progress_service import GuideProgressService
from app.modules.encyclopedia.views.guide_detail_widgets import (
    copy_travel_link,
    linkify_travel_text,
)
from app.ui.components import (
    AtlasGuideReadingHeader, AtlasGuideParticipantPortrait, configure_unity_scroll_area, configure_unity_tool_button,
)
from app.ui.unity_palette import UNITY_MODULE_GEOMETRY_PX


ROUTE_GEOMETRY = UNITY_MODULE_GEOMETRY_PX["guide_route"]


class ContinuousGuideRoutePanel(QWidget):
    selectedCharactersChanged = Signal(tuple)

    def __init__(
        self,
        route: Mapping[str, object],
        progress: GuideProgressService,
        character_keys: Iterable[str] = (),
        parent: QWidget | None = None,
        *,
        available_characters: Iterable[object] = (),
        guide_title: str = "",
        image_path: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("GuideContinuousRoutePanel")
        self.route = route
        self.navigation = ContinuousGuideNavigation(route, progress, character_keys)
        self.rows = route["sections"][0]["steps"]
        # Only expose registered stable Atlas characters, including offline
        # ones. A removed window must not silently deselect its character.
        self.available_characters = tuple(
            row for row in available_characters
            if is_character_key(getattr(row, "key", ""))
        )
        self._character_actions = {}
        self.character_icon_buttons = {}
        self._preparation_open = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(7)
        title = guide_title or str(route.get("title") or "Guide")
        self.compact_header = AtlasGuideReadingHeader(
            title, image_path=image_path, category="dofus" if "dofus" in title.casefold() else "guide",
        )
        header = self.compact_header
        header.set_summary_provider(lambda: tuple(
            self._sheet_title(index) for index in range(len(self.rows))
        ))
        header.summaryRequested.connect(lambda index: self.show_step(self.navigation.step_ids[index]))
        self.position_label = QLabel()
        self.position_label.setObjectName("GuideContinuousPosition")
        self.position_label.setTextFormat(Qt.PlainText)
        header.title_row.insertWidget(header.title_row.count() - 1, self.position_label)
        self.participants_button = header.participants_button
        # Keep the existing verified-identity menu, not a second title row.
        self.participants_button.setCheckable(False)
        self.participants_button.setPopupMode(QToolButton.InstantPopup)
        self._characters_menu = QMenu(self.participants_button)
        self.participants_button.setMenu(self._characters_menu)
        for character in self.available_characters:
            if character.key in self._character_actions:
                continue
            title = str(getattr(character, "label", "") or character.key)
            if getattr(character, "connected", False) is False:
                title += " (hors ligne)"
            action = self._characters_menu.addAction(title)
            action.setCheckable(True)
            action.toggled.connect(
                lambda checked, key=character.key: self._character_toggled(key, checked)
            )
            self._character_actions[character.key] = action
        if not self._character_actions:
            empty = self._characters_menu.addAction("Aucun personnage identifié")
            empty.setEnabled(False)
        portraits = header.participants_layout
        for character in self.available_characters:
            if character.key in self.character_icon_buttons:
                continue
            button = AtlasGuideParticipantPortrait(character.key, progress=None)
            button.setToolTip(str(getattr(character, "label", "") or character.key))
            class_key = str(getattr(character, "class_key", "") or "").strip().lower()
            if class_key.isascii() and class_key.isalpha():
                image_path = DATA_DIR / "images" / "classes" / f"{class_key}.png"
                icon = QIcon(str(image_path))
                if not icon.isNull():
                    button.setIcon(icon)
                    button.setToolButtonStyle(Qt.ToolButtonIconOnly)
            if button.icon().isNull():
                button.setText(button.toolTip()[:1].upper() or "?")
            button.toggled.connect(
                lambda checked, key=character.key: self._character_toggled(key, checked)
            )
            self.character_icon_buttons[character.key] = button
            portraits.addWidget(button)
        if self.character_icon_buttons:
            portraits.addStretch(1)
            header.participants_panel.show()
        work = QHBoxLayout()
        work.setSpacing(9)
        content = QFrame()
        content.setObjectName("GuideContinuousCard")
        detail = QVBoxLayout(content)
        detail.setContentsMargins(8, 8, 8, 8)
        detail.setSpacing(6)
        self.title_label = QLabel()
        self.title_label.setObjectName("GuideContinuousTitle")
        self.title_label.setTextFormat(Qt.PlainText)
        self.title_label.setWordWrap(True)
        detail.addWidget(self.title_label)
        self.body_label = QLabel()
        self.body_label.setObjectName("GuideContinuousActions")
        self.body_label.setTextFormat(Qt.RichText)
        self.body_label.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.body_label.setOpenExternalLinks(False)
        self.body_label.linkActivated.connect(copy_travel_link)
        self.body_label.setWordWrap(True)
        detail.addWidget(self.body_label)
        # Bounded, optional view: even a guide with dozens of object hints
        # must not push step navigation out of the visible window.
        self.preparation_toggle = header.preparation_button
        self.preparation_toggle.setText("À préparer")
        header.set_preparation_description(
            "Références d'objets à vérifier — quantités et achats non certifiés"
        )
        self.preparation_scroll = configure_unity_scroll_area(QScrollArea())
        self.preparation_scroll.setObjectName("GuideContinuousPreparationScroll")
        self.preparation_scroll.setMaximumHeight(ROUTE_GEOMETRY["detail_max_height"])
        self.preparation_label = QLabel()
        self.preparation_label.setObjectName("GuideContinuousPreparationItems")
        self.preparation_label.setTextFormat(Qt.PlainText)
        self.preparation_label.setWordWrap(True)
        self.preparation_label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.preparation_scroll.setWidget(self.preparation_label)
        self.progress_label = QLabel()
        self.progress_label.setObjectName("GuideContinuousProgress")
        self.progress_label.setWordWrap(True)
        detail.addWidget(self.progress_label)
        detail.addStretch(1)

        nav = QHBoxLayout()
        self.previous_button = self._button("Précédent", "GuideContinuousPrevious")
        self.previous_button.clicked.connect(self.previous_step)
        nav.addWidget(self.previous_button)
        self.next_button = self._button("Suivant", "GuideContinuousNext")
        self.next_button.clicked.connect(self.next_step)
        nav.addWidget(self.next_button)
        self.actual_button = self._button("Actuelle", "GuideContinuousActual")
        self.actual_button.clicked.connect(self.show_actual)
        nav.addWidget(self.actual_button)
        self.validate_button = self._button("Valider", "GuideContinuousValidate")
        self.validate_button.setCheckable(True)
        self.validate_button.setToolTip(
            "Cocher/décocher manuellement cette fiche pour les personnages sélectionnés"
        )
        self.validate_button.clicked.connect(self.toggle_manual_current)
        nav.addWidget(self.validate_button)
        detail.addLayout(nav)
        work.addWidget(content, 3)

        self.global_progress_bar = header.global_progress_bar
        self.global_progress_value = header.global_progress_label
        self.preparation_bar = header.preparation_bar
        self.preparation_bar.setRange(0, 1)
        self.preparation_bar.setValue(0)
        self.preparation_bar.setToolTip(
            "Préparation non certifiée : uniquement des références indicatives"
        )
        self.preparation_toggle.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.participants_button.setToolTip("Sélectionner les personnages")
        self.participants_button.setAccessibleName("Personnages")
        header.global_details_rows.hide()
        # The parent disclosure is the only entry point to Préparation and
        # Sommaire, exactly as in the optimized reader and Dev UI.
        header.attach_preparation(self.preparation_scroll)
        self.preparation_toggle.toggled.connect(self._on_preparation_toggled)
        layout.insertWidget(0, header)
        layout.addLayout(work, 1)
        self.navigation.show_actual()
        self.refresh()

    def _sheet_title(self, index: int) -> str:
        return str(self.rows[index].get("title") or "").strip() or f"Fiche {index + 1}"

    @staticmethod
    def _button(text: str, name: str) -> QToolButton:
        return configure_unity_tool_button(
            QToolButton(), object_name=name, text=text, pointing=True,
        )

    def toggle_preparation(self) -> None:
        if self.preparation_toggle.isEnabled():
            self.preparation_toggle.setChecked(not self.preparation_toggle.isChecked())

    def _on_preparation_toggled(self, opened: bool) -> None:
        self._preparation_open = opened
        self.preparation_scroll.setVisible(
            opened and self.preparation_toggle.isEnabled()
        )
        # Disclosure accessibility and direction are owned by the shared header.

    def set_characters(self, character_keys: Iterable[str]) -> None:
        self.navigation.select_characters(character_keys)
        self.refresh()

    def _character_toggled(self, character_key: str, checked: bool) -> None:
        if character_key not in self._character_actions:
            return
        keys = list(self.navigation.selected_character_keys)
        if checked and character_key not in keys:
            keys.append(character_key)
        elif not checked:
            keys = [key for key in keys if key != character_key]
        self.set_characters(keys)
        self.selectedCharactersChanged.emit(self.navigation.selected_character_keys)

    def show_step(self, step_id: str) -> None:
        self.navigation.show_step(step_id)
        self.refresh()

    def show_actual(self) -> None:
        self.navigation.show_actual()
        self.refresh()

    def previous_step(self) -> None:
        self.navigation.previous_step()
        self.refresh()

    def next_step(self) -> None:
        self.navigation.next_step()
        self.refresh()

    def toggle_manual_current(self) -> None:
        step_id = self.navigation.viewed_step_id
        if step_id is None or not self.navigation.selected_character_keys:
            return
        all_done = all(
            self.navigation.progress.is_manual_step_completed(
                key, self.navigation.guide_id, step_id,
            ) for key in self.navigation.selected_character_keys
        )
        self.navigation.mark_manual_step(step_id, not all_done)
        self.refresh()

    def refresh(self) -> None:
        position = self.navigation.position()
        total_checks = position.total_steps * len(position.selected_character_keys)
        completed_checks = sum(position.completed_by_character.values())
        percent = clamped_percent(completed_checks, total_checks)
        self.global_progress_bar.setValue(percent)
        self.global_progress_value.setText(
            f"{percent} %" if total_checks else "—"
        )
        selected = set(position.selected_character_keys)
        self.participants_button.setText(f"Mes personnages ({len(selected)})")
        self.participants_button.setAccessibleName(self.participants_button.text())
        for key, action in self._character_actions.items():
            with QSignalBlocker(action):
                if action.isChecked() != (key in selected):
                    action.setChecked(key in selected)
        for key, button in self.character_icon_buttons.items():
            button.set_progress(
                self.navigation.completed_count(key), position.total_steps
            )
            with QSignalBlocker(button):
                if button.isChecked() != (key in selected):
                    button.setChecked(key in selected)
        current = position.viewed_step_id
        actual = position.actual_step_id
        self.actual_button.setEnabled(actual is not None)
        self.validate_button.setEnabled(
            current is not None and bool(position.selected_character_keys)
        )
        self.validate_button.setVisible(current is not None)
        all_validated = bool(current and position.selected_character_keys) and all(
            self.navigation.progress.is_manual_step_completed(
                key, self.navigation.guide_id, current,
            ) for key in position.selected_character_keys
        )
        self.validate_button.setChecked(all_validated)
        self.validate_button.setText("Valider")
        self.validate_button.setToolTip(
            "Annuler la validation manuelle de cette fiche pour les personnages sélectionnés"
            if all_validated else
            "Valider manuellement cette fiche pour les personnages sélectionnés"
        )
        if current is None:
            self.title_label.setText("Aucune fiche sélectionnée")
            self.body_label.setText(
                "Sélectionnez un personnage pour accéder à l’étape actuelle."
                if position.status == "NO_SELECTED_CHARACTER"
                else "Toutes les fiches du parcours sont terminées."
            )
            index = -1
        else:
            index = self.navigation.step_ids.index(current)
            row = self.rows[index]
            self.title_label.setText(self._sheet_title(index))
            body = str(row.get("content") or "Actions de cette étape non renseignées.")
            self.body_label.setText(linkify_travel_text(body).replace("\n", "<br>"))
        references = (
            visible_object_references(self.route, current) if current else ()
        )
        self.preparation_toggle.setText(f"À préparer ({len(references)})")
        self.compact_header.preparation_caption.setText(f"Préparation ({len(references)})")
        self.preparation_toggle.setEnabled(bool(references))
        self.compact_header.set_metric_available("preparation", bool(references))
        self.compact_header.set_metric_available("summary", bool(position.total_steps))
        self.preparation_scroll.setVisible(bool(references) and self._preparation_open)
        self.preparation_label.setText(
            "Références à vérifier (aucun achat présumé) :\n"
            + "\n".join(
                item.label
                + (" · facultatif" if item.optional_or_conditional else "")
                + (" · sur le trajet" if item.obtainable_on_route else "")
                + (f" · étape {item.needed_at_step}"
                   if item.needed_at_step != index + 1 else "")
                for item in references
            ) if references else ""
        )
        self.position_label.setText(
            f"FICHE {index + 1}" if index >= 0
            else "PARCOURS CONTINU"
        )
        self.compact_header.set_summary_position(index)
        self.previous_button.setEnabled(index > 0)
        self.next_button.setEnabled(index < position.total_steps - 1)
        self.progress_label.setText(
            "Suivi manuel : "
            + " · ".join(
                f"{key} {done}/{position.total_steps}"
                for key, done in position.completed_by_character.items()
            )
            if position.completed_by_character
            else "Aucun personnage sélectionné"
        )


__all__ = ["ContinuousGuideRoutePanel"]
