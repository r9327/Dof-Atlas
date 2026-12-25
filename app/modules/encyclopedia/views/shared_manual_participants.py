"""Team of the Guide reader: portraits, progress and sheet validation."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QSignalBlocker, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from app.core.character_identity import is_character_key
from app.core.numbers import clamped_percent
from app.modules.encyclopedia.views.guide_ultime_manual_view import (
    GuideUltimeManualView,
)
from app.ui.components import (
    clear_unity_widget_layout,
    AtlasButton,
    AtlasGuideParticipantPortrait,
    atlas_guide_symbol_icon as _guide_symbol_icon,
)
from app.ui.guide_fields import AtlasGuideNote
from app.ui.theme import PALETTE



SHORT_NAME = 4
CONNECTION_CHECK_MS = 1000  # reads file dates only; nothing is loaded while they do not change


class ParticipantsView(GuideUltimeManualView):
    """Selected characters and their validation of the current sheet.

    Only the characters the Organizer sees connected take part. A selected one
    that disconnects keeps its saved selection and progress, and is left alone.
    """

    # Set by the concrete reader when it builds its widgets.
    participants_button: Any
    participants_layout: Any
    validation_host: Any
    _participant_buttons: Any
    _preparation_quantity_drafts: Any
    step_pages: Any = None  # set for a guide read several steps at a time
    if TYPE_CHECKING:
        def _sync_compact_action_labels(self) -> None: ...
        def _render_window(self, *, reset_scroll: bool = False) -> None: ...

    _show_all_characters = False
    _connection_notice: QFrame | None = None
    _header_content_layout: Any
    _connection_timer: QTimer | None = None

    def selected_participant_keys(self) -> tuple[str, ...]:
        """The chosen characters that are connected, or ticked by hand among all of them."""
        connected = {row.key for row in self.participant_service.available_characters() if row.connected}
        by_hand = self._offline_keys if self._show_all_characters else set()
        return tuple(key for key in super().selected_participant_keys() if key in connected or key in by_hand)

    @property
    def _offline_keys(self) -> set[str]:
        """Offline characters picked while all of them are shown; never remembered."""
        return self.__dict__.setdefault("_offline_picks", set())

    def shown_people(self) -> tuple[bool, frozenset[str]]:
        """What the reader changed for this visit only: everyone shown, and who was picked among them."""
        return self._show_all_characters, frozenset(self._offline_keys)

    def show_people(self, people: tuple[bool, frozenset[str]]) -> None:
        if people[0]:
            self._show_all_toggled(True)
            self._offline_keys.update(people[1])
            self._participants_changed()

    def _show_all_toggled(self, shown: bool) -> None:
        self._show_all_characters = shown
        self._offline_keys.clear()
        self._participants_changed()
        if shown:
            self.participants_button.setChecked(True)

    def _participants_changed(self) -> None:
        """New team, same step: totals, ticks and portraits follow without reopening the guide."""
        self._preparation_loaded = False
        self._preparation_needs = ()
        self._preparation_preview = ()
        self._preparation_quantity_drafts.clear()
        self._refresh_participants_panel()
        if self.service.available:
            self._refresh_header()
            self._render_window()

    def _watch_connections(self, watching: bool) -> None:
        """While the guide is on screen, follow the characters that connect and leave."""
        if self._connection_timer is None:
            self._connection_timer = QTimer(self)
            self._connection_timer.setInterval(CONNECTION_CHECK_MS)
            self._connection_timer.timeout.connect(self._check_connections)
        if watching:
            self._check_connections()
            self._connection_timer.start()
        else:
            self._connection_timer.stop()

    def _check_connections(self) -> None:
        characters = tuple(self.participant_service.available_characters())
        if self._participant_roster_signature(characters) != getattr(self, "_last_participant_roster_signature", None):
            self._participants_changed()

    def _participant_source_signature(self) -> tuple[object, ...]:
        from app.services.quest_character_cache import quest_character_source_signature

        service = self.participant_service
        profile_path = getattr(service, "profile_path", None)
        client_index_path = getattr(service, "client_index_path", None)
        binding_path = getattr(service, "binding_path", None)
        if any(path is None for path in (profile_path, client_index_path, binding_path)):
            # Some in-memory participant providers expose no files. Never
            # guess a source signature or turn their absence into a UI crash.
            return ("in_memory_participants", id(service))
        return quest_character_source_signature(
            profile_path,
            client_index_path,
            binding_path=binding_path,
        )

    @staticmethod
    def _participant_roster_signature(characters) -> tuple:
        return tuple(
            (character.key, character.label, getattr(character, "class_key", ""), bool(character.connected))
            for character in characters
        )

    def _refresh_participant_controls(self) -> None:
        characters = tuple(self.participant_service.available_characters())
        source = self._participant_source_signature()
        roster = self._participant_roster_signature(characters)
        if (source != getattr(self, "_last_participant_source_signature", None)
                or roster != getattr(self, "_last_participant_roster_signature", None)):
            self._refresh_participants_panel(characters=characters, source=source)
        else:
            self._refresh_participant_progress(characters=characters)

    def _refresh_participants_panel(self, *, characters=None, source=None) -> None:
        everyone = tuple(self.participant_service.available_characters()) if characters is None else characters
        characters = everyone if self._show_all_characters else tuple(row for row in everyone if row.connected)
        self._last_participant_source_signature = (
            self._participant_source_signature() if source is None else source
        )
        self._last_participant_roster_signature = self._participant_roster_signature(everyone)
        clear_unity_widget_layout(self.participants_layout, detach_widgets=False, hide_widgets=True)
        self._participant_buttons.clear()
        selected = set(self.selected_participant_keys())
        classes = [getattr(character, "class_key", "") for character in characters]
        for character in characters:
            progress = self._participant_progress(character.key)
            button = AtlasGuideParticipantPortrait(
                character.key,
                progress=progress,
            )
            button.setChecked(character.key in selected)
            icon_path, class_label = self._participant_icon(character)
            if icon_path:
                from app.modules.encyclopedia.services.image_service import ENCYCLOPEDIA_IMAGE_SERVICE
                pixmap = ENCYCLOPEDIA_IMAGE_SERVICE.load_scaled(Path(icon_path), button.iconSize())
                if not pixmap.isNull():
                    button.setIcon(QIcon(pixmap))
            if button.icon().isNull():
                button.setIcon(
                    _guide_symbol_icon(button, "people", color=PALETTE["TEXT_SOFT"])
                )
            button.setProperty("guideClassLabel", class_label)
            button.set_participant_tooltip(self._participant_tooltip(character, class_label, progress))
            button.setAccessibleName(character.label)
            button.toggled.connect(
                lambda checked, key=character.key: self._participant_toggled(key, checked)
            )
            self._participant_buttons[character.key] = button
            self.participants_layout.addWidget(button)
            if classes.count(getattr(character, "class_key", "")) > 1:
                # Two portraits of the same class look alike: the start of the name tells them apart.
                short = AtlasGuideNote(character.label[:SHORT_NAME])
                short.setToolTip(character.label)
                self.participants_layout.addWidget(short)
        self._refresh_connection_notice(everyone)
        self.participants_layout.addStretch(1)
        self._sync_compact_action_labels()

    def _refresh_connection_notice(self, everyone: tuple[Any, ...]) -> None:
        """Say when nobody is connected, with the quiet way to every character."""
        connected = any(character.connected for character in everyone)
        if self._connection_notice is None:
            if connected:
                return
            self._connection_notice = QFrame(self)
            row = QHBoxLayout(self._connection_notice)
            row.setContentsMargins(0, 0, 0, 0)
            self.connection_label = AtlasGuideNote("")
            self.show_all_button = AtlasButton("", size="compact")
            self.show_all_button.clicked.connect(
                lambda _checked=False: self._show_all_toggled(not self._show_all_characters))
            row.addWidget(self.connection_label, 1)
            row.addWidget(self.show_all_button)
            self._header_content_layout.insertWidget(1, self._connection_notice)
        self.connection_label.setText("" if connected else "Aucun personnage connecté")
        self.show_all_button.setText(
            "Seulement les connectés" if self._show_all_characters else "Voir tous mes personnages")
        self.show_all_button.setVisible(bool(everyone))
        self._connection_notice.setVisible(not connected or self._show_all_characters)

    @staticmethod
    def _participant_tooltip(character, class_label: str, progress: int | None) -> str:
        status = "en ligne" if character.connected else "hors ligne"
        progress_label = f"{progress} %" if progress is not None else "progression inconnue"
        return (
            f"{character.label} · {class_label or 'classe inconnue'} · "
            f"{progress_label} · {status}"
        )

    def _refresh_participant_progress(self, *, characters=None) -> None:
        """Refresh saved selection, status and progress without recreating portraits."""
        if characters is None:
            characters = self.participant_service.available_characters()
        selected = set(self.selected_participant_keys())
        for character in characters:
            button = self._participant_buttons.get(character.key)
            if button is None:
                continue
            checked = character.key in selected
            if button.isChecked() != checked:
                with QSignalBlocker(button):
                    button.setChecked(checked)
            progress = self._participant_progress(character.key)
            button.set_percent(progress)
            class_label = str(button.property("guideClassLabel") or "")
            button.set_participant_tooltip(self._participant_tooltip(character, class_label, progress))
        self._sync_compact_action_labels()

    def _sync_participant_step_completion(
        self, card: dict[str, Any] | None = None, index: int = 0,
    ) -> None:
        for key, button in self._participant_buttons.items():
            button.set_step_completed(
                card is not None and is_character_key(key) and self._card_complete(key, card, index)
            )

    def _participant_icon(self, character) -> tuple[str, str]:
        """Render portraits from the verified identity, never a window-name guess."""
        from app.pages.organizer.common import (
            DOFUS_CLASS_DEFINITIONS,
            class_icon_candidates,
        )

        class_key = str(getattr(character, "class_key", "") or "").strip().casefold()
        definition = DOFUS_CLASS_DEFINITIONS.get(class_key)
        if not definition:
            return "", ""
        label = str(definition["label"])
        for path in class_icon_candidates(class_key):
            if path.is_file():
                return str(path), label
        return "", label

    def _participant_progress(self, character_key: str) -> int | None:
        try:
            completed, total = self.service.route_sheet_progress(character_key)
        except (AttributeError, KeyError, TypeError, ValueError):
            return None
        return clamped_percent(completed, total) if total > 0 else None

    def _progress_participant_keys(self) -> tuple[str, ...]:
        # A global character is a browsing context, never implicit consent to
        # change that character's saved progression.
        known = {row.key for row in self.participant_service.available_characters()}
        return tuple(key for key in self.selected_participant_keys() if key in known)

    def _card_complete(self, character_key: str, card: dict[str, Any], index: int) -> bool:
        state_getter = getattr(self.service, "card_state", None)
        if callable(state_getter):
            try:
                return bool(state_getter(character_key, card, index).complete)
            except (AttributeError, KeyError, TypeError, ValueError):
                pass
        automatic = getattr(self.service, "card_auto_complete", None)
        checked = getattr(self.service, "page_checked", None)
        return bool(
            (callable(automatic) and automatic(character_key, card))
            or (callable(checked) and checked(character_key, card, index))
        )

    def _completion_flags(self, character_key: str) -> bytes:
        getter = getattr(self.service, "route_completion_flags", None)
        if callable(getter):
            flags = getter(character_key)
            if len(flags) == len(self.service.cards):
                return flags
        return bytes(
            self._card_complete(character_key, card, index)
            for index, card in enumerate(self.service.cards)
        )

    def _participant_toggled(self, character_key: str, checked: bool) -> None:
        # The saved choice also holds characters that are not connected now.
        selected = list(self.participant_service.selected_keys())
        self._offline_keys.discard(character_key)
        if checked:
            self._offline_keys.add(character_key)
        if checked and character_key not in selected:
            selected.append(character_key)
        elif not checked:
            selected = [key for key in selected if key != character_key]
        self.participant_service.save_selected_keys(selected)
        self._sync_compact_action_labels()
        self._preparation_loaded = False
        self._preparation_needs = ()
        self._preparation_preview = ()
        # Counts belong to the previous team composition, not the new one.
        # Keep quantity drafts session-local but never apply the old team's
        # stock to a different participant selection.
        self._preparation_quantity_drafts.clear()
        self._preparation_visible_limit = 80
        self._refresh_header()
        # Selection changes must immediately replace the live Valider control.
        self._render_window()

    def _actual_index_for_participants(self) -> int | None:
        keys = self._progress_participant_keys()
        if not keys or not self.service.cards:
            return None
        indexes: list[int] = []
        for character_key in keys:
            try:
                done, total = self.service.route_sheet_progress(character_key)
                if total <= 0:
                    return None  # Unknown route: do not invent a current sheet.
                if done >= total:
                    continue  # All sheets completed: no phantom final-sheet target.
                indexes.append(int(self.service.first_incomplete_index(character_key)))
            except (AttributeError, KeyError, TypeError, ValueError):
                return None
        return max(0, min(len(self.service.cards) - 1, min(indexes))) if indexes else None

    def _follow_active_after_progress_change(self) -> None:
        previous = self.active_index
        # Every progress edit can change the remaining inventory, including
        # the *final* sheet completion where there is no next active index.
        # Invalidate before the end-of-route branch so an open À préparer
        # drawer never keeps requirements from a finished route.
        self._preparation_loaded = False
        self._preparation_needs = ()
        self._preparation_preview = ()
        actual_index = self._actual_index_for_participants()
        self._refresh_participant_controls()
        if actual_index is None:
            # End-of-route and empty-selection transitions must replace the
            # live validation button, not keep its previous checked/label state.
            self._refresh_header()
            self._render_window()
            return
        self.active_index = actual_index
        shown = self.step_pages.current() if self.step_pages is not None else (self.view_index,)
        moved = previous in shown and actual_index not in shown
        if moved:
            self.view_index = actual_index
        self._refresh_header()
        self._render_window(reset_scroll=moved)

    @staticmethod
    def _common_sheet_count(keys, cards, is_complete) -> int:
        """Count sheet identities completed by ALL selected characters."""
        return sum(
            1 for index, card in enumerate(cards)
            if all(is_complete(key, card, index) for key in keys)
        )

    def _validation_status(self, card: dict[str, Any], index: int):
        keys = self._progress_participant_keys()
        statuses = []
        for key in keys:
            automatic = bool(self.service.card_auto_complete(key, card))
            manual = bool(self.service.page_checked(key, card, index))
            blocking = getattr(self.service, "manual_order_choice_blocking", None)
            blocked = bool(callable(blocking) and blocking(key, card))
            statuses.append((key, automatic, manual, blocked))
        return statuses

    def _sync_validation_control(self, button: QPushButton, card: dict[str, Any], index: int) -> bool:
        statuses = self._validation_status(card, index)
        all_done = bool(statuses) and all(auto or manual for _, auto, manual, _ in statuses)
        blocked = any(blocked and not (auto or manual) for _, auto, manual, blocked in statuses)
        reversible = any(manual for _, _, manual, _ in statuses)
        batcher = getattr(getattr(self.service, "guide_progress", None), "set_manual_steps_for_characters", None)
        page_key = getattr(self.service, "page_key", None)
        enabled = (not statuses) or (bool(statuses) and callable(batcher) and callable(page_key)
                                   and not blocked and (not all_done or reversible))
        if not statuses:
            label, hint = "Valider", "Choisissez d'abord un personnage avec le bouton portrait ; ce clic ouvre le sélecteur."
        elif blocked:
            source_reason = getattr(self.service, "manual_validation_block_reason", None)
            if callable(source_reason):
                label, hint = "Prérequis à vérifier", str(source_reason())
            else:
                label, hint = "Choisir l’ordre", "Une fiche de la sélection est bloquée : terminez le choix d’ordre avant de valider."
        elif all_done and reversible:
            label, hint = "Valider", "Retirer uniquement les coches manuelles ; les preuves automatiques sont conservées."
        elif all_done:
            label, hint = "Valider", "Fiche déjà validée automatiquement pour tous les personnages sélectionnés."
        else:
            label, hint = "Valider", "Valider la fiche pour les personnages sélectionnés qui en ont besoin."
        if statuses and (not callable(batcher) or not callable(page_key)):
            hint = "Sauvegarde multi-personnages indisponible : aucune écriture autorisée."
        source_authorized = getattr(self.service, "can_write_progress", None)
        authorized = not callable(source_authorized) or source_authorized() is True
        if not authorized:
            # The shared renderer also serves staged source previews. A route
            # that was never certified or was revoked must not write through
            # the direct GuideProgressService multi-character batch method.
            enabled = False
            hint = "Parcours source non autorisé : validation désactivée."
        with QSignalBlocker(button):
            button.setChecked(all_done)
            button.setText(label)
            button.setEnabled(enabled)
            button.setToolTip(hint)
        return authorized

    def _page_toggled_for_participants(
        self, card: dict[str, Any], index: int, checked: bool,
        *, expected_keys: tuple[str, ...] | None = None,
    ) -> None:
        # Ignore deferred signals from an old card after navigation.
        if not self._sheet_is_shown(card, index):
            return
        if self._write_sheet(card, index, checked, expected_keys=expected_keys) is None:
            self._render_window()
        else:
            self._follow_active_after_progress_change()

    def _sheet_is_shown(self, card: dict[str, Any], index: int) -> bool:
        shown = self.step_pages.rendered if self.step_pages is not None else (self.view_index,)
        return index in shown and index < len(self.service.cards) and self.service.cards[index] is card

    def _write_sheet(
        self, card: dict[str, Any], index: int, checked: bool, *,
        expected_keys: tuple[str, ...] | None = None, only: tuple[str, ...] | None = None,
    ) -> tuple[str, ...] | None:
        """Tick or untick one sheet; the characters changed, or None when nothing was written."""
        service = self.service
        source_authorized = getattr(self.service, "can_write_progress", None)
        if callable(source_authorized) and (
            source_authorized() is not True or self.service is not service
            or not self._sheet_is_shown(card, index)
        ):
            return None
        self.service.reload_progress()
        take_snapshot = getattr(service, "source_stage_write_snapshot", None)
        snapshot = take_snapshot(service.page_key(card, index)) if callable(take_snapshot) else None
        statuses = self._validation_status(card, index)
        if expected_keys is not None and tuple(row[0] for row in statuses) != expected_keys:
            return None
        all_done = bool(statuses) and all(auto or manual for _, auto, manual, _ in statuses)
        blocked = any(blocked and not (auto or manual) for _, auto, manual, blocked in statuses)
        if not statuses:
            # A visible "Valider" must never silently write to the browsing
            # character. Open the explicit portrait selector on first click.
            self.participants_button.setChecked(True)
            return None
        if blocked or (only is None and checked == all_done):
            return None
        # A mixed team click fills only incomplete manual states; undo removes
        # only manually checked states without erasing quest/success evidence.
        targets = (
            tuple(key for key, auto, manual, _ in statuses if not auto and not manual)
            if checked else tuple(key for key, _, manual, _ in statuses if manual and (only is None or key in only))
        )
        batcher = getattr(getattr(self.service, "guide_progress", None), "set_manual_steps_for_characters", None)
        page_key = getattr(self.service, "page_key", None)
        if not targets or not callable(batcher) or not callable(page_key):
            return None
        from app.modules.encyclopedia.services.guide_ultime_generated_service import GUIDE_ULTIME_PROGRESS_ID
        progress_id = str(getattr(self.service, "progress_id", None) or GUIDE_ULTIME_PROGRESS_ID)
        # The source gate evaluator can call external code. Recheck approval
        # and the explicit team after evaluation and immediately before CAS.
        if callable(source_authorized) and (
            source_authorized() is not True
            or self.service is not service
            or self._progress_participant_keys() != tuple(row[0] for row in statuses)
            or not self._sheet_is_shown(card, index)
        ):
            return None
        # Every team status must still refer to the prerequisites it was read from.
        if card.get("manual_review_only") is True or (
            snapshot is not None and not service.source_stage_write_snapshot_current(
                page_key(card, index), snapshot, require_gates=checked,
            )
        ):
            return None
        try:
            batcher(
                targets, progress_id, page_key(card, index), checked,
                expected_completed={key: manual for key, _, manual, _ in statuses if key in targets},
                **({"undo": True} if only is not None else {}),  # a tick just given and taken back
            )
        except RuntimeError:
            # Another instance updated the same page after we read its state.
            # The compare-and-swap service rejects the entire stale batch.
            self.validation_host.setToolTip("Progression modifiée ailleurs ; l’état a été rechargé.")
            return ()
        return targets

    def _add_manual_order_choice(self, card: dict[str, Any]) -> None:
        # Order selection is per character and can be irreversible. Unlike
        # ordinary page validation, never write an unselected browsing
        # character's Order or apply one click to multiple profiles.
        keys = self._progress_participant_keys()
        required = getattr(self.service, "manual_order_choice_required", None)
        if not callable(required) or not any(required(key, card) for key in keys):
            return
        if len(keys) != 1:
            notice = QFrame()
            notice.setObjectName("GuideManualOrderChoice")
            layout = QVBoxLayout(notice)
            layout.setContentsMargins(14, 11, 14, 11)
            label = QLabel(
                "Choisis un seul personnage dans le sélecteur pour définir son Ordre Bonta."
            )
            label.setObjectName("GuideManualOrderDetail")
            label.setWordWrap(True)
            layout.addWidget(label)
            self.cards_layout.addWidget(notice)
            return
        super()._add_manual_order_choice(card, character_key=keys[0])

    def _select_manual_order(
        self, order_name: str, character_key: str | None = None,
    ) -> None:
        keys = self._progress_participant_keys()
        if len(keys) != 1 or character_key != keys[0]:
            return
        self.service.set_bonta_order(character_key, order_name)
        self._follow_active_after_progress_change()
