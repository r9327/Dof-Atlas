"""The one Guide reader: header, navigation and current sheet."""
from __future__ import annotations

import re
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QLabel,
    QLayout,
    QScrollArea,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from app.ui.components import (
    configure_unity_scroll_area,
    clear_unity_widget_layout,
    AtlasGuideProgressDonut, AtlasGuideParticipantPortrait,
    AtlasGuideReadingHeader, AtlasGuideReadingNav, AtlasGuideSheetHeader,
    set_unity_progress_counts,
)
from app.ui.unity_palette import (
    UNITY_GUIDE_READING_METRICS_PX as GUIDE_READING_METRICS,
)
from app.modules.encyclopedia.views.shared_manual_card import SharedGuideManualCard
from app.modules.encyclopedia.views.shared_manual_preparation import PreparationView, _PreparationNeed
from app.modules.encyclopedia.views.shared_manual_source_page import _GuideContinuousSourcePage


class SharedGuideManualView(PreparationView):
    """Guide-agnostic canonical manual road-book renderer."""

    def _clear_cards(self) -> None:
        """Detach prior sheets immediately; Qt may defer their destruction.

        Removing the layout item alone leaves the old sheet as a visible child
        until DeferredDelete is processed. Rapid page changes then temporarily
        paint both old and new guide pages.
        """
        clear_unity_widget_layout(self.cards_layout, hide_widgets=True)
        self.rendered_card_count = 0

    def _build_ui(self) -> None:
        # The shared reader must not inherit the legacy generated route's
        # blanket button rules or its opaque background.
        self.setObjectName("SharedGuideManualView")
        self.navigate_entity = None
        self._preparation_needs: tuple[_PreparationNeed, ...] = ()
        self._preparation_preview: tuple[tuple[str, str, int, int | None], ...] = ()
        self._preparation_loaded = False
        # Review-only checklist state is temporary UI, never game progression.
        self._preview_preparation_checked: dict[tuple[str, str, int | None], bool] = {}
        self._preparation_visible_limit = 80
        self._preparation_rows = []
        self._preparation_category_labels = []
        self._preparation_quantity_drafts = {}
        self._preparation_team = frozenset()
        self._participant_buttons: dict[str, AtlasGuideParticipantPortrait] = {}
        # One bounded SQLite detail per tick. A navigation change stops the
        # previous neighborhood before reading anything for the new sheet.
        self._catalog_prefetch_index: int | None = None
        self._catalog_prefetch_timer = QTimer(self)
        self._catalog_prefetch_timer.setInterval(16)
        self._catalog_prefetch_timer.timeout.connect(self._prefetch_catalog_slice)
        self._source_reflow_timer = QTimer(self)
        self._source_reflow_timer.setSingleShot(True)
        self._source_reflow_timer.timeout.connect(self._source_resize_reflow)
        self._source_rendered_pages_key = None
        self._source_rendered_anchor = None
        root = QVBoxLayout(self)
        # Qt's default layout minimum otherwise forces the guide wider than
        # the available viewport, preventing the compact labels from activating.
        root.setSizeConstraint(QLayout.SetNoConstraint)
        # Real shadows need an unpainted edge; 6px is enough without
        # expanding the header or sacrificing scroll space.
        root.setContentsMargins(6, 5, 6, 6)
        root.setSpacing(8)

        self._build_compact_header(root)
        self._build_preparation_panel(root)
        self._build_sheet_header(root)
        if getattr(self.service, "atlas_guide", None) is not None:
            from app.modules.encyclopedia.views.shared_manual_atlas_auto import AutoValidationNotice
            from app.modules.encyclopedia.views.shared_manual_atlas_pages import AtlasStepPages
            from app.modules.encyclopedia.views.shared_manual_atlas_view import AtlasGuideTools

            self.atlas_tools = AtlasGuideTools(self)
            self.step_pages = AtlasStepPages(self)
            self.sheet_header.title_label.hide()
            top: Any = self.sheet_header.layout().itemAt(0).layout()
            top.itemAt(1).layout().addWidget(AutoValidationNotice(self), 0, Qt.AlignmentFlag.AlignRight)
            top.insertWidget(1, self.atlas_tools.build_bar(), 1)

        self.scroll = configure_unity_scroll_area(QScrollArea(), borderless=True)
        self.scroll.setObjectName("GuideManualScroll")
        self.content = QWidget()
        self.content.setObjectName("GuideManualContent")
        self.cards_layout = QVBoxLayout(self.content)
        self.cards_layout.setContentsMargins(8, 2, 8, 8)
        self.cards_layout.setSpacing(GUIDE_READING_METRICS["reading_gap"])
        self.scroll.setWidget(self.content)
        root.addWidget(self.scroll, 1)

        nav = AtlasGuideReadingNav()
        self.reading_nav = nav
        self.prev_button = nav.previous_button
        self.next_button = nav.next_button
        self.validation_host = nav.validation_host
        self.validation_layout = nav.validation_layout
        self.prev_button.clicked.connect(lambda: self.navigate_relative(-1))
        self.next_button.clicked.connect(lambda: self.navigate_relative(1))
        root.addWidget(nav)


    def _build_compact_header(self, root: QVBoxLayout) -> None:
        guide_data = getattr(self.service, "guide", None)
        title = self._guide_title()
        header = AtlasGuideReadingHeader(
            title, image_path=getattr(self.service, "image_path", None) or getattr(guide_data, "image_path", None),
            category="dofus" if "dofus" in title.casefold() else "guide",
        )
        self.reading_header = header
        header.set_summary_provider(lambda: tuple(
            self._summary_card_title(card) for card in self.service.cards
        ))
        header.summaryRequested.connect(self._show_index)
        self.global_progress_bar = header.global_progress_bar
        self.global_progress_label = header.global_progress_label
        self.guide_icon_label = header.guide_icon_label
        self.guide_title_label = header.guide_title_label
        self.global_details_button = header.global_details_button
        self.global_details_panel = header.global_details_panel
        self.global_details_rows = header.global_details_rows
        self.global_details_layout = header.global_details_layout
        self.preparation_button = header.preparation_button
        self.preparation_bar = header.preparation_bar
        self.preparation_progress_label = header.preparation_progress_label
        self._metric_columns = {"Préparation": header.preparation_drawer}
        self._metric_caption_labels = {"Préparation": header.preparation_caption}
        self._compact_title_row = header.title_row
        self._header_content_layout = header.content_layout
        self.participants_button = header.participants_button
        self.participants_panel = header.participants_panel
        self.participants_layout = header.participants_layout
        self.global_details_button.toggled.connect(self._global_details_toggled)
        self.progress_donut = AtlasGuideProgressDonut(self)
        self.progress_donut.hide()
        self.donut_count_label = QLabel(self)
        self.donut_count_label.hide()
        self.nav_page_label = QLabel(self)
        self.nav_page_label.setObjectName("GuideManualNavPage")
        self.nav_page_label.hide()
        root.addWidget(header)
        self._refresh_source_reward_sections()

    @staticmethod
    def _summary_card_title(card: dict) -> str:
        title = str(card.get("manual_title") or card.get("destination") or "Fiche").strip()
        if card.get("manual_source") is not True or "source_step_id" not in card:
            return title
        # The shared Sommaire already supplies numbering. Strip only a
        # source step-number prefix, never words inside an authored title.
        stripped = re.sub(r"^(?:Step|Étape|Etape)\s+\d+\b\s*[:.\-–—]?\s*", "", title, flags=re.I)
        if stripped:
            return stripped
        # A review may have only a generated step label. Use its existing
        # first action or coordinate; do not manufacture a Quest title.
        sections = card.get("manual_sections") or {}
        for row in sections.get("now", ()) if isinstance(sections, dict) else ():
            if isinstance(row, dict):
                text = str(row.get("text") or "").strip()
                if text:
                    return text
        return str(card.get("manual_review_position") or card.get("destination") or "Fiche").strip()

    def _build_sheet_header(self, root: QVBoxLayout) -> None:
        header = AtlasGuideSheetHeader(total=len(self.service.cards))
        self.sheet_header = header
        self.guide_button = header.back_button
        self.guide_button.clicked.connect(lambda _checked=False: self._guide_button_clicked())
        self.sheet_title_label = header.title_label
        self.sheet_meta_label = QLabel(self)
        self.sheet_meta_label.hide()
        self.page_jump = header.page_jump
        self.page_jump.valueChanged.connect(
            lambda value: (
                self.step_pages.jump(value) if self.step_pages is not None
                else self._show_reading_page(value - 1)
                if self._is_continuous_source_reading()
                else self._show_index(value - 1)
            )
        )
        root.addWidget(header)
        self._sync_compact_action_labels()
        self._refresh_participants_panel()

    def _guide_title(self) -> str:
        title = str(getattr(self.service, "guide_title", "") or "").strip()
        return title or "Guide Succès"

    def _sync_compact_action_labels(self) -> None:
        """Preserve clickable actions and screen-reader names when space is scarce."""
        if not hasattr(self, "participants_button"):
            return
        count = len(self.selected_participant_keys())
        full_label = f"Mes personnages · {count}"
        # Icon-only participant selector: the count remains accessible through
        # its tooltip and accessibility label without stretching the header.
        self.participants_button.setText("")
        self._metric_caption_labels["Préparation"].setText(
            "À préparer" if self._is_imported_source_guide() or getattr(self, "_inspection_active", False)
            else "Préparation"
        )
        self.preparation_button.setToolTip("Ouvrir Prérequis et À préparer")
        self.preparation_button.setAccessibleName("Afficher Prérequis et À préparer")
        self.participants_button.setAccessibleName(full_label)
        self.participants_button.setToolTip(
            "Choisir les identités stables utilisées par la progression et les déplacements."
        )

    def refresh(self, *, reset_to_active: bool = False) -> None:
        self.service.reload_progress()
        self._refresh_participant_controls()
        if not self.service.available:
            self._sync_participant_step_completion()
            self.reading_header.set_metric_available("preparation", False)
            self.reading_header.set_metric_available("summary", False)
            self._render_missing_data()
            return
        actual_index = self._actual_index_for_participants()
        if actual_index is not None:
            self.active_index = actual_index
            if reset_to_active or not (0 <= self.view_index < len(self.service.cards)):
                self.view_index = actual_index
        self._preparation_loaded = False
        self._preparation_needs = ()
        self._preparation_preview = ()
        self._refresh_header()
        self._render_window()

    def go_active(self) -> None:
        index = self._actual_index_for_participants()
        if index is None:
            return
        self.active_index = index
        self._show_index(index)

    def _refresh_header(self) -> None:
        keys = self._progress_participant_keys()
        progress_rows: list[tuple[int, int]] = []
        # Imported sources have a canonical bulk snapshot. Use the same
        # snapshot for individual totals and the intersection, not two
        # rounds of progress-file freshness checks for every selected player.
        source_flags: list[bytes] = []
        bulk_source = (
            len(keys) > 1 and self._is_imported_source_guide()
            and callable(getattr(self.service, "route_completion_flags", None))
        )
        for character_key in keys:
            try:
                if bulk_source:
                    flags = self._completion_flags(character_key)
                    source_flags.append(flags)
                    progress_rows.append((sum(flags), len(flags)))
                else:
                    progress_rows.append(self.service.route_sheet_progress(character_key))
            except (AttributeError, KeyError, TypeError, ValueError):
                progress_rows = []
                break
        if progress_rows and all(total > 0 for _completed, total in progress_rows):
            total = max(total for _completed, total in progress_rows)
            # Common progress is the intersection of completed sheet IDs.
            # The minimum of two counts is not evidence of shared completion.
            if len(keys) > 1:
                if bulk_source:
                    completed = sum(all(flags) for flags in zip(*source_flags))
                elif callable(getattr(self.service, "route_completion_flags", None)):
                    completed = sum(
                        all(flags) for flags in zip(*(self._completion_flags(key) for key in keys))
                    )
                else:
                    completed = self._common_sheet_count(keys, self.service.cards, self._card_complete)
            else:
                completed = min(done for done, _total in progress_rows)
            percent = set_unity_progress_counts(self.global_progress_bar, completed, total)
            self.progress_donut.set_percent(percent)
            self.global_progress_label.setText(f"{percent} %")
            self.donut_count_label.setText(f"{completed} fiches validées")
        else:
            self.progress_donut.set_percent(None)
            self.global_progress_bar.setRange(0, 1)
            self.global_progress_bar.setValue(0)
            self.global_progress_label.setText("—")
            self.donut_count_label.setText("Fiches à valider")

        self._refresh_preparation_metric()
        self._sync_compact_action_labels()
        if self.global_details_panel.isVisible():
            self._refresh_global_details()
        # _refresh_preparation_metric owns the declared gate count, including
        # imported sources; do not scan the same cards a second time here.

        total_cards = len(self.service.cards)
        index = max(0, min(self.view_index, max(0, total_cards - 1)))
        card = self.service.cards[index] if total_cards else {}
        # Chapter IDs remain internal for navigation and preparation only.
        self.sheet_meta_label.clear()
        self.sheet_meta_label.hide()
        title = str(card.get("manual_title") or card.get("destination") or "Fiche").strip()
        # Ganymède uses English "Step" in the DOM even for the French guide.
        # Localize only the visible reader heading; the original step title
        # remains intact in the source snapshot and fidelity contract.
        if card.get("manual_source") is True and "source_step_id" in card:
            title = re.sub(r"^Step (?=\d+\b)", "Étape ", title)
        if self.step_pages is not None:
            self.step_pages.refresh_counter()
            self.atlas_tools.header.follow_page(self.step_pages.current())
            self.atlas_tools.refresh_quest()
        elif self._is_continuous_source_reading():
            # Continuous authored reading: no generated 'Étape', no repeated
            # Quest titles. Progress remains bound to original source IDs.
            pages = self._source_reading_pages()
            page_number = self._source_current_page_number(pages)
            count = max(1, len(pages))
            self.sheet_title_label.clear()
            self.sheet_title_label.hide()
            self.nav_page_label.setText(f"{page_number + 1}/{count}")
            self.sheet_header.set_page(page_number + 1, count)
        else:
            self.sheet_title_label.setText(title)
            self.sheet_title_label.show()
            self.nav_page_label.setText(f"{index + 1 if total_cards else 0}/{total_cards}")
            self.sheet_header.set_page(index + 1, total_cards)
        self.reading_header.set_summary_position(index if total_cards else -1)
        self.reading_header.set_metric_available("summary", bool(total_cards) and self.step_pages is None)

    def set_character_key(self, character_key: str) -> None:
        # The base setter invokes refresh() synchronously. Invalidate the
        # previous browsing context BEFORE it redraws the open preparation;
        # otherwise it briefly restores stale quantities, then clears the
        # model while leaving those stale widgets visible.
        if (character_key or "") != self.character_key:
            self._preparation_quantity_drafts.clear()
            self._preparation_loaded = False
            self._preparation_needs = ()
            self._preparation_preview = ()
        super().set_character_key(character_key)
        self._refresh_participant_controls()

    def _show_index(self, index: int) -> None:
        # Keep source-identity lookup for Route progress, Quest links and
        # native callers. Only explicit reading pagination sets page override.
        if self._is_continuous_source_reading():
            self._source_page_override = None
        super()._show_index(index)

    def navigate_relative(self, delta: int) -> None:
        if self.step_pages is not None:
            self.step_pages.turn(int(delta))
        elif self._is_continuous_source_reading():
            self._show_reading_page(self._source_current_page_number() + int(delta))
        else:
            self._show_index(self.view_index + int(delta))

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        if hasattr(self, "participants_button"):
            self._sync_compact_action_labels()
        if hasattr(self, "_source_reflow_timer") and self.service.cards:
            card = self.service.cards[max(0, min(self.view_index, len(self.service.cards) - 1))]
            if card.get("manual_source") is True and "source_step_id" in card:
                self._source_reflow_timer.start(0)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)
        self._watch_connections(True)
        # The catalogue can build a reader before making it visible. Measure
        # the actual viewport after Qt lays it out, through the same timer.
        if hasattr(self, "_source_reflow_timer") and self.service.cards:
            card = self.service.cards[max(0, min(self.view_index, len(self.service.cards) - 1))]
            if card.get("manual_source") is True and "source_step_id" in card:
                self._source_reflow_timer.start(0)

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().hideEvent(event)
        self._watch_connections(False)

    def _render_window(self, *, reset_scroll: bool = False) -> None:
        self._catalog_prefetch_timer.stop()
        self._catalog_prefetch_index = None
        self._clear_cards()
        if not self.service.cards:
            self._sync_participant_step_completion()
            return
        # One actual source fiche is often short. Do not paint a huge empty
        # bordered scroll panel below it: the original authored sheet keeps
        # its indexed glass and real content height instead.
        source_scroll = self._is_imported_source_guide() or self._is_continuous_source_reading()
        scroll_name = (
            "GuideManualSourceScroll" if source_scroll
            else "GuideManualScroll"
        )
        if self.scroll.objectName() != scroll_name:
            self.scroll.setObjectName(scroll_name)
            self.scroll.style().unpolish(self.scroll)
            self.scroll.style().polish(self.scroll)
        index = max(0, min(self.view_index, len(self.service.cards) - 1))
        if self._is_continuous_source_reading():
            self._sync_participant_step_completion()
            pages = self._source_reading_pages()
            page_idx = self._source_current_page_number(pages)
            entries = pages[page_idx] if pages else ()
            self._source_rendered_pages_key = self._source_pages_cache_key
            self._source_rendered_anchor = entries[0] if entries else None
            widget = _GuideContinuousSourcePage(entries, parent=self.content)
            self.cards_layout.addWidget(widget)
            widget.show()
            self.rendered_card_count = 1
            # One page is purely presentation. Never silently mark multiple
            # original source fiches as validated by one checkbox.
            self.validation_host.hide()
            self.prev_button.setEnabled(page_idx > 0)
            self.next_button.setEnabled(page_idx + 1 < len(pages))
            self.guide_button.setToolTip(
                "Revenir au Guide actif." if index != self.active_index
                else "Retour au catalogue des guides."
            )
            self.cards_layout.addStretch(1)
            if reset_scroll:
                self._reset_scroll_to_top()
            return
        if self.step_pages is not None:
            self.step_pages.render(reset_scroll=reset_scroll)
            self.atlas_tools.after_render()
            return
        for number in self._reading_step_range(index):
            card = self.service.cards[number]
            active = number == index
            review_only = card.get("manual_review_only") is True
            if active and not review_only:
                self._add_manual_order_choice(card)
            widget = self._mount_sheet(
                number,
                show_header_title=not active and not (
                    card.get("manual_source") is True and "source_step_id" in card
                ),
                page_validation_callback=(
                    (lambda checked, sheet=card, sheet_index=number,
                     team=self._progress_participant_keys() if callable(
                         getattr(self.service, "can_write_progress", None)
                     ) else None: (
                        self._page_toggled_for_participants(
                            sheet, sheet_index, bool(checked), expected_keys=team,
                        )
                    )) if active and not review_only else None
                ),
            )
            if active and not review_only:
                authorized = self._sync_validation_control(widget.page_check, card, number)
                self._sync_participant_step_completion(card if authorized else None, number)
                self._set_validation_widget(widget.page_check)
                self.validation_host.show()
            else:
                if active:
                    self._sync_participant_step_completion()
                # Read-only source review and inactive read-ahead cards have
                # no validation control or progress-write callback.
                # Read-ahead cards are informational only; progress and
                # selected identity always belong to the active source step.
                widget.page_check.setEnabled(False)
                widget.page_check.hide()
            self.cards_layout.addWidget(widget)
            widget.show()
            self.rendered_card_count += 1
        self.cards_layout.addStretch(1)
        # Schedule neighbor disk reads after the visible Qt sheets are ready.
        if callable(getattr(self.service, "prefetch_route_near", None)):
            self._catalog_prefetch_index = index
            self._catalog_prefetch_timer.start()
        self.prev_button.setEnabled(index > 0)
        self.next_button.setEnabled(index < len(self.service.cards) - 1)
        self.guide_button.setToolTip(
            "Revenir à la fiche Guide active."
            if index != self.active_index
            else "Retour au choix des Guides."
        )
        if reset_scroll:
            self._reset_scroll_to_top()

    def _mount_sheet(self, number: int, **options: Any) -> SharedGuideManualCard:
        """One sheet of the route, connected to the shared navigation."""
        card = self.service.cards[number]
        widget = SharedGuideManualCard(self.service, self.character_key, card, number, **options)
        if card.get("manual_source") is True and "source_step_id" in card:
            self._configure_imported_sheet_layout(widget, card)
        widget.questRequested.connect(self._open_quest_from_card)
        widget.entityRequested.connect(self._open_entity_from_card)
        return widget

    def _prefetch_catalog_slice(self) -> None:
        """Allow event processing between adjacent catalog-detail reads."""
        index = self._catalog_prefetch_index
        prefetch = getattr(self.service, "prefetch_route_near", None)
        if index is None or not callable(prefetch) or index != self.view_index:
            self._catalog_prefetch_timer.stop()
            return
        if not prefetch(index, max_reads=1):
            self._catalog_prefetch_timer.stop()

    def _open_entity_from_card(self, entity_type: str, entity_id: int) -> None:
        """Route through the shared navigator; never fabricate a Bestiary page."""
        navigator = self.navigate_entity
        if callable(navigator) and navigator(
            entity_type, entity_id, source="guide",
        ):
            return
        label = ("Fiche Succès indisponible" if entity_type == "achievement"
                 else "Fiche Bestiaire indisponible")
        QToolTip.showText(QCursor.pos(), label, self)
        QTimer.singleShot(800, self, QToolTip.hideText)

    def _open_quest_from_card(self, quest_id: int, stage_id: str, index: int) -> None:
        navigator = self.navigate_entity
        if not callable(navigator):
            return
        guide_id = str(getattr(self.service, "guide_id", "") or "guide_complet")
        navigator(
            "quest",
            int(quest_id),
            source="guide_gps",
            guide_id=guide_id,
            guide_stage_id=str(stage_id or ""),
            guide_index=int(index),
        )


__all__ = ["SharedGuideManualCard", "SharedGuideManualView"]
