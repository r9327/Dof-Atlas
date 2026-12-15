from __future__ import annotations

import html
import re
from collections import Counter
from urllib.parse import quote
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSignalBlocker, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QCursor, QDesktopServices, QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStyle,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from app.core.character_identity import is_character_key
from app.core.item_artwork import item_icon_path
from app.core.numbers import clamped_percent
from app.core.map_coordinates import BRACKETED_POSITION_RE, normalize_coordinate_pair
from app.modules.encyclopedia.services.guide_quest_view_model import quest_solution_steps
from app.modules.encyclopedia.services.guide_preparation_model import (
    PREPARATION_CATEGORIES, TeamPreparationNeed, aggregate_remaining,
    aggregate_route_team_remaining, category_for, matches_preparation_category,
    preparation_progress_item_key, preparation_ready_key,
    preparation_stock_presentation,
)
from app.modules.encyclopedia.services.guide_source_media import (
    has_source_images,
    resolved_source_images,
)
from app.modules.encyclopedia.views.guide_ultime_manual_view import (
    GuideUltimeManualCard,
    GuideUltimeManualView,
)
from app.core.text import normalize_key as normalize_text
from app.ui.components import (
    AtlasButton, AtlasImagePopup, exec_transient_dialog,
    atlas_guide_arrow_icon, configure_unity_number_spinbox, configure_unity_scroll_area,
    clear_unity_widget_layout,
    AtlasGuideProgressDonut, AtlasGuideParticipantPortrait,
    AtlasGuideReadingHeader, AtlasGuideReadingNav, AtlasGuideSheetHeader,
    AtlasGuidePreparationPanel, AtlasGuidePreparationRow, AtlasGuidePreparationSummary,
    AtlasGuideValidationButton, set_unity_progress_counts, atlas_preparation_copy_button,
    atlas_guide_symbol_icon as _guide_symbol_icon,
    _cached_atlas_guide_symbol_icon as _cached_guide_symbol_icon,
)
from app.ui.unity_skin import apply_unity_panel_shadow, sprite_icon_path
from app.constants import DATA_DIR
from app.modules.encyclopedia.services.image_service import ENCYCLOPEDIA_IMAGE_SERVICE
from app.ui.theme import PALETTE
from app.ui.unity_palette import (
    UNITY_CONTROL_SIZES_PX, UNITY_GUIDE_READING_METRICS_PX as GUIDE_READING_METRICS,
    UNITY_SIZES_PX as SIZES, UNITY_SPACING_PX,
)
from app.ui.entity_link_roles import (
    ENTITY_LINK_COLOR_ROLES, GUIDE_SOURCE_HIGHLIGHT_COLOR_ROLES,
    entity_text_markup, entity_link_markup,
)
from app.modules.encyclopedia.providers.achievement_provider import dungeon_achievement_labels
from app.modules.encyclopedia.services.guide_source_reading_pages import (
    source_dungeon_target, source_monster_target, source_route_blocks,
)
from app.modules.encyclopedia.services.guide_source_rich_blocks import image_bytes




@lru_cache(maxsize=512)
def _guide_entity_icon_path(kind: str, game_id: int) -> Path | None:
    """Resolve only packaged, typed game IDs; never fetch a remote image."""
    from app.core.entity_identity import canonical_entity_key

    try:
        identity = canonical_entity_key(kind, game_id)
    except ValueError:
        return None
    entity_kind, canonical_id = identity.split(":", 1)
    if entity_kind == "item":
        artwork = item_icon_path(game_id)
        return Path(artwork) if artwork else None
    if entity_kind == "profession":
        folders = (DATA_DIR / "images" / "misc" / "jobs",)
    elif entity_kind in {"monster", "boss", "dungeon", "npc", "quest", "achievement"}:
        # Optional shipped directories are treated as absent, never fabricated.
        folders = (DATA_DIR / "images" / f"{entity_kind}s",)
    else:
        return None
    for folder in folders:
        path = folder / f"{canonical_id}.png"
        if path.is_file():
            return path
    return None






_COMBAT_STOP_WORDS = {
    "affronter",
    "battre",
    "boss",
    "capture",
    "combat",
    "contre",
    "dans",
    "des",
    "du",
    "elle",
    "faire",
    "les",
    "monstre",
    "pour",
    "quete",
    "tuer",
    "une",
    "vaincre",
}



_PreparationNeed = TeamPreparationNeed


class _GuideZoomableSourceImage(QLabel):
    """Thumbnail preserving original pixels for a click-to-zoom Qt popup."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("GuideManualSourceImage")
        self.setCursor(Qt.PointingHandCursor)
        self.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._full_source_pixmap = QPixmap()

    def set_source_pixmap(self, pixmap: QPixmap, alt: str) -> None:
        if pixmap.isNull():
            self.setText("Illustration source non affichable : " + alt)
            return
        self._full_source_pixmap = pixmap
        self.setPixmap(pixmap.scaled(
            QSize(
                GUIDE_READING_METRICS["source_image_max_width"],
                GUIDE_READING_METRICS["source_image_max_height"],
            ),
            Qt.KeepAspectRatio, Qt.SmoothTransformation,
        ))
        self.setToolTip("Cliquer pour agrandir · " + alt)
        self.setAccessibleName("Agrandir l'illustration : " + alt)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and not self._full_source_pixmap.isNull():
            self.open_zoom()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def open_zoom(self) -> None:
        if self._full_source_pixmap.isNull():
            return
        dialog = AtlasImagePopup(
            self._full_source_pixmap, self,
            title="Illustration du guide · zoom", interactive_zoom=True,
        )
        exec_transient_dialog(dialog)


def _source_objectives_layout(layout: QVBoxLayout, *, dungeon: bool = False) -> QVBoxLayout:
    # Consecutive monster targets share one existing combat section and one shadow.
    if not dungeon and layout.count():
        previous = layout.itemAt(layout.count() - 1).widget()
        if previous is not None and previous.property("guideObjectiveGroup") == "combat":
            return previous.layout()
    panel = QFrame()
    panel.setObjectName("GuideManualDungeonSection" if dungeon else "GuideManualCombatSection")
    panel.setProperty("guideObjectiveGroup", "dungeon" if dungeon else "combat")
    content = QVBoxLayout(panel)
    margin = UNITY_SPACING_PX["sm"]
    content.setContentsMargins(margin, UNITY_SPACING_PX["xs"], margin, UNITY_SPACING_PX["xs"])
    content.setSpacing(UNITY_SPACING_PX["xxs"])
    apply_unity_panel_shadow(panel, alpha=64)
    layout.addWidget(panel)
    return content


def _disable_stale_source_objective(*controls) -> None:
    for control in controls:
        control.setEnabled(False)
        control.setToolTip("Objectif modifié : rouvrez la fiche pour actualiser les commandes.")


def _source_monster_control(layout, item, *, read_count=None, write_count=None, is_current=None) -> bool:
    target = source_monster_target(item)
    if target is None:
        return False
    monster_id, required, monster = target
    row = QFrame()
    row.setObjectName("GuideManualCombatInlineRow")
    controls = QHBoxLayout(row)
    controls.setContentsMargins(0, 0, 0, 0)
    check = QCheckBox()
    check.setObjectName("GuideManualCombatCheck")
    check.setAccessibleName(f"Valider {monster}")
    count = configure_unity_number_spinbox(
        QSpinBox(), minimum=0, maximum=required, value=0,
        object_name="GuideManualMonsterCount", suffix=f"/{required}", compact=True,
    )
    count.setKeyboardTracking(False)
    count.setAccessibleName(f"Nombre de {monster} vaincus")
    name_run = next(run for run in item["runs"] if run.get("entity_id") == monster_id
                    and run.get("role") in {"monster", "boss"})
    label = QLabel(SharedGuideManualCard._source_rich_markup(
        [name_run], local_entity_links=False,
    ))
    label.setObjectName("GuideManualLine")
    label.setTextFormat(Qt.RichText)
    label.setTextInteractionFlags(Qt.TextBrowserInteraction)
    label.setOpenExternalLinks(False)
    label.linkActivated.connect(_GuideContinuousSourcePage._open_source_link)
    label.setWordWrap(True)
    controls.addWidget(check)
    controls.addWidget(count)
    controls.addWidget(label, 1)
    _source_objectives_layout(layout).addWidget(row)

    saved = read_count() if read_count is not None else 0

    def refresh() -> None:
        with QSignalBlocker(check), QSignalBlocker(count):
            check.setChecked(saved >= required)
            count.setValue(min(saved, required))

    def save(amount: int) -> None:
        nonlocal saved
        if write_count is not None:
            try:
                if is_current is None or is_current():
                    write_count(amount, saved)
                    if is_current is None or is_current():
                        saved = read_count()
                        refresh()
                        return
            except (ValueError, KeyError, TypeError):
                # The source contract may have disappeared during a callback.
                pass
            _disable_stale_source_objective(check, count)
        refresh()

    check.setEnabled(write_count is not None)
    count.setEnabled(write_count is not None)
    check.toggled.connect(lambda checked: save(required if checked else 0))
    count.valueChanged.connect(save)
    refresh()
    return True


def _source_dungeon_checks(
    layout, dungeon_id: int, runs: list[dict[str, Any]], *, completed=None, update=None,
    is_current=None,
) -> None:
    achievements = dungeon_achievement_labels(dungeon_id)
    if not achievements:
        return
    dungeon_name = next(
        run["text"] for run in runs
        if run.get("role") == "dungeon" and run.get("entity_id") == dungeon_id
    )
    dungeon_key = normalize_text(dungeon_name)
    labels = []
    for achievement_id, name in achievements:
        is_dungeon = normalize_text(name) == dungeon_key
        qualifier = re.fullmatch(r".+ \(([^()]+)\)", name) if not is_dungeon else None
        labels.append((is_dungeon, achievement_id, name, qualifier[1] if qualifier else name))
    repeated = Counter(normalize_text(short) for _, _, _, short in labels)
    # A linked dungeon can contain several bosses with the same challenge.
    # Keep their full labels when shortening would make two choices identical.
    content = _source_objectives_layout(layout, dungeon=True)
    for _, achievement_id, name, short in sorted(labels, key=lambda row: not row[0]):
        check = QCheckBox(short if repeated[normalize_text(short)] == 1 else name)
        check.setObjectName("GuideManualDungeonAchievement")
        if check.text() != name:
            check.setToolTip(name)
        check.setChecked(completed(achievement_id) if completed is not None else False)
        check.setEnabled(update is not None)
        if update is not None:
            def save(value, aid=achievement_id, box=check):
                try:
                    current = is_current is None or is_current()
                    if current:
                        update(dungeon_id, aid, value)
                        current = is_current is None or is_current()
                    if not current:
                        _disable_stale_source_objective(box)
                except (ValueError, KeyError, TypeError):
                    _disable_stale_source_objective(box)
                with QSignalBlocker(box):
                    box.setChecked(completed(aid))
            check.toggled.connect(save)
        content.addWidget(check)


class _GuideContinuousSourcePage(QFrame):
    """ONE indexed reader containing whole authored blocks, never step cards."""

    def __init__(
        self, entries: tuple[dict[str, Any], ...],
        *, parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("GuideManualSheet")
        self.setProperty("sourceContinuousReading", True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        layout = QVBoxLayout(self)
        spacing = GUIDE_READING_METRICS
        layout.setContentsMargins(
            spacing["sheet_horizontal"], spacing["sheet_vertical"],
            spacing["sheet_horizontal"], spacing["sheet_vertical"],
        )
        layout.setSpacing(spacing["reading_gap"])
        layout.setAlignment(Qt.AlignTop)
        for entry in entries:
            block = entry["block"]
            kind = block["type"]
            if kind in {"paragraph", "heading", "checklist_item"}:
                if kind == "checklist_item" and _source_monster_control(layout, block["item"]):
                    continue
                runs = (
                    block["item"].get("runs") or [{
                        "text": block["item"]["text"], "role": "plain",
                    }]
                    if kind == "checklist_item" else block["runs"]
                )
                label = QLabel(self)
                label.setObjectName(
                    "GuideManualSectionTitle" if kind == "heading"
                    else "GuideManualSourceChecklistText" if kind == "checklist_item"
                    else "GuideManualLine"
                )
                label.setTextFormat(Qt.RichText)
                label.setTextInteractionFlags(Qt.TextBrowserInteraction)
                label.setOpenExternalLinks(False)
                label.linkActivated.connect(self._open_source_link)
                # A metadata-only review has no Atlas navigator. References
                # stay readable without opening a browser.
                label.setText(SharedGuideManualCard._source_rich_markup(
                    runs, local_entity_links=False,
                ))
                label.setWordWrap(True)
                layout.addWidget(label)
                dungeon_id = source_dungeon_target(runs)
                if dungeon_id is not None:
                    _source_dungeon_checks(layout, dungeon_id, runs)
            elif kind == "image":
                image = _GuideZoomableSourceImage(self)
                pix = QPixmap()
                if pix.loadFromData(image_bytes(block)):
                    image.set_source_pixmap(pix, str(block["alt"]))
                else:
                    image.setText("Image source non affichable : " + str(block["alt"]))
                layout.addWidget(image)
            else:
                raise ValueError("Unsupported original source block: " + kind)

    @staticmethod
    def _open_source_link(href: str) -> None:
        copied = GuideUltimeManualCard._copy_text_for_link(href)
        if copied:
            QApplication.clipboard().setText(copied)



class SharedGuideManualCard(GuideUltimeManualCard):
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
    ) -> None:
        QFrame.__init__(self, parent)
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
            if callable(section_provider):
                sections = section_provider(character_key, card)
                # The section provider owns line materialization. Avoid
                # calling manual_lines_for_card twice for the same sheet.
                manual_lines = []
            else:
                line_provider = getattr(service, "manual_lines_for_card", None)
                manual_lines = (
                    line_provider(character_key, card)
                    if callable(line_provider)
                    else card.get("manual_lines", []) or []
                )
                sections = {"now": manual_lines}
            if not isinstance(sections, dict) or not any(sections.values()):
                if not manual_lines:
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

    @staticmethod
    def _is_combat_row(kind: str, text: str) -> bool:
        if str(kind or "").casefold() == "combat":
            return True
        normalized = normalize_text(text)
        return any(
            token in normalized
            for token in ("combat", "battre", "vaincre", "tuer", "affronter", "boss", "capture")
        )

    @staticmethod
    def _combat_tokens(value: Any) -> set[str]:
        normalized = normalize_text(value)
        return {
            token
            for token in normalized.split()
            if len(token) >= 4 and token not in _COMBAT_STOP_WORDS
        }

    @classmethod
    def _combat_text_matches(cls, row_text: Any, *candidates: Any) -> bool:
        row_normalized = normalize_text(row_text)
        if not row_normalized:
            return False
        row_tokens = cls._combat_tokens(row_text)
        for candidate in candidates:
            normalized = normalize_text(candidate)
            if not normalized:
                continue
            if normalized in row_normalized or row_normalized in normalized:
                return True
            candidate_tokens = cls._combat_tokens(candidate)
            if candidate_tokens and row_tokens.intersection(candidate_tokens):
                return True
        return False

    def _display_position(self, raw_position: str) -> str:
        """Show one coordinate per contiguous map group for every shared guide."""
        value = str(raw_position or "").strip()
        key = self._position_key(value)
        if not key:
            return value
        if key == self._last_route_position_key:
            return ""
        self._last_route_position_key = key
        return value

    @staticmethod
    def _inline_source_item_images(rendered: str, source_action: Any) -> str:
        """Decorate verified source item links with existing local item images.

        Only an explicit numeric item ID and a matching already-clickable name
        qualify. Missing artwork keeps the exact text/link unchanged; never
        infer an ID from prose or place image URLs from imported source data.
        """
        if not isinstance(source_action, dict):
            return rendered
        items = source_action.get("items")
        if not isinstance(items, list):
            return rendered
        for item in items[:6]:
            if not isinstance(item, dict):
                continue
            item_id, name = item.get("item_id"), item.get("name")
            if type(item_id) is not int or item_id <= 0 or not isinstance(name, str):
                continue
            href = html.escape(f"item-copy:{quote(name, safe='')}", quote=True)
            anchor = f'<a href="{href}"'
            if anchor not in rendered:
                continue
            path = _guide_entity_icon_path("item", item_id)
            if path is None:
                continue
            icon = f'<img src="{html.escape(path.as_uri(), quote=True)}" width="16" height="16" alt="" /> '
            rendered = rendered.replace(anchor, icon + anchor, 1)
        return rendered

    @staticmethod
    def _source_item_kinds(source_action: Any) -> tuple[tuple[str, str], ...]:
        """Use explicit source categories; unknown items remain regular items."""
        if not isinstance(source_action, dict):
            return ()
        items = source_action.get("items")
        if not isinstance(items, list):
            return ()
        result: list[tuple[str, str]] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            kind = item.get("item_type")
            if isinstance(name, str) and name.strip() and isinstance(kind, str) and kind in {
                "item", "resource", "equipment"
            }:
                result.append((name.strip(), "equipment" if kind == "equipment" else "item"))
        return tuple(result)

    @staticmethod
    def _source_monster_entity_links(
        source_action: Any,
    ) -> tuple[tuple[str, str, int], ...]:
        """Only source-confirmed game IDs can point to the Bestiary.

        The Bestiary will resolve the family from the monster ID itself.
        Never guess identity from an action title or a combat checkbox.
        """
        if not isinstance(source_action, dict):
            return ()
        monsters = source_action.get("monsters")
        if not isinstance(monsters, list):
            return ()
        links: list[tuple[str, str, int]] = []
        for monster in monsters:
            if not isinstance(monster, dict):
                continue
            name = monster.get("name")
            monster_id = monster.get("monster_id")
            boss_id = monster.get("boss_id")
            if not isinstance(name, str) or not name.strip():
                continue
            if type(boss_id) is int and boss_id > 0 and monster_id is None:
                links.append((name.strip(), "boss", boss_id))
            elif type(monster_id) is int and monster_id > 0 and boss_id is None:
                links.append((name.strip(), "monster", monster_id))
        return tuple(links)

    def _copy_link_target(self, href: str) -> None:
        # Keep item names and /travel copy behavior independent of Bestiary.
        match = re.fullmatch(r"atlas-entity:(monster|boss|quest|achievement):([1-9]\d{0,9})", str(href or ""))
        if match and int(match.group(2)) <= 2**31 - 1:
            kind, entity_id = match.group(1), int(match.group(2))
            if kind == "quest":
                self.questRequested.emit(
                    entity_id, str(self.card.get("manual_stage_id") or ""), self.index,
                )
            else:
                self.entityRequested.emit(kind, entity_id)
            return
        if str(href or "").startswith("https://"):
            # Imported pages render references without any web fallback.
            # Keep the existing behavior for non-imported cards only.
            if not self._continuous_source:
                QDesktopServices.openUrl(QUrl(str(href)))
            return
        super()._copy_link_target(href)

    @staticmethod
    def _source_rich_markup(
        runs: list[dict[str, Any]], *, local_entity_links: bool = True,
    ) -> str:
        """Source-authored spans, styled only through indexed Unity roles."""
        result: list[str] = []
        for run in runs:
            text = str(run["text"])
            role = str(run.get("role", "plain"))
            entity_id = run.get("entity_id")
            # Navigate only with an explicit typed source ID. The original
            # URL stays in the source snapshot, not in the reader markup.
            if type(entity_id) is int and 0 < entity_id <= 2**31 - 1:
                if local_entity_links and role in {"monster", "boss", "quest", "achievement"}:
                    result.append(entity_link_markup(
                        text, role, f"atlas-entity:{role}:{entity_id}", PALETTE,
                    ))
                    continue
                if role in {"item", "equipment"} and text.strip():
                    result.append(entity_link_markup(
                        text, role, f"item-copy:{quote(text.strip(), safe='')}", PALETTE,
                    ))
                    continue
            if role == "position":
                position = BRACKETED_POSITION_RE.fullmatch(text.strip())
                target = normalize_coordinate_pair(*position.groups()) if position else None
                if target is not None:
                    result.append(entity_link_markup(
                        text, "position", f"travel-copy:{target}", PALETTE,
                    ))
                    continue
            highlight = GUIDE_SOURCE_HIGHLIGHT_COLOR_ROLES.get(role)
            if role == "warning":
                highlight = "DANGER_TEXT"
            if role == "plain" or highlight is not None:
                # Authored highlighting also applies inside a coordinate link.
                coordinate_palette = PALETTE if highlight is None else {
                    ENTITY_LINK_COLOR_ROLES["position"]: PALETTE[highlight],
                }
                pieces: list[str] = []
                cursor = 0
                for match in re.finditer(
                    r"\[(?:zaap:\s*)?\s*(-?\d+)\s*,\s*(-?\d+)\s*\]", text, re.I
                ):
                    pieces.append(html.escape(text[cursor:match.start()]))
                    target = normalize_coordinate_pair(*match.groups())
                    pieces.append(
                        entity_link_markup(match.group(), "position",
                                           f"travel-copy:{target}", coordinate_palette)
                        if target is not None else html.escape(match.group())
                    )
                    cursor = match.end()
                pieces.append(html.escape(text[cursor:]))
                mark = "".join(pieces)
                if highlight is not None:
                    mark = f'<span style="color:{PALETTE[highlight]};">{mark}</span>'
            else:
                mark = entity_text_markup(text, role, PALETTE)
            result.append(mark)
        # QLabel rich text collapses raw newlines into whitespace. The capture
        # already distinguishes authored <br> from ordinary DOM whitespace;
        # restore those breaks in HTML without altering source runs or links.
        return "".join(result).replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br/>")

    @staticmethod
    def _append_source_images(
        layout: QVBoxLayout, image_paths: tuple[str, ...], caption: str,
    ) -> None:
        if not image_paths:
            return
        # Reuse the existing asynchronous, clickable zoom viewer from Quêtes;
        # the shared Dev UI metrics own the small inline preview geometry.
        from app.modules.encyclopedia.views.guides_view import SolutionImageLabel

        size = (
            GUIDE_READING_METRICS["source_image_max_width"],
            GUIDE_READING_METRICS["source_image_max_height"],
        )
        for path in image_paths:
            layout.addWidget(
                SolutionImageLabel(
                    path, caption=caption, max_preview_size=size,
                ),
                0, Qt.AlignLeft,
            )


    def _can_edit_source_objectives(self) -> bool:
        cached = getattr(self, "_source_objectives_editable", None)
        if cached is None:
            can_write = getattr(self.service, "can_write_progress", None)
            cached = is_character_key(self.character_key) and callable(can_write) and can_write()
            self._source_objectives_editable = cached
        return cached

    def _source_objective_is_current(self, action_id: str) -> bool:
        checker = getattr(self.service, "source_objective_snapshot_current", None)
        blocks = self._source_objective_snapshots.get(action_id)
        return bool(
            blocks is not None and callable(checker)
            and isinstance(self._source_stage_id, str)
            and self.card.get("manual_stage_id") == self._source_stage_id
            and checker(self._source_stage_id, action_id, blocks)
        )

    def _add_source_monster(
        self, layout: QVBoxLayout, item: dict[str, Any], action_id: str,
    ) -> bool:
        if source_monster_target(item) is None:
            return False
        stage = self._source_stage_id
        character = self.character_key
        service = self.service
        args = (character, stage, action_id, item["id"])
        can_read = is_character_key(character) and callable(getattr(service, "source_monster_count", None))
        can_write = can_read and self._can_edit_source_objectives()
        can_read = can_read and self._source_objective_is_current(action_id)
        can_write = can_write and can_read
        return _source_monster_control(
            layout, item,
            read_count=(lambda: service.source_monster_count(*args)) if can_read else None,
            write_count=(
                lambda value, expected: service.set_source_monster_count(*args, value, expected=expected)
            ) if can_write else None,
            is_current=lambda: self._source_objective_is_current(action_id),
        )

    def _add_source_dungeon(
        self, layout: QVBoxLayout, runs: list[dict[str, Any]], action_id: str,
    ) -> None:
        dungeon_id = source_dungeon_target(runs)
        if dungeon_id is None:
            return
        character = self.character_key
        service = self.service
        stage = self._source_stage_id
        progress = getattr(service, "achievement_progress", None)
        can_read = is_character_key(character) and callable(getattr(progress, "is_achievement_completed", None))
        can_write = (
            can_read and callable(getattr(service, "set_source_dungeon_achievement", None))
            and self._can_edit_source_objectives()
            and self._source_objective_is_current(action_id)
        )
        _source_dungeon_checks(
            layout, dungeon_id, runs,
            completed=(lambda aid: progress.is_achievement_completed(character, aid)) if can_read else None,
            update=(
                lambda did, aid, checked: service.set_source_dungeon_achievement(
                    character, stage, action_id, did, aid, checked,
                )
            ) if can_write else None,
            is_current=lambda: self._source_objective_is_current(action_id),
        )

    def _add_source_checklist(
        self, layout: QVBoxLayout, label: QLabel, item: dict[str, Any], action_id: str,
    ) -> None:
        """Keep rich links separate from the player's ordinary checkbox."""
        service = self.service
        read = getattr(service, "source_checklist_checked", None)
        write = getattr(service, "set_source_checklist_checked", None)
        if not (callable(read) and callable(write) and self._can_edit_source_objectives()
                and self._source_objective_is_current(action_id)):
            # Unapproved routes and review pages remain readable, not playable.
            layout.addWidget(label)
            return
        args = (self.character_key, self._source_stage_id, action_id, item["id"])
        saved = read(*args)
        row = QFrame()
        row.setObjectName("GuideManualLineRow")
        controls = QHBoxLayout(row)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(GUIDE_READING_METRICS["row_spacing"])
        check = QCheckBox()
        check.setObjectName("GuideManualSourceChecklist")
        check.setAccessibleName(item["text"])
        check.setToolTip("Valider cette action pour ce personnage, sans valider la fiche.")
        check.setChecked(saved)

        def save(checked: bool) -> None:
            nonlocal saved
            # The service rechecks route authorization, hard gates and the
            # expected persisted value even if this widget is stale.
            try:
                current = self._source_objective_is_current(action_id)
                if current:
                    write(*args, checked, expected=saved)
                    current = self._source_objective_is_current(action_id)
                if current:
                    saved = read(*args)
                else:
                    _disable_stale_source_objective(check)
            except (ValueError, KeyError, TypeError):
                _disable_stale_source_objective(check)
            with QSignalBlocker(check):
                check.setChecked(saved)

        check.toggled.connect(save)
        controls.addWidget(check, 0, Qt.AlignTop)
        controls.addWidget(label, 1)
        layout.addWidget(row)

    def _add_source_rich_followups(
        self, target_layout: QVBoxLayout, blocks: list[dict[str, Any]], action_id: str,
        *, allow_objectives: bool,
    ) -> None:
        """Display actionable source blocks in order."""
        for block in blocks:
            kind = block["type"]
            if kind in {"paragraph", "heading"}:
                runs = block["runs"]
                label = QLabel()
                label.setObjectName(
                    "GuideManualSectionTitle" if kind == "heading"
                    else "GuideManualLine"
                )
                self._set_clickable_text(label, self._source_rich_markup(runs))
                label.setWordWrap(True)
                target_layout.addWidget(label)
                if allow_objectives:
                    self._add_source_dungeon(target_layout, runs, action_id)
            elif kind == "checklist_item":
                item = block["item"]
                if allow_objectives and self._add_source_monster(target_layout, item, action_id):
                    continue
                label = QLabel()
                label.setObjectName("GuideManualSourceChecklistText")
                runs = item.get("runs") or [{"text": item["text"], "role": "plain"}]
                self._set_clickable_text(label, self._source_rich_markup(runs))
                label.setWordWrap(True)
                if allow_objectives:
                    self._add_source_checklist(target_layout, label, item, action_id)
                    self._add_source_dungeon(target_layout, runs, action_id)
                else:
                    target_layout.addWidget(label)
            elif kind == "image":
                label = _GuideZoomableSourceImage()
                pix = QPixmap()
                if pix.loadFromData(image_bytes(block)):
                    label.set_source_pixmap(pix, str(block["alt"]))
                else:
                    label.setText("Image source non affichable : " + str(block["alt"]))
                target_layout.addWidget(label)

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
                        + self._source_rich_markup(source_rich[0]["runs"])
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
            target_layout = group_layout if adjacent else layout
            if isinstance(source_rich, list) and source_rich:
                action_id = str(row.get("source_action_id") or "")
                first_visible_is_text = source_rich[0]["type"] in {"paragraph", "heading"}
                allow_objectives = not review_only and section_key != "prepare"
                if allow_objectives:
                    self._source_objective_snapshots[action_id] = source_entries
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

    @staticmethod
    def _combat_key(target: dict[str, Any]) -> tuple[int, int]:
        return int(target["quest_id"]), int(target["objective_id"])

    def _cached_quest_for_combat(self, quest_id: int) -> Any:
        """Never compile a cold rich Quest while painting a Guide sheet.

        Canonical compact combat evidence and the authored Guide remain the
        first sources. Rich objective/solution fallback is permitted only when
        those details have already been hydrated by a Quest worker or an
        earlier user action. No background job is launched from Qt painting.
        """
        provider = getattr(self.service, "quest_provider", None)
        getter = getattr(provider, "get_quest", None)
        if not callable(getter):
            return None
        catalog = getattr(provider, "_catalog", None)
        if bool(getattr(catalog, "deferred_details", False)):
            cached = getattr(catalog, "is_detail_cached", None)
            if not callable(cached) or not bool(cached(int(quest_id))):
                return None
        try:
            return getter(int(quest_id))
        except (KeyError, LookupError, TypeError, ValueError):
            return None

    def _combat_evidence(self, target: dict[str, Any]) -> tuple[str, str]:
        key = self._combat_key(target)
        cached = self._combat_evidence_cache.get(key)
        if cached is not None:
            return cached

        position = ""
        objective_text = ""
        quest = self._cached_quest_for_combat(key[0])
        if quest is not None:
            for step in getattr(quest, "steps", ()) or ():
                for objective in getattr(step, "objectives", ()) or ():
                    try:
                        objective_id = int(getattr(objective, "id", 0) or 0)
                    except (TypeError, ValueError):
                        continue
                    if objective_id != key[1]:
                        continue
                    objective_text = str(getattr(objective, "text", "") or "").strip()
                    position = str(
                        getattr(objective, "map_label", "")
                        or getattr(objective, "position", "")
                        or ""
                    ).strip()
                    break
                if objective_text or position:
                    break

        evidence = (position, objective_text)
        self._combat_evidence_cache[key] = evidence
        return evidence

    def _combat_targets_for_row(
        self,
        row: dict[str, Any],
        section_key: str,
    ) -> list[dict[str, Any]]:
        row_text = str(row.get("text") or "")
        row_position = self._position_key(str(row.get("position") or ""))
        row_is_combat = self._is_combat_row(str(row.get("kind") or ""), row_text)
        unseen = [
            target
            for target in self._combat_targets
            if self._combat_key(target) not in self._rendered_combat_keys
        ]

        # The compact Guide evidence already contains the monster name and
        # objective ID. Match it before touching any deferred rich Quest.
        # _combat_evidence() can hydrate a cold 69 MiB source catalogue on
        # the Qt thread; doing that for every ordinary text row caused the
        # 19-second mid-route stall observed in the Windows Guide benchmark.
        direct = [
            target for target in unseen
            if self._combat_text_matches(row_text, target.get("monster"))
        ]
        if direct:
            return direct
        # Non-combat rows can never consume position/solution fallbacks;
        # avoid triggering even one rich Quest hydration for such rows.
        if not row_is_combat:
            return []

        same_position: list[dict[str, Any]] = []
        for target in unseen:
            target_position, objective_text = self._combat_evidence(target)
            if self._combat_text_matches(row_text, objective_text):
                direct.append(target)
                continue
            if (
                row_position
                and self._position_key(target_position) == row_position
            ):
                same_position.append(target)
        if direct:
            return direct

        solution_targets = self._solution_combat_targets_for_row(row)
        if solution_targets:
            return solution_targets

        if row_is_combat and len(same_position) == 1:
            return same_position

        # Last safe fallback: only one still-unrendered combat and the current
        # row itself is explicitly a combat row. Never dump unrelated combats
        # into a detached block at the end of the sheet.
        if row_is_combat and len(unseen) == 1:
            return unseen
        return []

    def _solution_combat_targets_for_row(
        self,
        row: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """Resolve source-solution combats against the exact route row."""
        row_text = str(row.get("text") or "")
        row_kind = str(row.get("kind") or "")
        row_is_combat = self._is_combat_row(row_kind, row_text)
        if not row_is_combat:
            return []

        row_position = self._position_key(str(row.get("position") or ""))
        candidates: list[tuple[dict[str, Any], str, str, str]] = []
        seen: set[tuple[int, int]] = set()
        for raw in self.card.get("manual_quest_ids", []) or []:
            try:
                quest_id = int(raw)
            except (TypeError, ValueError):
                continue
            quest = self._cached_quest_for_combat(quest_id)
            if quest is None:
                continue
            quest_name = str(getattr(quest, "name", "") or "").strip()
            local_objectives: dict[int, Any] = {}
            for quest_step in getattr(quest, "steps", ()) or ():
                for local in getattr(quest_step, "objectives", ()) or ():
                    objective_id = self._safe_positive_int(getattr(local, "id", None))
                    if objective_id is not None:
                        local_objectives[objective_id] = local

            try:
                solution_steps = quest_solution_steps(quest)
            except (AttributeError, TypeError, ValueError):
                continue
            for solution_step in solution_steps:
                for objective in getattr(solution_step, "objectives", ()) or ():
                    if not bool(getattr(objective, "combat", False)):
                        continue
                    objective_id = self._safe_positive_int(
                        getattr(objective, "objective_id", None)
                    )
                    if objective_id is None:
                        continue
                    key = (quest_id, objective_id)
                    if key in seen or key in self._rendered_combat_keys:
                        continue

                    local = local_objectives.get(objective_id)
                    local_text = str(
                        getattr(local, "text", "")
                        or getattr(objective, "text", "")
                        or ""
                    ).strip()
                    objective_text = str(getattr(objective, "text", "") or "").strip()
                    monster = str(
                        getattr(local, "image_label", "")
                        or objective_text
                        or local_text
                    ).strip()
                    quantity = (
                        self._combat_quantity(local, local_text)
                        if local is not None
                        else self._safe_positive_int(getattr(objective, "quantity", None)) or 1
                    )
                    objective_position = self._position_key(
                        str(getattr(objective, "position", "") or "")
                    )
                    target = {
                        "quest_id": quest_id,
                        "objective_id": objective_id,
                        "quest_name": quest_name,
                        "monster": monster,
                        "quantity": quantity,
                    }
                    seen.add(key)
                    candidates.append((target, objective_text, local_text, objective_position))

        direct = [
            target
            for target, objective_text, local_text, _position in candidates
            if self._combat_text_matches(
                row_text,
                target.get("monster"),
                objective_text,
                local_text,
            )
        ]
        if direct:
            return direct

        same_position = [
            target
            for target, _objective_text, _local_text, objective_position in candidates
            if row_position and objective_position == row_position
        ]
        if len(same_position) == 1:
            return same_position
        return []

    def _add_combat_target(
        self,
        layout: QVBoxLayout,
        target: dict[str, Any],
    ) -> None:
        key = self._combat_key(target)
        if key in self._rendered_combat_keys:
            return
        self._rendered_combat_keys.add(key)

        row = QFrame()
        row.setObjectName("GuideManualCombatInlineRow")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(16, 3, 6, 3)
        row_layout.setSpacing(6)

        quest_id, objective_id = key
        quantity = int(target["quantity"])
        monster = str(target["monster"])
        quest_name = str(target["quest_name"])
        # The source objective supplies the quantity and monster identity.
        # Keep the action legible: quest identity belongs in the tooltip.
        checkbox = QCheckBox(f"×{quantity} {monster}")
        checkbox.setObjectName("GuideManualCombatCheck")
        # Long monster names must not impose their unbounded sizeHint on the
        # complete route sheet. The full context remains available in the
        # tooltip while the row follows the viewport width.
        checkbox.setMinimumWidth(0)
        checkbox.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        progress = getattr(self.service, "quest_progress", None)
        checked = bool(
            progress is not None
            and callable(getattr(progress, "is_objective_completed", None))
            and progress.is_objective_completed(
                self.character_key,
                quest_id,
                objective_id,
            )
        )
        checkbox.setChecked(checked)
        checkbox.setProperty("state", "done" if checked else "todo")
        tooltip = f"×{quantity} {monster}"
        if quest_name:
            tooltip += f" — {quest_name}"
        checkbox.setToolTip(
            f"{tooltip}\nProgression partagée avec l’objectif de la fiche Quête."
        )
        checkbox.toggled.connect(
            lambda value, qid=quest_id, oid=objective_id, box=checkbox: self._combat_toggled(
                qid,
                oid,
                box,
                value,
            )
        )
        row_layout.addWidget(checkbox, 1)
        layout.addWidget(row)


class SharedGuideManualView(GuideUltimeManualView):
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
        self.filter_mode = "Tout"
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

        self.progress_details = QLabel()
        self.progress_details.setVisible(False)
        self.position_label = QLabel()
        self.position_label.setVisible(False)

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
                    label.setText(SharedGuideManualCard._source_rich_markup(
                        runs, local_entity_links=False,
                    ))
                    label.linkActivated.connect(_GuideContinuousSourcePage._open_source_link)
                    rows.append(label)
        return rows

    def _global_details_toggled(self, opened: bool) -> None:
        if opened:
            self._refresh_global_details()
            self._refresh_preparation_metric()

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

    def _refresh_global_details(self) -> None:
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
                self._show_reading_page(value - 1)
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

    def _participant_source_signature(self) -> tuple[object, ...]:
        from app.pages.quest_character_cache import quest_character_source_signature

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
            (character.key, character.label, getattr(character, "class_key", ""))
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
        characters = (tuple(self.participant_service.available_characters())
                      if characters is None else characters)
        self._last_participant_source_signature = (
            self._participant_source_signature() if source is None else source
        )
        self._last_participant_roster_signature = self._participant_roster_signature(characters)
        clear_unity_widget_layout(self.participants_layout, detach_widgets=False, hide_widgets=True)
        self._participant_buttons.clear()
        selected = set(self.selected_participant_keys())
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
        if not characters:
            empty = QLabel("Aucun personnage vérifié")
            empty.setObjectName("GuideParticipantsEmpty")
            self.participants_layout.addWidget(empty)
        self.participants_layout.addStretch(1)
        self._sync_compact_action_labels()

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

    _preparation_item_key = staticmethod(preparation_progress_item_key)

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
        from app.modules.encyclopedia.services.guide_source_preparation_rows import (
            global_source_material_rows,
        )
        service = self.service
        if expected_service is not None and service is not expected_service:
            return
        item_id, required = row.get("item_id"), row.get("quantity")
        if type(item_id) is not int or type(required) is not int or required <= 0:
            return
        current = next((
            item for item in global_source_material_rows(self.service.cards)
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
        from app.modules.encyclopedia.services.guide_source_preparation_rows import (
            global_source_material_rows, source_preparation_notes,
        )
        rows = (
            global_source_material_rows(self.service.cards)
            if source_rows is None else source_rows
        )
        selected_filter = getattr(self, "_active_preparation_filter", "Tout")
        notes = (
            source_preparation_notes(self.service.cards, source_rows=rows)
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
                item["name"], item["name"], item_id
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
        for source_index, runs in notes[:note_limit]:
            label = QLabel()
            label.setObjectName("GuidePreparationSourceContext")
            label.setTextFormat(Qt.RichText)
            label.setTextInteractionFlags(Qt.TextBrowserInteraction)
            label.setOpenExternalLinks(False)
            label.setWordWrap(True)
            label.setText(SharedGuideManualCard._source_rich_markup(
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
                heading.setText(SharedGuideManualCard._source_rich_markup(runs))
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
            label.setText(SharedGuideManualCard._source_rich_markup(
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
        _GuideContinuousSourcePage._open_source_link(href)

    def _render_imported_source_prerequisites(self) -> bool:
        """Compatibility entrypoint for all existing shared Guide callers."""
        return self._render_imported_source_blocks(prerequisites=True)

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

    def _participant_toggled(self, character_key: str, checked: bool) -> None:
        selected = list(self.selected_participant_keys())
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
        self._sync_order_combo()
        self._refresh_header()
        self._render_window()

    def go_active(self) -> None:
        index = self._actual_index_for_participants()
        if index is None:
            return
        self.active_index = index
        self._show_index(index)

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
        moved = self.view_index == previous and actual_index != previous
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
        if self._is_continuous_source_reading():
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
        self.reading_header.set_metric_available("summary", bool(total_cards))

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
        service = self.service
        # Ignore deferred signals from an old card after navigation.
        if index != self.view_index or index >= len(self.service.cards) or self.service.cards[index] is not card:
            return
        source_authorized = getattr(self.service, "can_write_progress", None)
        if callable(source_authorized) and (
            source_authorized() is not True or self.service is not service
            or index != self.view_index or index >= len(self.service.cards)
            or self.service.cards[index] is not card
        ):
            self._render_window()
            return
        if card.get("manual_review_only") is True:
            self._render_window()
            return
        self.service.reload_progress()
        stage_snapshot = getattr(service, "source_stage_write_snapshot", None)
        stage_current = getattr(service, "source_stage_write_snapshot_current", None)
        source_stage = None
        snapshot = None
        if callable(stage_snapshot) and callable(stage_current):
            source_stage = service.page_key(card, index)
            snapshot = stage_snapshot(source_stage)
        statuses = self._validation_status(card, index)
        if expected_keys is not None and tuple(row[0] for row in statuses) != expected_keys:
            self._render_window()
            return
        all_done = bool(statuses) and all(auto or manual for _, auto, manual, _ in statuses)
        blocked = any(blocked and not (auto or manual) for _, auto, manual, blocked in statuses)
        if not statuses:
            # A visible "Valider" must never silently write to the browsing
            # character. Open the explicit portrait selector on first click.
            self.participants_button.setChecked(True)
            self._render_window()
            return
        if blocked or checked == all_done:
            self._render_window()
            return
        # A mixed team click fills only incomplete manual states; undo removes
        # only manually checked states without erasing quest/success evidence.
        targets = (
            tuple(key for key, auto, manual, _ in statuses if not auto and not manual)
            if checked else tuple(key for key, _, manual, _ in statuses if manual)
        )
        batcher = getattr(getattr(self.service, "guide_progress", None), "set_manual_steps_for_characters", None)
        page_key = getattr(self.service, "page_key", None)
        if not targets or not callable(batcher) or not callable(page_key):
            self._render_window()
            return
        from app.modules.encyclopedia.services.guide_ultime_generated_service import GUIDE_ULTIME_PROGRESS_ID
        progress_id = str(getattr(self.service, "progress_id", None) or GUIDE_ULTIME_PROGRESS_ID)
        # The source gate evaluator can call external code. Recheck approval
        # and the explicit team after evaluation and immediately before CAS.
        if callable(source_authorized) and (
            source_authorized() is not True
            or self.service is not service
            or self._progress_participant_keys() != tuple(row[0] for row in statuses)
            or index != self.view_index or index >= len(self.service.cards)
            or self.service.cards[index] is not card
        ):
            self._render_window()
            return
        # A callback may change the gate contract without replacing the
        # visible card. Every team status must still refer to the same gates.
        if (card.get("manual_review_only") is True
                or (source_stage is not None and not stage_current(
                    source_stage, snapshot, require_gates=checked,
                ))):
            self._render_window()
            return
        try:
            batcher(
                targets, progress_id, page_key(card, index), checked,
                expected_completed={key: manual for key, _, manual, _ in statuses if key in targets},
            )
        except RuntimeError:
            # Another instance updated the same page after we read its state.
            # The compare-and-swap service rejects the entire stale batch.
            self.validation_host.setToolTip("Progression modifiée ailleurs ; l’état a été rechargé.")
        finally:
            self._follow_active_after_progress_change()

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
        viewport = self.scroll.viewport()
        width = max(240, viewport.width() - 60)
        font_width = max(5, self.fontMetrics().averageCharWidth())
        chars = max(24, width // font_width)
        bucket = max(24, int(chars // 8) * 8)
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

    def _show_index(self, index: int) -> None:
        # Keep source-identity lookup for Route progress, Quest links and
        # native callers. Only explicit reading pagination sets page override.
        if self._is_continuous_source_reading():
            self._source_page_override = None
        super()._show_index(index)

    def navigate_relative(self, delta: int) -> None:
        if self._is_continuous_source_reading():
            self._show_reading_page(self._source_current_page_number() + int(delta))
        else:
            super().navigate_relative(delta)

    def _source_resize_reflow(self) -> None:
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
        # The catalogue can build a reader before making it visible. Measure
        # the actual viewport after Qt lays it out, through the same timer.
        if hasattr(self, "_source_reflow_timer") and self.service.cards:
            card = self.service.cards[max(0, min(self.view_index, len(self.service.cards) - 1))]
            if card.get("manual_source") is True and "source_step_id" in card:
                self._source_reflow_timer.start(0)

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
        for number in self._reading_step_range(index):
            card = self.service.cards[number]
            active = number == index
            review_only = card.get("manual_review_only") is True
            if active and not review_only:
                self._add_manual_order_choice(card)
            widget = SharedGuideManualCard(
                self.service,
                self.character_key,
                card,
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
            if card.get("manual_source") is True and "source_step_id" in card:
                self._configure_imported_sheet_layout(widget, card)
            widget.questRequested.connect(self._open_quest_from_card)
            widget.entityRequested.connect(self._open_entity_from_card)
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
