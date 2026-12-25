"""The one sheet renderer of every Guide."""
from __future__ import annotations

import html
import re
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
)

from app.core.map_coordinates import BRACKETED_POSITION_RE, normalize_coordinate_pair
from app.modules.encyclopedia.services.guide_source_media import (
    has_source_images,
    resolved_source_images,
)
from app.core.text import normalize_key as normalize_text
from app.ui.components import (
    AtlasGuideValidationButton,
)
from app.constants import DATA_DIR
from app.ui.theme import PALETTE
from app.ui.unity_palette import (
    UNITY_GUIDE_READING_METRICS_PX as GUIDE_READING_METRICS,
)
from app.modules.encyclopedia.services.guide_source_reading_pages import (
    source_route_blocks,
)
from app.modules.encyclopedia.views.shared_manual_card_combat import CombatCard


class SharedGuideManualCard(CombatCard):
    """Guide-agnostic canonical card with inline route semantics."""

    def __init__(
        self,
        service,
        character_key: str,
        card: dict[str, Any],
        index: int,
        parent=None,
        *,
        show_header_title: bool = True,
        page_validation_callback=None,
        links=None,
    ) -> None:
        QFrame.__init__(self, parent)
        self.links = links
        self.service = service
        self.character_key = character_key
        self.card = card
        # A mounted control must never be redirected to another source stage.
        self._source_stage_id = card.get("manual_stage_id")
        self.index = index
        self._quest_rows = self._canonical_quest_rows()
        self._quest_row_names_by_id = dict(self._quest_rows)
        # On an imported step, explicit per-action Quest attribution owns
        # ALL shortcuts. Earlier untagged rows must not steal one through
        # a name match or the legacy single-Quest heuristic.
        source_metadata = card.get("manual_runtime_metadata")
        source_step = (
            source_metadata.get("source_step")
            if isinstance(source_metadata, dict)
            else None
        )
        self._source_quest_links_explicit = (
            card.get("manual_source") is True
            and "source_step_id" in card
            and isinstance(source_step, dict)
            and any(
                isinstance(action, dict) and "quest_ids" in action
                for action in source_step.get("actions", ())
            )
        )
        self._quest_normalized_rows = tuple(
            (quest_id, self._quest_name_key(name))
            for quest_id, name in self._quest_rows if name
        )
        self._waypoint_quest_ids_by_position = None
        # One visible quest shortcut per quest and per rendered guide sheet.
        self._shown_quest_ids: set[int] = set()
        self._resource_names = self._clickable_resource_names(service, card)
        self._combat_targets: list[dict[str, Any]] = []
        self._rendered_combat_keys: set[tuple[int, int]] = set()
        self._combat_evidence_cache: dict[tuple[int, int], tuple[str, str]] = {}
        # Reuse the detached reading blocks of the mounted sheet. No second
        # route or progress cache is retained beyond this widget.
        self._source_objective_snapshots: dict[str, tuple] = {}
        self.source_rows = []
        self._last_route_position_key = ""
        # Source steps form one continuous reading surface. Their identities
        # stay on each Qt sheet for Doctor, navigation and persistence.
        self._continuous_source = (
            card.get("manual_source") is True and "source_step_id" in card
        )
        self.setObjectName("GuideManualSheet")
        self.setProperty("continuousGuideReading", self._continuous_source)

        root = QVBoxLayout(self)
        spacing = GUIDE_READING_METRICS
        root.setContentsMargins(
            spacing["sheet_horizontal"], spacing["sheet_vertical"],
            spacing["sheet_horizontal"], spacing["sheet_vertical"],
        )
        root.setSpacing(spacing["sheet_spacing"])

        if (index == 0 and not self._continuous_source
                and card.get("manual_review_only") is not True):
            self._add_legend(root)

        title_text = self._visible_stage_title()
        if show_header_title and title_text:
            title = QLabel(title_text)
            title.setObjectName("GuideManualStageTitle")
            title.setWordWrap(True)
            root.addWidget(title)

        # Imported source cards already carry the canonical ordered sections
        # from the validated Qt-free route adapter. Re-classifying their
        # flattened lines through a legacy service loses section semantics,
        # and can quietly hide before-leaving or optional source actions.
        # Existing Guide Succès/catalogue cards keep their provider path.
        # Both existing optimized routes also declare manual_source=True.
        # Only the authorized importer adds source_step_id: do not bypass the
        # shared section provider for every authorized Guide runtime.
        source_card = card.get("manual_source") is True and "source_step_id" in card
        if source_card:
            sections = card.get("manual_sections")
            manual_lines = []
            # Fail closed on missing source sections: a legacy line provider
            # must not fabricate a replacement for an imported source route.
            if not isinstance(sections, dict):
                sections = {}
        else:
            section_provider = getattr(service, "manual_sections_for_card", None)
            # The section provider owns line materialization. Lines are read
            # once, below, only when no provider exists or it returned nothing.
            sections = section_provider(character_key, card) if callable(section_provider) else None
            if not isinstance(sections, dict) or not any(sections.values()):
                line_provider = getattr(service, "manual_lines_for_card", None)
                manual_lines = (
                    line_provider(character_key, card)
                    if callable(line_provider)
                    else card.get("manual_lines", []) or []
                )
                sections = {"now": manual_lines}
        # Imported authored actions are never deduplicated by presentation
        # heuristics. Two visually identical rows may be distinct objectives.
        if not source_card:
            sections = self._without_prepare_duplicates(sections)
        self._combat_targets = self._quest_combat_targets(sections)

        if card.get("manual_review_only") is True:
            # Show the source map once per review step, including a step
            # containing only prerequisites. Never fabricate an action row.
            source_position = str(card.get("manual_review_position") or "").strip()
            source_key = self._position_key(source_position)
            if re.fullmatch(r"-?\d+,-?\d+", source_key):
                position_label = QLabel(self)
                self._set_clickable_text(
                    position_label,
                    (
                        f'<a href="travel-copy:{source_key}" '
                        f'style="color:{PALETTE["TEXT_SOFT"]};text-decoration:none;">'
                        f'Position : <b>{html.escape(source_position)}</b></a>'
                    ),
                )
                position_label.setObjectName("GuideManualPositionCopy")
                position_label.setCursor(Qt.PointingHandCursor)
                position_label.setToolTip(f"Copier /travel {source_key}")
                root.addWidget(position_label)
            if not sections.get("now") and card.get("hard_runtime_gates"):
                info = QLabel(
                    f'{len(card["hard_runtime_gates"])} prérequis à consulter '
                    "dans l’onglet Prérequis"
                )
                info.setObjectName("GuideManualReviewInfo")
                info.setWordWrap(True)
                root.addWidget(info)

        section_specs = {
            "prepare": ("À PRÉPARER", "GuideManualResourceSection"),
            "now": ("À FAIRE MAINTENANT", "GuideManualActionSection"),
            "opportunity": ("À PROFITER ICI", "GuideManualActionSection"),
            "keep": ("À CONSERVER POUR PLUS TARD", "GuideManualResourceSection"),
            "boss": ("BOSS / CAPTURES", "GuideManualCombatSection"),
            "before_leave": ("AVANT DE PARTIR", "GuideManualWarningSection"),
        }
        source_order = card.get("manual_source_action_order")
        if source_card and isinstance(source_order, list):
            # A presentation section cannot sort or swallow source content.
            by_id = {
                str(row["source_action_id"]): row
                for entries in sections.values() if isinstance(entries, list)
                for row in entries if isinstance(row, dict)
                and "source_action_id" in row
            }
            if len(by_id) != len(source_order) or any(
                key not in by_id for key in source_order
            ):
                raise ValueError("Imported guide source-action order is incomplete")
            current_section = None
            batch: list[dict[str, Any]] = []
            def flush_source_batch() -> None:
                if not batch:
                    return
                section_title, section_object = section_specs[current_section]
                self._add_line_section(
                    root, section_title, batch, section_object, current_section,
                )
                batch.clear()

            for source_action_id in source_order:
                row = by_id[source_action_id]
                section = str(row.get("source_section") or "now")
                if section not in section_specs:
                    raise ValueError("Unknown imported source section")
                if current_section is not None and section != current_section:
                    flush_source_batch()
                current_section = section
                batch.append(row)
            flush_source_batch()
        else:
            # Existing optimized guides retain their old section layout.
            for section in ("now", "opportunity", "keep", "boss", "before_leave"):
                section_title, section_object = section_specs[section]
                self._add_line_section(
                    root, section_title, sections.get(section),
                    section_object, section,
                )

        automatic = service.card_auto_complete(character_key, card)
        manual = service.page_checked(character_key, card, index)
        blocking = bool(
            callable(getattr(service, "manual_order_choice_blocking", None))
            and service.manual_order_choice_blocking(character_key, card)
        )
        trigger_ready = bool(
            callable(getattr(service, "manual_order_choice_required", None))
            and service.manual_order_choice_required(character_key, card)
        )
        if blocking:
            label = "Choisir l’ordre" if trigger_ready else "Rang 20 requis"
        elif automatic:
            label = "Valider"
        else:
            label = "Valider"
        self.page_check = AtlasGuideValidationButton(label)
        self.page_check.setChecked(bool((automatic or manual) and not blocking))
        self.page_check.setEnabled(not automatic and not blocking)
        if page_validation_callback is not None:
            # Shared Guide owns selection-aware writes; do not also write to the
            # fallback global character through the legacy card handler.
            self.page_check.toggled.connect(page_validation_callback)
        elif not automatic and not blocking:
            self.page_check.setToolTip(
                "Valider cette fiche. La progression automatique reste prioritaire lorsqu’Atlas dispose de la preuve."
            )
            self.page_check.toggled.connect(self._page_toggled)

    def _visible_stage_title(self) -> str:
        """Keep authored action titles, hide redundant route/zone headings."""
        title = " ".join(str(self.card.get("manual_title") or "").split()).strip()
        normalized = normalize_text(title)
        if not title or normalized in {"fiche de route", "etape gps"}:
            return ""
        if normalized.startswith("etape gps"):
            return ""
        for field in ("manual_route_position", "zone", "subzone", "destination"):
            candidate = normalize_text(self.card.get(field))
            if candidate and (normalized == candidate or normalized in candidate):
                return ""
        return title

    def _add_line_section(
        self,
        root: QVBoxLayout,
        title: str,
        rows,
        object_name: str,
        section_key: str,
    ) -> None:
        visible = [
            row
            for row in rows or []
            if isinstance(row, dict) and (
                str(row.get("text") or "").strip()
                or has_source_images(row)
            )
        ]
        if not visible:
            return

        review_only = self.card.get("manual_review_only") is True
        if self._continuous_source:
            # An authored step already owns the outer Atlas sheet. Its
            # actions are lines inside that sheet, not another boxed fiche.
            frame = None
            layout = QVBoxLayout()
        else:
            frame = QFrame()
            frame.setObjectName(object_name)
            layout = QVBoxLayout(frame)
        spacing = GUIDE_READING_METRICS
        if self._continuous_source:
            # Newlines, not section cards or sub-step labels, separate actions.
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(spacing["section_spacing"])
        else:
            layout.setContentsMargins(
                spacing["section_horizontal"], spacing["section_vertical"],
                spacing["section_horizontal"], spacing["section_vertical"],
            )
            layout.setSpacing(spacing["section_spacing"])

        # A source guide's authored paragraphs and positions are enough.
        # Do not repeat artificial Atlas section headings inside a step.
        if not self._continuous_source:
            heading = QLabel(title)
            heading.setObjectName("GuideManualSectionTitle")
            layout.addWidget(heading)
        # Share only presentation containers for contiguous, proven map
        # coordinates. Preserve each authored action, its click targets and
        # exact ordering; never fuse objectives or infer that a zone is a map.
        def group_key(row: dict[str, Any]) -> str:
            if self._continuous_source:
                return ""
            if section_key != "now" or str(row.get("kind") or "") != "action":
                return ""
            if self._is_combat_row("action", str(row.get("text") or "")):
                return ""
            key = self._position_key(str(row.get("position") or ""))
            return key if re.fullmatch(r"-?\d+,-?\d+", key) else ""

        group_keys = [group_key(row) for row in visible]
        group_layout = None
        group_position = ""
        combat_heading_added = False
        # This catalogue index is immutable for one sheet. Rebuilding it for
        # every rendered line multiplied the cost of long Guides by the
        # number of linked Quests, even for a simple hover tooltip.
        quest_names = getattr(self, "_quest_row_names_by_id", None)
        if quest_names is None:
            quest_names = dict(self._quest_rows)
        for row_index, row in enumerate(visible):
            source_action_data = row.get("source_action") if self._continuous_source else None
            rich_original = (
                source_action_data.get("rich_blocks")
                if isinstance(source_action_data, dict) else None
            )
            source_rich = rich_original
            source_entries = ()
            if isinstance(rich_original, list):
                source_entries = tuple(source_route_blocks(rich_original, self.card))
                source_rich = [block for _, block in source_entries]
                if not source_rich:
                    # The sheet can consist exclusively of prerequisites.
                    # Keep them in Prérequis, not as an empty selectable row.
                    continue
            text = str(row.get("text") or "").strip()
            position = (
                "" if review_only else
                self._display_position(str(row.get("position") or ""))
            )
            kind = str(row.get("kind") or "")
            # The source owns line breaks, Qt must not inject list bullets.
            prefix = "⚠ " if kind == "warning" else ""
            combat_line = self._is_combat_row(kind, text)

            row_widget = QFrame()
            row_widget.setObjectName("GuideManualLineRow")
            if self.card.get("manual_source") is True and "source_step_id" in self.card:
                # Stable, source-authored ordering evidence for Doctor.
                # No extra visual widget or per-guide renderer is introduced.
                row_widget.setProperty(
                    "sourceActionId", str(row.get("source_action_id") or ""),
                )
            # Qt's shared QSS owns every color, including combat accents.
            # A semantic state replaces per-row local RGBA overrides.
            if combat_line and not self._continuous_source:
                row_widget.setProperty("guideRole", "combat")
            row_layout = QHBoxLayout(row_widget)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(GUIDE_READING_METRICS["row_spacing"])

            # Use the exact typed NPC on imported source actions. The
            # heuristic for legacy prose cannot recognize every capitalization
            # or dialogue phrasing; source identity must win for these cards.
            source_action = (
                row.get("source_action")
                if self.card.get("manual_source") is True and "source_step_id" in self.card else None
            )
            source_npc = (
                source_action.get("npc")
                if isinstance(source_action, dict) else None
            )
            npc_names = self._npc_names(text)
            if isinstance(source_npc, str) and source_npc.strip():
                npc_names.append(source_npc.strip())

            coordinate = BRACKETED_POSITION_RE.fullmatch(position)
            position_key = normalize_coordinate_pair(*coordinate.groups()) if coordinate else None
            is_coordinate = position_key is not None
            if is_coordinate:
                coordinate_label = QLabel(row_widget)
                coordinate_label.setWordWrap(True)
                self._set_clickable_text(
                    coordinate_label,
                    (
                        f'{html.escape(prefix)}<a href="travel-copy:{position_key}" '
                        f'style="color:{PALETTE["TEXT_SOFT"]};text-decoration:none;">'
                        f'<b>{html.escape(position)}</b></a>'
                    ),
                )
                coordinate_label.setObjectName("GuideManualPositionCopy")
                coordinate_label.setCursor(Qt.PointingHandCursor)
                coordinate_label.setToolTip(f"Copier /travel {position_key}")
                coordinate_label.setAccessibleName(f"Copier /travel {position_key}")
                row_layout.addWidget(coordinate_label, 0, Qt.AlignTop)
            line = QLabel()
            rendered_text = self._format_line_html(
                "" if self._continuous_source else "— " if is_coordinate else prefix,
                "" if is_coordinate else position,
                text, npc_names, self._resource_names,
                entity_links=self._source_monster_entity_links(source_action),
                item_kinds=self._source_item_kinds(source_action),
            )
            if isinstance(source_action, dict):
                rendered_text = self._inline_source_item_images(
                    rendered_text, source_action,
                )
            if not self._continuous_source:
                source_rich = (
                    source_action.get("rich_blocks")
                    if isinstance(source_action, dict) else None
                )
            if isinstance(source_rich, list) and source_rich:
                # The first VISIBLE block may differ from the first source
                # block when a prerequisite was moved to its dedicated tab.
                if source_rich[0]["type"] in {"paragraph", "heading"}:
                    rendered_text = (
                        html.escape(
                            "" if self._continuous_source
                            else "— " if is_coordinate else prefix
                        )
                        + self._line_markup(source_rich[0]["runs"])
                    )
                else:
                    rendered_text = ""
            self._set_clickable_text(line, rendered_text)
            if not rendered_text:
                line.hide()
            if section_key == "prepare":
                line.setObjectName("GuideManualLine")
                line.setProperty("guideRole", "preparation")
            elif combat_line:
                line.setObjectName("GuideManualCombatInlineText")
            else:
                source_kind = (
                    row.get("source_action_kind")
                    if self.card.get("manual_source") is True
                    and "source_step_id" in self.card else None
                )
                # Imported source semantics take precedence over prose
                # heuristics, using the existing global Guide styles.
                if source_kind == "choice":
                    line.setObjectName("GuideManualSpecial")
                elif source_kind == "dungeon":
                    line.setObjectName("GuideManualCombat")
                else:
                    line.setObjectName(self._line_object_name(kind, text))
            line.setWordWrap(True)
            # Imported actions may identify their own Quest precisely.
            # An explicit empty list means no shortcut on this action; never
            # guess from the step's other quests or from matching text.
            source_action = (
                row.get("source_action")
                if self.card.get("manual_source") is True
                and "source_step_id" in self.card
                else None
            )
            if isinstance(source_action, dict) and "quest_ids" in source_action:
                related_quest_ids = [
                    quest_id for quest_id in source_action["quest_ids"]
                    if quest_id in quest_names
                ]
            elif self._source_quest_links_explicit:
                related_quest_ids = []
            else:
                related_quest_ids = self._quest_ids_for_row(row)
            related_names = [
                quest_names[quest_id]
                for quest_id in related_quest_ids
                if quest_id in quest_names
            ]
            if related_names:
                line.setToolTip("Quête : " + " · ".join(related_names))
            row_layout.addWidget(line, 1)
            # An imported guide may reference a Quest from any source section.
            # The first explicit action gets its shortcut; later mentions
            # keep their hover tooltip without repeating the clickable icon.
            explicit_source_link = (
                isinstance(source_action, dict)
                and self._source_quest_links_explicit
                and "quest_ids" in source_action
            )
            if section_key == "now" or (explicit_source_link and related_quest_ids):
                self._add_inline_quest_links(
                    row_layout, row, quest_ids=related_quest_ids,
                )

            current_key = group_keys[row_index]
            adjacent = bool(current_key) and (
                (row_index > 0 and group_keys[row_index - 1] == current_key)
                or (
                    row_index + 1 < len(group_keys)
                    and group_keys[row_index + 1] == current_key
                )
            )
            if adjacent:
                if group_layout is None or group_position != current_key:
                    group = QFrame()
                    group.setObjectName("GuideManualActionGroup")
                    group_layout = QVBoxLayout(group)
                    group_layout.setContentsMargins(0, 0, 0, 0)
                    group_layout.setSpacing(2)
                    layout.addWidget(group)
                    group_position = current_key
                group_layout.addWidget(row_widget)
            else:
                group_layout = None
                group_position = ""
                layout.addWidget(row_widget)
            target_layout = layout if group_layout is None else group_layout
            if isinstance(source_rich, list) and source_rich:
                action_id = str(row.get("source_action_id") or "")
                first_visible_is_text = source_rich[0]["type"] in {"paragraph", "heading"}
                allow_objectives = not review_only and section_key != "prepare"
                if allow_objectives:
                    self._source_objective_snapshots[action_id] = source_entries
                if first_visible_is_text:
                    self.source_rows.append((target_layout, target_layout.count() - 1))
                if first_visible_is_text and allow_objectives:
                    self._add_source_dungeon(target_layout, source_rich[0]["runs"], action_id)
                followups = source_rich[1:] if first_visible_is_text else source_rich
                if followups:
                    self._add_source_rich_followups(
                        target_layout, followups, action_id, allow_objectives=allow_objectives,
                    )

            # Typed data from the authorized source must remain visible even
            # when the author omitted a quantity, NPC or dialogue choice in
            # the free-text instruction. These labels are informational only:
            # no invented quest completion/monster objective is written.
            # Legacy Guide Succès and catalogue rows are untouched.
            if self.card.get("manual_source") is True and "source_step_id" in self.card:
                source_action = row.get("source_action")
                if isinstance(source_action, dict):
                    details: list[str] = []
                    npc = source_action.get("npc")
                    if isinstance(npc, str) and npc.strip() and (
                        normalize_text(npc) not in normalize_text(text)
                    ):
                        details.append(f"PNJ : {npc.strip()}")
                    choice = source_action.get("dialogue_choice")
                    if isinstance(choice, str) and choice.strip() and (
                        normalize_text(choice) not in normalize_text(text)
                    ):
                        details.append(f"Réponse : {choice.strip()}")
                    for field, caption in (("items", "Objets"), ("monsters", "Combats")):
                        entries = source_action.get(field)
                        if not isinstance(entries, list) or not entries:
                            continue
                        missing = [
                            f"×{entry['quantity']} {entry['name']}"
                            for entry in entries
                            if isinstance(entry, dict)
                            and isinstance(entry.get("name"), str)
                            and type(entry.get("quantity")) is int
                            and entry["quantity"] > 0
                            and (
                                normalize_text(entry["name"]) not in normalize_text(text)
                                or not re.search(
                                    rf"(?<!\d){entry['quantity']}(?!\d)", text
                                )
                            )
                        ]
                        if missing:
                            details.append(f"{caption} : " + " · ".join(missing))
                    if details:
                        detail_label = QLabel()
                        detail_label.setObjectName("GuideManualSourceActionDetail")
                        self._set_clickable_text(
                            detail_label,
                            self._format_line_html(
                                "", "", " — ".join(details),
                                self._npc_names(" ".join(details)) + (
                                    [source_npc.strip()]
                                    if isinstance(source_npc, str) and source_npc.strip()
                                    else []
                                ),
                                self._resource_names,
                                entity_links=self._source_monster_entity_links(source_action),
                                item_kinds=self._source_item_kinds(source_action),
                            ),
                        )
                        detail_label.setWordWrap(True)
                        target_layout.addWidget(detail_label)

            # Never insert generated combat substeps into verbatim source
            # reading. Source monsters stay in their authored action/link.
            combat_targets = (
                [] if self._continuous_source
                else self._combat_targets_for_row(row, section_key)
            )
            if combat_targets and not combat_heading_added:
                combat_heading = QLabel("Faire les combats :")
                combat_heading.setObjectName("GuideManualCombatTargetsTitle")
                target_layout.addWidget(combat_heading)
                combat_heading_added = True
            for target in combat_targets:
                self._add_combat_target(target_layout, target)
            images = resolved_source_images(row, roots=(DATA_DIR.parent, DATA_DIR))
            if images:
                self._append_source_images(
                    target_layout, images,
                    str(row.get("caption") or text),
                )
            elif has_source_images(row):
                missing = QLabel("Illustration absente des fichiers locaux")
                missing.setObjectName("GuideManualWarning")
                target_layout.addWidget(missing)

        if self._continuous_source:
            root.addLayout(layout)
        else:
            root.addWidget(frame)


__all__ = ["SharedGuideManualCard"]
