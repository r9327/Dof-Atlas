"""What only imported (classic) Guides need: source blocks, materials, reading pages."""
from __future__ import annotations

import html
import re
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.modules.encyclopedia.services.guide_preparation_model import (
    preparation_stock_presentation,
)
from app.ui.components import (
    AtlasGuidePreparationRow,
)
from app.ui.unity_palette import (
    UNITY_GUIDE_READING_METRICS_PX as GUIDE_READING_METRICS,
)
from app.modules.encyclopedia.views.shared_manual_card import SharedGuideManualCard
from app.modules.encyclopedia.views.shared_manual_card_text import SourceTextCard, copy_source_link
from app.modules.encyclopedia.views.shared_manual_participants import ParticipantsView


class SourceGuideView(ParticipantsView):
    """Source reading of an imported Guide inside the shared reader."""

    # Set by the concrete reader when it builds its widgets.
    preparation_rows_layout: Any
    atlas_tools: Any = None
    navigate_entity: Any
    _preview_preparation_checked: Any
    _source_rendered_anchor: Any
    _source_rendered_pages_key: Any
    if TYPE_CHECKING:
        def _open_entity_from_card(self, entity_type: str, entity_id: int) -> None: ...
        def _open_quest_from_card(self, quest_id: int, stage_id: str, index: int) -> None: ...
        def _append_preparation_more(self, remaining: int) -> None: ...
        def _copyable_preparation_item(self, *args: Any, **kwargs: Any) -> Any: ...
        def _refresh_preparation_metric(self) -> None: ...
        def _render_preparation(self, selected_filter: str) -> None: ...
        def _update_preparation_progress(self, *, ready_count: int | None = None) -> None: ...

    def _refresh_source_reward_sections(self) -> None:
        """Rebind the shared drawer whenever the source route is replaced."""
        has_rewards = self._is_imported_source_guide() and any(
            card.get("manual_reward_block_indexes") for card in self.service.cards
        )
        self.reading_header.set_optional_sections(
            [("Récompenses", "", self._source_reward_widgets)] if has_rewards else [],
        )

    def _source_reward_widgets(self) -> list[QWidget]:
        """Use the shared header drawer; never count rewards as preparation."""
        rows: list[QWidget] = []
        for card in self.service.cards:
            indexes = card.get("manual_reward_block_indexes") or ()
            if not indexes:
                continue
            original = card["manual_runtime_metadata"]["source_step"]
            blocks = original["actions"][0]["rich_blocks"]
            for index in indexes:
                block = blocks[index]
                entries = (
                    [item.get("runs") or [{"text": item["text"]}]
                     for item in block["items"]]
                    if block["type"] == "checklist" else [block["runs"]]
                )
                for runs in entries:
                    label = QLabel()
                    label.setObjectName("GuideManualLine")
                    label.setWordWrap(True)
                    label.setMinimumWidth(0)
                    label.setTextFormat(Qt.RichText)
                    label.setTextInteractionFlags(Qt.TextBrowserInteraction)
                    label.setOpenExternalLinks(False)
                    label.setToolTip(html.escape(str(card.get("manual_title") or "")))
                    label.setText(SourceTextCard._source_rich_markup(
                        runs, local_entity_links=False,
                    ))
                    label.linkActivated.connect(copy_source_link)
                    rows.append(label)
        return rows

    def _global_details_toggled(self, opened: bool) -> None:
        if opened:
            self._refresh_global_details()
            self._refresh_preparation_metric()

    def _refresh_global_details(self) -> None:
        if self.atlas_tools is not None:
            return
        keys = self._progress_participant_keys()
        names = {row.key: row.label for row in self.participant_service.available_characters()} if keys else {}
        lines = []
        for key in keys:
            percent = self._participant_progress(key)
            lines.append(
                f"{names.get(key, key)} · {percent} %"
                if percent is not None else
                f"{names.get(key, key)} · progression inconnue"
            )
        if getattr(self, "_inspection_active", False):
            lines = ["Progression indisponible : aperçu non certifié."]
        self.reading_header.set_global_detail_lines(tuple(lines))

    def _is_imported_source_guide(self) -> bool:
        """All imported authored guides share the same Prérequis presentation."""
        cards = getattr(self.service, "cards", ())
        return bool(cards) and all(
            card.get("manual_source") is True
            and "source_step_id" in card
            # The metadata-only Cawotte pilot also has manual_source=True;
            # only actual canonical rich imports carry section indexes.
            # Its typed candidate material filters must remain usable.
            and "manual_prerequisite_block_indexes" in card
            and "manual_preparation_block_indexes" in card
            for card in cards
        )

    def _is_continuous_source_reading(self) -> bool:
        """Only non-playable reviews may group multiple source identities.

        Authorized rich steps must retain the same one-step validation as
        all other source cards. A reading-page index is not a progress ID.
        """
        cards = self.service.cards
        return bool(cards) and all(
            card.get("manual_review_only") is True
            and "source_step_id" in card for card in cards
        )

    def _source_material_rows(self) -> tuple[dict[str, Any], ...]:
        """One row per item: the guide's own header first, else its authored blocks."""
        from app.modules.encyclopedia.services.guide_source_preparation_rows import global_source_material_rows

        own_rows: Any = getattr(self.service, "material_rows", None)
        return tuple(own_rows()) if own_rows is not None else global_source_material_rows(self.service.cards)

    def _source_preparation_notes(self, rows: tuple[dict[str, Any], ...]) -> tuple[Any, ...]:
        if self.atlas_tools is not None:
            return self.atlas_tools.header.others()
        from app.modules.encyclopedia.services.guide_source_preparation_rows import source_preparation_notes

        return tuple(source_preparation_notes(self.service.cards, source_rows=rows))

    def _source_global_material_total(self, row: dict[str, Any]) -> int:
        """Explicit manual counter for selected participants, never live stock."""
        item_id, required = row.get("item_id"), row.get("quantity")
        if type(item_id) is not int or type(required) is not int:
            return 0
        progress = getattr(self.service, "guide_progress", None)
        getter = getattr(progress, "preparation_quantity", None)
        if not callable(getter):
            return 0
        guide = str(getattr(self.service, "progress_id", "") or "")
        item_key = f"item:{item_id}"
        acquired = 0
        for key in sorted(self.selected_participant_keys()):
            acquired += min(required, getter(key, guide, item_key))
        return min(required * max(1, len(self.selected_participant_keys())), acquired)

    def _set_source_global_material_total(
        self, row: dict[str, Any], target: int,
        *, expected_keys: tuple[str, ...] | None = None,
        expected_service: Any | None = None,
    ) -> None:
        """CAS-save one global ID, never invent a character or bypass revocation."""
        service = self.service
        if expected_service is not None and service is not expected_service:
            return
        item_id, required = row.get("item_id"), row.get("quantity")
        if type(item_id) is not int or type(required) is not int or required <= 0:
            return
        current = next((
            item for item in self._source_material_rows()
            if item["item_id"] == item_id
        ), None)
        if current is None or current["quantity"] != required:
            return  # A changed source cannot inherit the previous item's state.
        authorized = getattr(self.service, "can_write_progress", None)
        if not callable(authorized) or authorized() is not True:
            return
        keys = tuple(sorted(self._progress_participant_keys()))
        if not keys or (expected_keys is not None and keys != tuple(sorted(expected_keys))):
            return
        progress = getattr(self.service, "guide_progress", None)
        getter = getattr(progress, "preparation_quantity", None)
        writer = getattr(progress, "set_preparation_quantities_for_characters", None)
        if not callable(getter) or not callable(writer):
            return
        guide = str(getattr(self.service, "progress_id", "") or "")
        item_key = f"item:{item_id}"
        expected = {key: getter(key, guide, item_key) for key in keys}
        # A source amount belongs to one player; the total scales with the
        # explicitly selected group, while every saved value stays per player.
        target = max(0, min(int(target), required * len(keys)))
        amounts = {}
        remaining = target
        # Preserve already-entered amounts first, then fill remaining slots.
        for key in keys:
            amounts[key] = min(expected[key], required, remaining)
            remaining -= amounts[key]
        for key in keys:
            if not remaining:
                break
            addition = min(remaining, required - amounts[key])
            amounts[key] += addition
            remaining -= addition
        # Reads and authorization callbacks may invalidate the live selection.
        # A queued editor for the old team must never write to the new team.
        if (authorized() is not True
                or self.service is not service
                or tuple(sorted(self._progress_participant_keys())) != keys):
            return
        try:
            writer(
                guide, item_key, amounts,
                {key: required for key in keys},
                expected_quantities=expected,
            )
        except (ValueError, RuntimeError):
            self.service.reload_progress()
        self._render_preparation("Tout")
        self._update_preparation_progress()

    def _render_source_global_materials(
        self, *, source_rows: tuple[dict[str, Any], ...] | None = None,
    ) -> bool:
        """One row per typed item ID: validate | X/X | icon + copyable name."""
        if not self._is_imported_source_guide():
            return False
        source_service = self.service
        rows = (
            self._source_material_rows() if source_rows is None else source_rows
        )
        selected_filter = getattr(self, "_active_preparation_filter", "Tout")
        notes = (
            self._source_preparation_notes(rows)
            if selected_filter == "Tout" else ()
        )
        if not rows and not notes:
            return False
        source_guard = getattr(self.service, "can_write_progress", None)
        authorized = callable(source_guard) and source_guard() is True
        progress = getattr(self.service, "guide_progress", None)
        selected = tuple(self.selected_participant_keys())
        can_edit = (
            authorized and bool(selected)
            and callable(getattr(progress, "preparation_quantity", None))
            and callable(getattr(progress, "set_preparation_quantities_for_characters", None))
        )
        from app.modules.encyclopedia.services.guide_preparation_model import category_for
        team_size = max(1, len(selected))
        matching = [
            item for item in rows
            if selected_filter in ("Tout", category_for(
                str(item["name"]), str(item.get("kind") or "")
            ))
        ]
        bulk_getter = getattr(progress, "preparation_quantities_for_characters", None)
        snapshots = (
            bulk_getter(selected, str(getattr(self.service, "progress_id", "") or ""))
            if selected and matching and callable(bulk_getter) else None
        )
        for item in matching[:self._preparation_visible_limit]:
            item_id, quantity = item.get("item_id"), item.get("quantity")
            verified = (
                type(item_id) is int and type(quantity) is int and quantity > 0
                and not item.get("optional")
            )
            acquired = 0
            if verified:
                if snapshots is not None:
                    acquired = sum(
                        min(quantity, snapshot.get(f"item:{item_id}", 0))
                        for snapshot in snapshots.values()
                    )
                else:
                    acquired = self._source_global_material_total(item)
            required_total = quantity * team_size if verified else None
            preview_key = (
                category_for(str(item["name"]), str(item.get("kind") or "")),
                str(item["name"]), item_id if type(item_id) is int else None,
            )
            ready = bool(can_edit and verified and acquired == required_total)
            button = self._copyable_preparation_item(
                item["name"], item.get("label", item["name"]), item_id
                if type(item_id) is int else None,
            )
            frame = AtlasGuidePreparationRow(
                item["name"], quantity=required_total, owned=acquired,
                confirmed=len(selected) if ready else 0,
                participants=len(selected) if can_edit else 0,
                stock_formatter=preparation_stock_presentation, name_button=button,
            )
            # Source rows use the same visual component, but the checkbox and
            # counter remain manual group inputs, not verified live inventory.
            frame.status_label.hide()
            valid = frame.ready_button
            valid.setToolTip("Valider l'objet pour le groupe sélectionné")
            valid.setChecked(
                ready if can_edit else self._preview_preparation_checked.get(preview_key, False)
            )
            valid.setEnabled((can_edit and verified) or not authorized)
            if can_edit and verified:
                valid.toggled.connect(
                    lambda checked, row=item, amount=required_total, team=selected, owner=source_service: self._set_source_global_material_total(
                        row, amount if checked else 0, expected_keys=team, expected_service=owner,
                    )
                )
            elif not authorized:
                valid.setToolTip("Aperçu : coche temporaire, non enregistrée")
                valid.toggled.connect(
                    lambda checked, key=preview_key: self._preview_preparation_checked.__setitem__(
                        key, checked
                    )
                )
            editor = frame.quantity_editor
            if editor is not None:
                editor.setEnabled(can_edit)
                editor.setToolTip(
                    "Quantité préparée pour le groupe sélectionné"
                    if can_edit else "Compteur en lecture seule : source non autorisée ou aucun personnage"
                )
                if can_edit:
                    editor.editingFinished.connect(
                        lambda row=item, spin=editor, team=selected, owner=source_service: self._set_source_global_material_total(
                            row, spin.value(), expected_keys=team, expected_service=owner,
                        )
                    )
            else:
                placeholder = frame.findChild(QLabel, "GuidePreparationQuantityPlaceholder")
                if placeholder is not None:
                    placeholder.setToolTip("Quantité ou identifiant non vérifié dans la source")
            self.preparation_rows_layout.addWidget(frame)
        # An aggregated count cannot express a conditional or optional source
        # instruction. Keep that prose in the same dedicated preparation panel,
        # without adding a second item row or a fake checkbox.
        note_limit = max(0, self._preparation_visible_limit - len(matching))
        if self.atlas_tools is not None:
            self.atlas_tools.header.add_others(notes[:note_limit])
            shown_notes = ()
        else:
            shown_notes = notes[:note_limit]
        for source_index, runs in shown_notes:
            label = QLabel()
            label.setObjectName("GuidePreparationSourceContext")
            label.setTextFormat(Qt.RichText)
            label.setTextInteractionFlags(Qt.TextBrowserInteraction)
            label.setOpenExternalLinks(False)
            label.setWordWrap(True)
            label.setText(SourceTextCard._source_rich_markup(
                runs, local_entity_links=callable(self.navigate_entity),
            ))
            label.linkActivated.connect(
                lambda href, index=source_index: self._open_source_requirement_link(href, index)
            )
            self.preparation_rows_layout.addWidget(label)
        self._append_preparation_more(
            len(matching) + len(notes) - self._preparation_visible_limit
        )
        self.preparation_rows_layout.addStretch(1)
        return True

    def _render_imported_source_blocks(self, *, prerequisites: bool) -> bool:
        """Render only actual typed items as material rows, context as headings.

        All source text and quest links remain; no item quantities, owned
        statuses or prerequisites are inferred from an arbitrary paragraph.
        """
        if not self._is_imported_source_guide():
            return False
        rows: list[dict[str, Any]] = []
        if not prerequisites:
            return self._render_source_global_materials()
        if self.atlas_tools is not None:
            self.atlas_tools.header.render_to_do()
            return True
        else:
            for source_index, card in enumerate(self.service.cards):
                source = card.get("manual_runtime_metadata") or {}
                step = source.get("source_step") if isinstance(source, dict) else None
                actions = step.get("actions") if isinstance(step, dict) else None
                indexes = card.get("manual_prerequisite_block_indexes") or ()
                leads = card.get("manual_prerequisite_inline_leads") or ()
                if not indexes and not leads:
                    continue
                if not isinstance(actions, list) or len(actions) != 1:
                    raise ValueError("Source requirements need one authored action")
                blocks = actions[0].get("rich_blocks")
                if not isinstance(blocks, list):
                    raise ValueError("Source requirements need immutable blocks")
                for index in indexes:
                    if type(index) is not int or not 0 <= index < len(blocks):
                        raise ValueError("Invalid prerequisite block index")
                    block = blocks[index]
                    if block["type"] in {"paragraph", "heading"}:
                        rows.append({"kind": "prerequisite", "runs": block["runs"],
                                     "source_index": source_index})
                    elif block["type"] == "checklist":
                        for item in block["items"]:
                            rows.append({
                                "kind": "prerequisite", "source_index": source_index,
                                "runs": item.get("runs") or [
                                    {"text": item["text"], "role": "plain"},
                                ],
                            })
                    else:
                        raise ValueError("Unsupported prerequisite source block")
                for lead in leads:
                    rows.append({"kind": "prerequisite", "source_index": source_index, "runs": [{
                        "text": lead["prefix"].rstrip(" ,:"),
                        "role": "plain",
                    }]})
        if not rows:
            return False

        note = QLabel(
            "Prérequis déclarés · état non vérifié dans le jeu."
            if prerequisites
            else "Objets et équipements indiqués par la source · quantités à vérifier."
        )
        note.setObjectName("GuidePreparationEmpty")
        note.setWordWrap(True)
        self.preparation_rows_layout.addWidget(note)
        for item in rows[:self._preparation_visible_limit]:
            runs = item["runs"]
            kind = item["kind"]
            if kind == "context":
                # Section descriptions and linked Quest names stay visible
                # without masquerading as required equipment.
                heading = QLabel()
                heading.setObjectName("GuidePreparationSourceContext")
                heading.setTextFormat(Qt.RichText)
                heading.setTextInteractionFlags(Qt.TextBrowserInteraction)
                heading.setOpenExternalLinks(False)
                heading.linkActivated.connect(
                    lambda href, index=item["source_index"]: self._open_source_requirement_link(href, index)
                )
                heading.setWordWrap(True)
                heading.setText(SourceTextCard._source_rich_markup(runs))
                self.preparation_rows_layout.addWidget(heading)
                continue
            frame = QFrame()
            frame.setObjectName("GuidePreparationRow")
            layout = QVBoxLayout(frame)
            layout.setContentsMargins(
                GUIDE_READING_METRICS["section_horizontal"],
                GUIDE_READING_METRICS["section_vertical"],
                GUIDE_READING_METRICS["section_horizontal"],
                GUIDE_READING_METRICS["section_vertical"],
            )
            label = QLabel()
            label.setObjectName("GuideManualLine")
            label.setTextFormat(Qt.RichText)
            label.setTextInteractionFlags(Qt.TextBrowserInteraction)
            label.setOpenExternalLinks(False)
            label.linkActivated.connect(
                lambda href, index=item["source_index"]: self._open_source_requirement_link(href, index)
            )
            label.setWordWrap(True)
            label.setText(SourceTextCard._source_rich_markup(
                runs, local_entity_links=callable(self.navigate_entity),
            ))
            layout.addWidget(label)
            self.preparation_rows_layout.addWidget(frame)
        self._append_preparation_more(len(rows) - self._preparation_visible_limit)
        self.preparation_rows_layout.addStretch(1)
        return True

    def _open_source_requirement_link(self, href: str, source_index: int) -> None:
        if not 0 <= source_index < len(self.service.cards):
            return
        match = re.fullmatch(r"atlas-entity:(quest|monster|boss|achievement):([1-9]\d{0,9})", href)
        if match and int(match.group(2)) <= 2**31 - 1:
            kind, entity_id = match.group(1), int(match.group(2))
            if kind == "quest":
                card = self.service.cards[source_index]
                self._open_quest_from_card(
                    entity_id, str(card.get("manual_stage_id") or ""), source_index,
                )
            else:
                self._open_entity_from_card(kind, entity_id)
            return
        copy_source_link(href)

    def reading_chars(self, room: int | None = None) -> int:
        """Characters of one reading line, in steps of eight so a small resize changes nothing."""
        width = max(240, (self.scroll.viewport().width() if room is None else room) - 60)
        chars = max(24, width // max(5, self.fontMetrics().averageCharWidth()))
        return max(24, int(chars // 8) * 8)

    def _source_reading_pages(self) -> tuple[tuple[dict[str, Any], ...], ...]:
        """Only 1 content container is hydrated, for one source reading page.

        Width changes reflow complete original paragraphs; the canonical
        source cards remain untouched and can still be validated separately.
        """
        from app.modules.encyclopedia.services.guide_source_reading_pages import (
            authored_reading_blocks, paginate_authored_blocks,
            review_candidate_reading_blocks,
        )
        cards = self.service.cards
        bucket = self.reading_chars()
        key = (id(cards), len(cards), bucket)
        previous = getattr(self, "_source_pages_cache_key", None)
        if previous != key:
            # A width-only reflow cannot change the authored blocks. Reuse
            # the existing detached projection instead of cloning every rich
            # block (including embedded media) on each resize bucket.
            if previous is not None and previous[:2] == key[:2]:
                blocks = tuple(entry for page in self._source_pages_cache for entry in page)
            else:
                blocks = (
                    review_candidate_reading_blocks(cards)
                    if not self._is_imported_source_guide()
                    else authored_reading_blocks(cards)
                )
            pages = paginate_authored_blocks(blocks, chars_per_line=bucket)
            self._source_pages_cache = pages
            self._source_pages_cache_key = key
        return self._source_pages_cache

    def _source_current_page_number(self, pages=None) -> int:
        if pages is None:
            pages = self._source_reading_pages()
        explicit = getattr(self, "_source_page_override", None)
        if isinstance(explicit, int):
            return max(0, min(explicit, max(0, len(pages) - 1)))
        from app.modules.encyclopedia.services.guide_source_reading_pages import (
            source_page_for_index,
        )
        return source_page_for_index(pages, self.view_index)

    def _show_reading_page(self, page_number: int) -> None:
        if not self._is_continuous_source_reading():
            self._show_index(page_number)
            return
        pages = self._source_reading_pages()
        if not pages:
            return
        page = max(0, min(int(page_number), len(pages) - 1))
        self._source_page_override = page
        self.view_index = pages[page][0]["source_index"]
        self._refresh_header()
        self._render_window(reset_scroll=True)

    def _source_resize_reflow(self) -> None:
        if self.step_pages is not None:
            self.step_pages.reflow()
            return
        if not self._is_continuous_source_reading():
            # A playable source has exactly one mounted sheet. Refit that
            # widget in place; do not rebuild it or replace its validation.
            for index in range(self.cards_layout.count()):
                widget = self.cards_layout.itemAt(index).widget()
                if (isinstance(widget, SharedGuideManualCard)
                        and widget.card.get("manual_source") is True
                        and "source_step_id" in widget.card):
                    self._configure_imported_sheet_layout(widget, widget.card)
                    break
            return
        pages = self._source_reading_pages()
        if self._source_rendered_pages_key == self._source_pages_cache_key:
            return
        if not pages:
            self._refresh_header()
            self._render_window(reset_scroll=True)
            return
        from app.modules.encyclopedia.services.guide_source_reading_pages import (
            source_page_for_index,
        )
        # Reflow keeps the first visible authored action, not an obsolete
        # numerical page. If that action disappeared, use its source index.
        anchor = self._source_rendered_anchor
        page = next(
            (number for number, entries in enumerate(pages) if anchor in entries),
            source_page_for_index(pages, self.view_index),
        )
        self._show_reading_page(page)

    def _reading_step_range(self, start: int) -> range:
        # Match the shared Guide's one mounted sheet. Neighbor details are
        # prefetched separately and never add widgets or widen the viewport.
        total = len(self.service.cards)
        begin = max(0, min(int(start), max(0, total - 1)))
        return range(begin, min(total, begin + 1))

    def _configure_imported_sheet_layout(
        self, widget: SharedGuideManualCard, card: dict,
    ) -> None:
        """One content-sized Atlas sheet for any authored source page.

        Both certified imports and read-only metadata reviews use this single
        policy. Long paragraphs keep their full scrollable height; short
        source pages do not expand into empty nested cards.
        """
        widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        widget.layout().setAlignment(Qt.AlignTop)
        # Later rich blocks may be much longer than the first flattened
        # action text. Inspect the rendered labels, not just that first row.
        labels = [
            label for label in widget.findChildren(QLabel)
            if not label.isHidden() and label.wordWrap() and label.hasHeightForWidth()
        ]
        if any(len(label.text()) > 160 for label in labels):
            viewport = self.scroll.viewport()
            margins = self.cards_layout.contentsMargins()
            label_width = max(
                120, viewport.width() - margins.left() - margins.right() - 88
            )
            estimated = max(1, widget.layout().sizeHint().height())
            for label in labels:
                wrapped = label.heightForWidth(label_width)
                estimated += max(0, wrapped - label.sizeHint().height())
            widget.setMinimumHeight(estimated)
        else:
            widget.setMinimumHeight(0)
