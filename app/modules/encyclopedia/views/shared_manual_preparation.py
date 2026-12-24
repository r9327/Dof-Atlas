"""Preparation panel of the Guide reader: needs, stock and filters."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.core.item_artwork import item_icon_path
from app.modules.encyclopedia.services.guide_preparation_model import (
    PREPARATION_CATEGORIES, TeamPreparationNeed, aggregate_route_team_remaining, matches_preparation_category,
    preparation_progress_item_key, preparation_ready_key,
    preparation_stock_presentation,
)
from app.ui.components import (
    AtlasButton, clear_unity_widget_layout,
    AtlasGuidePreparationPanel, AtlasGuidePreparationRow, AtlasGuidePreparationSummary,
    atlas_preparation_copy_button,
)
from app.modules.encyclopedia.services.image_service import ENCYCLOPEDIA_IMAGE_SERVICE
from app.ui.unity_palette import (
    UNITY_CONTROL_SIZES_PX, UNITY_GUIDE_READING_METRICS_PX as GUIDE_READING_METRICS,
)
from app.modules.encyclopedia.views.shared_manual_source_view import SourceGuideView
from app.modules.encyclopedia.views.shared_manual_card_text import _guide_entity_icon_path


_PreparationNeed = TeamPreparationNeed


class PreparationView(SourceGuideView):
    """Items the selected team still has to gather."""

    # Set by the concrete reader when it builds its widgets.
    global_details_button: Any
    preparation_bar: Any
    preparation_button: Any
    preparation_progress_label: Any
    _preparation_category_labels: Any
    _preparation_rows: Any

    def _refresh_preparation_metric(self) -> None:
        """Resolve the metric on parent open, but only build an expanded drawer."""
        if self.global_details_button.isChecked() and not self._preparation_loaded:
            self._load_preparation_needs()
            available = bool(self._preparation_needs or self._preparation_preview or self._is_imported_source_guide())
            if not available:
                self._clear_preparation_rows()
            self.reading_header.set_metric_available("preparation", available)
            if available and self.preparation_button.isChecked():
                self._render_preparation(self._selected_preparation_filter())
        else:
            self._update_preparation_progress()

    def _build_preparation_panel(self, root: QVBoxLayout) -> None:
        categories = tuple(category for category in PREPARATION_CATEGORIES
                           if category != "Prérequis" or not self._is_imported_source_guide())
        panel = AtlasGuidePreparationPanel(categories)
        self.preparation_panel = panel
        self.preparation_filter = panel.category_filter
        self.preparation_filter_host = self.preparation_filter
        self.preparation_scroll = panel.scroll
        self.preparation_content = panel.content
        self.preparation_rows_layout = panel.rows_layout
        self.preparation_rows_layout.setSizeConstraint(QLayout.SetMinimumSize)
        self.preparation_scroll.setMinimumHeight(GUIDE_READING_METRICS["normal_drawer_min_height"])
        self.preparation_scroll.setMaximumHeight(GUIDE_READING_METRICS["normal_drawer_max_height"])
        # Source prerequisites remain separate from material preparation.
        self._preparation_tab = "À préparer"
        self._source_prerequisites_defaulted = False
        self.preparation_tab_group = QButtonGroup(self)
        self.preparation_tab_group.setExclusive(True)
        tab_row = QHBoxLayout()
        for tab in ("Prérequis", "À préparer"):
            button = AtlasButton(tab, size="compact")
            button.setObjectName("GuidePreparationModeTab")
            button.setCheckable(True)
            button.setChecked(tab == self._preparation_tab)
            button.setProperty("tabKey", tab)
            button.setVisible(self._is_imported_source_guide())
            self.preparation_tab_group.addButton(button)
            button.clicked.connect(
                lambda _checked=False, value=tab: self._preparation_tab_changed(value)
            )
            tab_row.addWidget(button)
        tab_row.addStretch(1)
        panel.layout().insertLayout(0, tab_row)
        self.preparation_filter.currentTextChanged.connect(self._render_preparation)
        self.reading_header.attach_preparation(panel)
        self.preparation_button.toggled.connect(self._preparation_toggled)

    def _selected_preparation_filter(self) -> str:
        return self.preparation_filter.currentText() or "Tout"

    def _ensure_preparation_filters(
        self, *, source_rows: tuple[dict[str, Any], ...] | None = None,
    ) -> None:
        from app.modules.encyclopedia.services.guide_preparation_model import category_for
        categories = {
            need.category for need in self._preparation_needs
            if need.category != "Prérequis"
        }
        categories.update(
            category for category, _name, _qty, _id in self._preparation_preview
            if category != "Prérequis"
        )
        if source_rows is not None:
            categories.update(
                category_for(str(row["name"]), str(row.get("kind") or ""))
                for row in source_rows
            )
        existing = {
            self.preparation_filter.itemText(index)
            for index in range(self.preparation_filter.count())
        }
        for category in sorted(categories - existing):
            self.preparation_filter.addItem(category)

    def _preparation_tab_changed(self, tab: str) -> None:
        if tab not in {"Prérequis", "À préparer"}:
            return
        self._preparation_tab = tab
        self.preparation_filter_host.setVisible(
            tab == "À préparer"
        )
        self._preparation_visible_limit = 80
        if self.preparation_panel.isVisible():
            if not self._preparation_loaded:
                self._load_preparation_needs()
            self._render_preparation(self._selected_preparation_filter())

    def _preparation_toggled(self, opened: bool) -> None:
        if not opened or not self.global_details_button.isChecked():
            return
        if not self._preparation_loaded:
            self._load_preparation_needs()
        if not (self._preparation_needs or self._preparation_preview or self._is_imported_source_guide()):
            self._clear_preparation_rows()
            self.reading_header.set_metric_available("preparation", False)
            return
        self._render_preparation(self._selected_preparation_filter())

    _preparation_item_key = staticmethod(preparation_progress_item_key)

    @staticmethod
    def _preparation_item_key(item_id: int | None, name: str) -> str:
        return preparation_progress_item_key(item_id, name)

    def _load_preparation_needs(self) -> None:
        from app.modules.encyclopedia.services.guide_preparation_model import (
            aggregate_remaining, category_for,
        )

        # A browsing character is never consent for Prêt. The no-selection
        # state remains readable without manufacturing an inventory/progress ID.
        participant_keys = self._progress_participant_keys()
        team = frozenset(participant_keys)
        if team != self._preparation_team:
            self._preparation_quantity_drafts.clear()
            self._preparation_visible_limit = 80
            self._preparation_team = team
        if not participant_keys:
            cards = self.service.cards
            if cards and all(card.get("manual_review_only") is True for card in cards):
                # Review-only candidates have no certified item consumption
                # model. Preserve every declared prerequisite and preparation,
                # including repeated optional quantities of the same item.
                preview: list[tuple[str, str, int, int | None]] = []
                for card in cards:
                    for gate in card.get("hard_runtime_gates", ()) or ():
                        if isinstance(gate, dict) and gate.get("name"):
                            preview.append(("Prérequis", str(gate["name"]), 0, None))
                    for item in card.get("a_preparer", ()) or ():
                        if isinstance(item, dict) and item.get("name"):
                            preview.append((
                                category_for(
                                    str(item["name"]), str(item.get("category") or "")
                                ),
                                str(item["name"]),
                                int(item.get("quantity") or 0),
                                item.get("item_id"),
                            ))
                self._preparation_preview = tuple(preview)
            else:
                summary = aggregate_remaining((card, False) for card in cards)
                self._preparation_preview = tuple(
                    (need.category, need.name, need.quantity or 0, need.item_id)
                    for need in summary
                )
            self._preparation_needs = ()
            self._preparation_loaded = True
            self._update_preparation_progress()
            return

        self._preparation_preview = ()
        sections_getter = getattr(self.service, "manual_sections_for_card", None)

        self._preparation_needs = aggregate_route_team_remaining(
            self.service.cards,
            ((key, self._completion_flags(key)) for key in participant_keys),
            sections_for_character_card=sections_getter,
        )
        self._preparation_loaded = True
        self._update_preparation_progress()

    def _ready_progress_key(self, need: _PreparationNeed) -> str:
        guide_id = str(getattr(self.service, "guide_id", "guide_complet") or "guide_complet")
        key = preparation_ready_key(guide_id, need.item_key)
        return key if need.scope == "per_character" else f"{key}:{need.scope}"

    def _need_confirmed_count(self, need: _PreparationNeed) -> int:
        getter = getattr(self.service, "manual_checked", None)
        if not callable(getter):
            return 0
        key = self._ready_progress_key(need)
        return sum(bool(getter(character_key, key)) for character_key, _qty in need.required_by_character)

    def _need_ready(self, need: _PreparationNeed) -> bool:
        if not need.required_by_character:
            return False
        # A fully counted material preparation is ready even without the
        # historical binary checkbox. Keep old manual Ready marks readable.
        if (need.scope in {"per_character", "party_shared"}
                and need.required_total is not None
                and need.item_key == self._preparation_item_key(
                    need.item_id, need.name
                )):
            progress = getattr(self.service, "guide_progress", None)
            quantity_getter = getattr(progress, "preparation_quantity", None)
            if callable(quantity_getter):
                guide = str(getattr(self.service, "progress_id", "") or "")
                amounts = [
                    min(quantity_getter(key, guide, need.item_key), required)
                    for key, required in need.required_by_character
                ]
                if need.scope == "party_shared":
                    if sum(amounts) >= need.required_total:
                        return True
                elif all(
                    amount >= required
                    for amount, (_key, required) in zip(
                        amounts, need.required_by_character
                    )
                ):
                    return True
        getter = getattr(self.service, "manual_checked", None)
        if not callable(getter):
            return False
        key = self._ready_progress_key(need)
        return all(getter(character_key, key) for character_key, _qty in need.required_by_character)

    def _set_need_ready(self, need: _PreparationNeed, checked: bool) -> None:
        service = self.service
        key = self._ready_progress_key(need)
        known = frozenset(self._progress_participant_keys())
        if (known != self._preparation_team
                or not any(row is need for row in self._preparation_needs)):
            # A queued click from an old drawer is not consent to persist
            # the previous team's requirements, even if all old keys remain.
            self._preparation_loaded = False
            self._refresh_header()
            return
        keys = tuple(character_key for character_key, _quantity in need.required_by_character
                     if character_key in known)
        getter = getattr(self.service, "manual_checked", None)
        batcher = getattr(getattr(self.service, "guide_progress", None),
                          "set_manual_steps_for_characters", None)
        setter = getattr(self.service, "set_manual_checked", None)
        if not keys or len(keys) != len(need.required_by_character) or not callable(getter):
            # A deleted participant cannot be silently removed from a pending
            # confirmation. Refresh the real selection instead of writing a subset.
            self._preparation_loaded = False
            self._refresh_header()
            return
        expected = {character_key: bool(getter(character_key, key)) for character_key in keys}
        if all(value == bool(checked) for value in expected.values()):
            self._sync_preparation_ready_rows()
            return
        authorized = getattr(self.service, "can_write_progress", None)
        if callable(authorized) and not authorized():
            self._render_preparation(self._selected_preparation_filter())
            return
        # Authorization and progress reads may change the live selection.
        if (self.service is not service
                or frozenset(self._progress_participant_keys()) != known
                or known != self._preparation_team
                or not any(row is need for row in self._preparation_needs)):
            self._preparation_loaded = False
            self._refresh_header()
            return
        saved = False
        if callable(batcher):
            from app.modules.encyclopedia.services.guide_ultime_generated_service import (
                GUIDE_ULTIME_PROGRESS_ID,
            )
            progress_id = str(getattr(self.service, "progress_id", None)
                              or GUIDE_ULTIME_PROGRESS_ID)
            try:
                batcher(keys, progress_id, key, bool(checked),
                        expected_completed=expected)
                saved = True
            except RuntimeError:
                # Atomic compare-and-swap rejected concurrent progress edits;
                # never overwrite the other instance's work.
                self.service.reload_progress()
                self.validation_host.setToolTip(
                    "Préparation modifiée ailleurs ; actualisez les besoins."
                )
        elif len(keys) == 1 and callable(setter):
            setter(keys[0], key, bool(checked))
            saved = True
        else:
            self.validation_host.setToolTip(
                "Sauvegarde atomique multi-personnages indisponible."
            )
        if saved:
            self._preparation_quantity_drafts[need.item_key] = (
                int(need.required_total or 0) if checked else 0
            )
        # Both success and conflict refresh the real persisted state without
        # recreating widgets, image icons, opened details or scroll position.
        self._sync_preparation_ready_rows()

    def _set_preparation_total(
        self, need: _PreparationNeed, target: int,
    ) -> None:
        """Allocate a team total deterministically without losing individual stock."""
        service = self.service
        team = frozenset(self._progress_participant_keys())
        if (team != self._preparation_team
                or not any(row is need for row in self._preparation_needs)
                or any(key not in team for key, _ in need.required_by_character)
                or need.scope not in {"per_character", "party_shared"}
                or need.required_total is None
                or need.item_key != self._preparation_item_key(
                    need.item_id, need.name
                )):
            return
        authorized = getattr(self.service, "can_write_progress", None)
        if callable(authorized) and not authorized():
            self._render_preparation("Tout")
            return
        progress = getattr(self.service, "guide_progress", None)
        getter = getattr(progress, "preparation_quantity", None)
        batcher = getattr(progress, "set_preparation_quantities_for_characters", None)
        if not callable(getter) or not callable(batcher):
            return
        guide = str(getattr(self.service, "progress_id", "") or "")
        expected = {
            key: getter(key, guide, need.item_key)
            for key, _required in need.required_by_character
        }
        quantities = {
            key: min(expected[key], required)
            for key, required in need.required_by_character
        }
        current = sum(quantities.values())
        difference = max(0, min(int(target), need.required_total)) - current
        if difference > 0:
            for key, required in need.required_by_character:
                increase = min(difference, required - quantities[key])
                quantities[key] += increase
                difference -= increase
                if not difference:
                    break
        elif difference < 0:
            for key, _required in reversed(need.required_by_character):
                decrease = min(-difference, quantities[key])
                quantities[key] -= decrease
                difference += decrease
                if not difference:
                    break
        if ((callable(authorized) and authorized() is not True)
                or self.service is not service
                or frozenset(self._progress_participant_keys()) != team
                or team != self._preparation_team
                or not any(row is need for row in self._preparation_needs)):
            return
        try:
            batcher(
                guide, need.item_key, quantities,
                dict(need.required_by_character), expected_quantities=expected,
            )
        except (RuntimeError, ValueError):
            self.service.reload_progress()
            self.validation_host.setToolTip(
                "Préparation modifiée ailleurs ; quantités actualisées."
            )
        selected_filter = self._selected_preparation_filter()
        self._render_preparation(selected_filter)
        self._update_preparation_progress()

    def _set_preparation_draft(self, need: _PreparationNeed, value: int) -> None:
        if (self._preparation_team == frozenset(self._progress_participant_keys())
                and any(row is need for row in self._preparation_needs)):
            self._preparation_quantity_drafts[need.item_key] = value

    def _sync_preparation_ready_rows(self) -> None:
        counts = {need: self._need_confirmed_count(need) for need in self._preparation_needs}
        ready_needs = {need for need, count in counts.items()
                       if need.required_by_character and count == len(need.required_by_character)}
        for need, row in self._preparation_rows:
            owned = self._preparation_owned(need)
            row.set_saved_state(confirmed=counts.get(need, 0),
                                participants=len(need.required_by_character), owned=owned)
        for summary, needs in self._preparation_category_labels:
            summary.set_counts(sum(need in ready_needs for need in needs), len(needs))
        self._update_preparation_progress(ready_count=len(ready_needs))

    def _clear_preparation_rows(self) -> None:
        self._preparation_rows.clear()
        self._preparation_category_labels.clear()
        clear_unity_widget_layout(self.preparation_rows_layout, hide_widgets=True)

    def _show_more_preparation(self) -> None:
        self._preparation_visible_limit += 80
        current_filter = self._selected_preparation_filter()
        self._render_preparation(current_filter)

    def _append_preparation_more(self, remaining: int) -> None:
        if remaining <= 0:
            return
        button = AtlasButton(f"Afficher la suite ({remaining} besoins restants)", size="compact")
        button.set_style_name("GuidePreparationShowMore")
        button.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        button.clicked.connect(lambda _checked=False: self._show_more_preparation())
        self.preparation_rows_layout.addWidget(button, 0, Qt.AlignLeft)

    def _fit_preparation_scroll_height(self) -> None:
        self.preparation_panel.fit_content_height(
            scroll_position=getattr(self, "_preparation_restore_position", 0),
        )

    def _render_preparation(self, selected_filter: str) -> None:
        self._active_preparation_filter = selected_filter
        imported = self._is_imported_source_guide()
        inspection = getattr(self, "_inspection_active", False)
        prerequisites_tab = (
            self._preparation_tab == "Prérequis" if imported or inspection else selected_filter == "Prérequis"
        )
        source_rows = None
        if imported and not prerequisites_tab:
            from app.modules.encyclopedia.services.guide_source_preparation_rows import (
                global_source_material_rows,
            )
            # One ephemeral projection per visible material refresh. Reuse
            # it for the filter and rows, never cache it across source changes.
            source_rows = global_source_material_rows(self.service.cards)
        self._ensure_preparation_filters(source_rows=source_rows)
        self._clear_preparation_rows()
        if imported:
            rendered = (
                self._render_imported_source_blocks(prerequisites=True)
                if prerequisites_tab else self._render_source_global_materials(source_rows=source_rows)
            )
            if rendered:
                return
        if not self._progress_participant_keys():
            label = QLabel(
                "Prérequis déclarés · vérification en jeu non effectuée."
                if prerequisites_tab else
                "Aperçu des préparatifs · sélectionne un personnage pour activer Prêt."
            )
            label.setObjectName("GuidePreparationEmpty")
            label.setWordWrap(True)
            self.preparation_rows_layout.addWidget(label)
            preview = tuple(
                row for row in self._preparation_preview
                if not (imported or inspection) or (row[0] == "Prérequis") == prerequisites_tab
            )
            if selected_filter != "Tout" and not ((imported or inspection) and prerequisites_tab):
                preview = tuple(row for row in preview if row[0] == selected_filter)
            if not preview:
                self.preparation_rows_layout.addWidget(QLabel("Aucun besoin structuré fiable."))
            else:
                # Read-only progress, but names are still copyable and
                # existing item artwork should be visible in preview mode.
                visible = preview[:self._preparation_visible_limit]
                for category, name, quantity, item_id in visible:
                    row = QFrame()
                    row.setObjectName("GuidePreparationRow")
                    row.setMinimumHeight(UNITY_CONTROL_SIZES_PX["guide_preparation_min_height"])
                    row_layout = QHBoxLayout(row)
                    row_layout.setContentsMargins(8, 3, 8, 3)
                    if inspection and not prerequisites_tab:
                        preview_key = (category, name, item_id)
                        checkbox = QCheckBox()
                        checkbox.setObjectName("GuidePreparationReady")
                        checkbox.setToolTip("Aperçu : coche temporaire non enregistrée")
                        checkbox.setChecked(
                            self._preview_preparation_checked.get(preview_key, False)
                        )
                        checkbox.toggled.connect(
                            lambda checked, key=preview_key: self._preview_preparation_checked.__setitem__(
                                key, checked
                            )
                        )
                        row_layout.addWidget(checkbox)
                        players = max(1, len(self.selected_participant_keys()))
                        counter = QLabel(f"{quantity * players if quantity else '?'} ×")
                        counter.setObjectName("GuidePreparationQuantityPlaceholder")
                        row_layout.addWidget(counter)
                    row_layout.addWidget(self._copyable_preparation_item(
                        name, name, item_id,
                    ))
                    self.preparation_rows_layout.addWidget(row)
                self._append_preparation_more(
                    len(preview) - self._preparation_visible_limit
                )
            self.preparation_rows_layout.addStretch(1)
            self._fit_preparation_scroll_height()
            return

        if prerequisites_tab:
            matching = [
                need for need in self._preparation_needs
                if need.category == "Prérequis"
            ]
            if not matching:
                empty = QLabel("Aucun prérequis structuré fiable.")
                empty.setObjectName("GuidePreparationEmpty")
                self.preparation_rows_layout.addWidget(empty)
            for need in matching[:self._preparation_visible_limit]:
                self.preparation_rows_layout.addWidget(self._preparation_row(need))
            self._append_preparation_more(
                len(matching) - self._preparation_visible_limit
            )
            self.preparation_rows_layout.addStretch(1)
            return

        if selected_filter == "Tout":
            # No fixed category ceiling: render the exact categories provided
            # by optimized source data and the shared preparation model.
            categories = tuple(dict.fromkeys(
                need.category for need in self._preparation_needs
                if not imported or need.category != "Prérequis"
            ))
            grouped = {category: [] for category in categories}
            for need in self._preparation_needs:
                if need.category in grouped:
                    grouped[need.category].append(need)
            if not self._preparation_needs:
                empty = QLabel("Aucun besoin confirmé sur le parcours restant.")
                empty.setObjectName("GuidePreparationEmpty")
                self.preparation_rows_layout.addWidget(empty)
            rendered_count = 0
            for category, matching in grouped.items():
                if not matching:
                    continue
                ready_count = sum(1 for need in matching if self._need_ready(need))
                summary = AtlasGuidePreparationSummary(category, ready=ready_count, total=len(matching))
                self._preparation_category_labels.append((summary, tuple(matching)))
                self.preparation_rows_layout.addWidget(summary)
                available = max(0, self._preparation_visible_limit - rendered_count)
                for need in matching[:available]:
                    self.preparation_rows_layout.addWidget(self._preparation_row(need))
                rendered_count += min(len(matching), available)
            self._append_preparation_more(
                sum(1 for need in self._preparation_needs
                    if not imported or need.category != "Prérequis") - rendered_count
            )
            self.preparation_rows_layout.addStretch(1)
            self._fit_preparation_scroll_height()
            return

        matching = [
            need for need in self._preparation_needs
            if matches_preparation_category(
                need.category, need.name, selected_filter,
            )
        ]
        if not matching:
            label = QLabel(f"Aucun besoin détaillé dans {selected_filter}.")
            label.setObjectName("GuidePreparationEmpty")
            self.preparation_rows_layout.addWidget(label)
            self._fit_preparation_scroll_height()
            return
        for need in matching[:self._preparation_visible_limit]:
            self.preparation_rows_layout.addWidget(self._preparation_row(need))
        self._append_preparation_more(len(matching) - self._preparation_visible_limit)
        self.preparation_rows_layout.addStretch(1)
        self._fit_preparation_scroll_height()

    def _copyable_preparation_item(self, name: str, display: str,
                                   item_id: int | None,
                                   *, image_kind: str = "item") -> QPushButton:
        button = atlas_preparation_copy_button(name, display)
        if item_id is not None:
            path = item_icon_path(item_id) if image_kind == "item" else _guide_entity_icon_path(image_kind, item_id)
            if path:
                icon_size = UNITY_CONTROL_SIZES_PX["guide_preparation_icon"]
                pixmap = ENCYCLOPEDIA_IMAGE_SERVICE.load_scaled(Path(path), QSize(icon_size, icon_size))
                if not pixmap.isNull():
                    button.setIcon(QIcon(pixmap))
        # Never substitute the same backpack for unrelated objects: real
        # indexed artwork is optional; the checkbox is the preparation icon.
        icon_size = UNITY_CONTROL_SIZES_PX["guide_preparation_icon"]
        button.setIconSize(QSize(icon_size, icon_size))
        return button

    def _can_edit_preparation_quantity(self, need: _PreparationNeed) -> bool:
        progress = getattr(self.service, "guide_progress", None)
        return (
            need.scope in {"per_character", "party_shared"}
            and need.required_total is not None
            and need.item_key == preparation_progress_item_key(need.item_id, need.name)
            and callable(getattr(progress, "preparation_quantity", None))
            and callable(getattr(progress, "set_preparation_quantities_for_characters", None))
        )

    def _preparation_owned(self, need: _PreparationNeed) -> int:
        if need.item_key in self._preparation_quantity_drafts:
            return self._preparation_quantity_drafts[need.item_key]
        if self._can_edit_preparation_quantity(need):
            guide = str(getattr(self.service, "progress_id", "") or "")
            if guide and not self._need_confirmed_count(need) == len(need.required_by_character):
                getter = self.service.guide_progress.preparation_quantity
                return min(need.required_total, sum(
                    min(getter(key, guide, need.item_key), required)
                    for key, required in need.required_by_character
                ))
        return int(need.required_total or 0) if self._need_ready(need) else 0

    def _preparation_row(self, need: _PreparationNeed) -> QWidget:
        confirmed = self._need_confirmed_count(need)
        total = len(need.required_by_character)
        quantity = (need.required_total if need.category not in {"Prérequis", "Métiers"}
                    and need.item_key == preparation_progress_item_key(need.item_id, need.name) else None)
        label = (f"{need.name} · métier niveau {need.required_level} requis"
                 if need.required_level is not None else need.name)
        image_id = need.profession_id if need.category == "Métiers" else need.item_id
        image_kind = "profession" if need.category == "Métiers" else "item"
        item_button = self._copyable_preparation_item(need.name, label, image_id, image_kind=image_kind)
        item_button.setToolTip("Cliquer pour copier le nom · " +
                               (" ; ".join(need.sources[:8]) or "Provenance à confirmer"))
        frame = AtlasGuidePreparationRow(
            need.name, quantity=quantity, confirmed=confirmed, participants=total,
            owned=self._preparation_owned(need),
            stock_formatter=preparation_stock_presentation, name_button=item_button,
        )
        counter = frame.quantity_editor
        ready_button = frame.ready_button
        ready_button.setToolTip("Confirmer Prêt pour les participants sélectionnés concernés")
        if total > 1 and not callable(
            getattr(getattr(self.service, "guide_progress", None),
                    "set_manual_steps_for_characters", None)
        ):
            ready_button.setEnabled(False)
            ready_button.setToolTip("Sauvegarde atomique indisponible")
        authorized = getattr(self.service, "can_write_progress", None)
        can_write = not callable(authorized) or authorized()
        if not can_write:
            ready_button.setEnabled(False)
            ready_button.setToolTip("Parcours source non autorisé : préparation désactivée.")
            if counter is not None:
                counter.setEnabled(False)
        if counter is not None and can_write:
            if self._can_edit_preparation_quantity(need):
                counter.editingFinished.connect(
                    lambda row=need, spin=counter: self._set_preparation_total(row, spin.value())
                )
            counter.valueChanged.connect(
                lambda value, row=need: self._set_preparation_draft(row, value)
            )
        ready_button.toggled.connect(lambda checked, row=need: self._set_need_ready(row, checked))
        self._preparation_rows.append((need, frame))
        def participant_details() -> tuple[str, ...]:
            labels_by_key = {
                character.key: character.label
                for character in self.participant_service.available_characters()
            }
            return tuple(
                f"{labels_by_key.get(character_key, character_key)} : "
                f"besoin {quantity if quantity is not None else 'à confirmer'}"
                for character_key, quantity in need.required_by_character
            )

        frame.attach_details(participant_details)
        return frame

    def _update_preparation_progress(self, *, ready_count: int | None = None) -> None:
        if self._is_imported_source_guide():
            # A source declaration is not game evidence. Preserve this
            # count when expanding/reloading the drawer; no fake percentage.
            declared = sum(
                len(card.get("hard_runtime_gates", ()) or ())
                for card in self.service.cards
            )
            self.preparation_bar.setRange(0, 1)
            self.preparation_bar.setValue(0)
            self.preparation_progress_label.setText(
                f"{declared} à vérifier" if declared else "—"
            )
            return
        # The preparation percentage measures equipment/materials, not quest
        # or guide prerequisites now shown in their dedicated tab.
        materials = tuple(
            need for need in self._preparation_needs
            if need.category != "Prérequis"
        )
        total = len(materials)
        ready = sum(1 for need in materials if self._need_ready(need))
        self.preparation_bar.setRange(0, max(1, total))
        self.preparation_bar.setValue(ready)
        self.preparation_progress_label.setText(
            f"{max(0, min(100, round(ready * 100 / total)))} %" if total else "—"
        )
