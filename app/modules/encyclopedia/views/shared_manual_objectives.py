"""Player controls of a source objective: checkbox, monster count, dungeon success."""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSpinBox,
    QVBoxLayout,
)

from app.core.character_identity import is_character_key
from app.core.text import normalize_key as normalize_text
from app.ui.components import (
    configure_unity_number_spinbox,
)
from app.ui.unity_skin import apply_unity_panel_shadow
from app.ui.unity_palette import (
    UNITY_GUIDE_READING_METRICS_PX as GUIDE_READING_METRICS,
    UNITY_SPACING_PX,
)
from app.modules.encyclopedia.providers.achievement_provider import dungeon_achievement_labels
from app.modules.encyclopedia.services.guide_source_reading_pages import (
    source_dungeon_target, source_monster_target,
)
from app.modules.encyclopedia.services.guide_source_rich_blocks import image_bytes
from app.modules.encyclopedia.views.shared_manual_card_text import (
    SourceTextCard, _GuideZoomableSourceImage, copy_source_link,
)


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


def _write_source_objective(is_current, write, *controls) -> bool:
    """Write one displayed objective, or lock its controls when it changed.

    The service refuses unauthorized writes by itself. This only covers the
    screen: a source action edited since the sheet was drawn, before the click
    or during the authorization callback, must not stay clickable.
    """
    try:
        if is_current():
            write()
            if is_current():
                return True
    except (ValueError, KeyError, TypeError):
        # The source objective disappeared during a callback.
        pass
    for control in controls:
        control.setEnabled(False)
        control.setToolTip("Objectif modifié : rouvrez la fiche pour actualiser les commandes.")
    return False


def _objective_check(name: str, text: str = "", *, accessible: str = "") -> QCheckBox:
    check = QCheckBox(text)
    check.setObjectName(name)
    if accessible:
        check.setAccessibleName(accessible)
    return check


def _always_current() -> bool:
    return True


def _source_monster_control(layout, item, *, read_count: Any = None, write_count: Any = None,
                            is_current=_always_current, markup: Any = None) -> bool:
    target = source_monster_target(item)
    if target is None:
        return False
    monster_id, required, monster = target
    row = QFrame()
    row.setObjectName("GuideManualCombatInlineRow")
    controls = QHBoxLayout(row)
    controls.setContentsMargins(0, 0, 0, 0)
    check = _objective_check("GuideManualCombatCheck", accessible=f"Valider {monster}")
    count = configure_unity_number_spinbox(
        QSpinBox(), minimum=0, maximum=required, value=0,
        object_name="GuideManualMonsterCount", suffix=f"/{required}", compact=True,
    )
    count.setKeyboardTracking(False)
    count.setAccessibleName(f"Nombre de {monster} vaincus")
    name_run = next(run for run in item["runs"] if run.get("entity_id") == monster_id
                    and run.get("role") in {"monster", "boss"})
    label = QLabel(markup([name_run]) if markup else SourceTextCard._source_rich_markup(
        [name_run], local_entity_links=False,
    ))
    label.setObjectName("GuideManualLine")
    label.setTextFormat(Qt.RichText)
    label.setTextInteractionFlags(Qt.TextBrowserInteraction)
    label.setOpenExternalLinks(False)
    label.linkActivated.connect(copy_source_link)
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
        if write_count is not None and _write_source_objective(
            is_current, lambda: write_count(amount, saved), check, count,
        ):
            saved = read_count()
        refresh()

    check.setEnabled(write_count is not None)
    count.setEnabled(write_count is not None)
    check.toggled.connect(lambda checked: save(required if checked else 0))
    count.valueChanged.connect(save)
    refresh()
    return True


def _source_dungeon_checks(
    layout, dungeon_id: int, runs: list[dict[str, Any]], *, completed: Any = None, update: Any = None,
    is_current=_always_current,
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
        check = _objective_check(
            "GuideManualDungeonAchievement",
            short if repeated[normalize_text(short)] == 1 else name,
        )
        if check.text() != name:
            check.setToolTip(name)
        check.setChecked(completed(achievement_id) if completed is not None else False)
        check.setEnabled(update is not None)
        if update is not None:
            def save(value, aid=achievement_id, box=check):
                _write_source_objective(is_current, lambda: update(dungeon_id, aid, value), box)
                with QSignalBlocker(box):
                    box.setChecked(completed(aid))
            check.toggled.connect(save)
        content.addWidget(check)


class SourceObjectivesCard(SourceTextCard):
    """Objectives of an authorized source sheet, saved per character."""

    # Set by the concrete reader when it builds its widgets.
    service: Any
    character_key: str
    _source_stage_id: Any
    _source_objective_snapshots: dict[str, tuple]
    source_rows: list[tuple[QVBoxLayout, int]]  # where each displayed source block was laid, in order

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
            markup=self.links.markup if self.links else None,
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
        read: Any = getattr(service, "source_checklist_checked", None)
        write: Any = getattr(service, "set_source_checklist_checked", None)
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
        check = _objective_check("GuideManualSourceChecklist", accessible=item["text"])
        check.setToolTip("Valider cette action pour ce personnage, sans valider la fiche.")
        check.setChecked(saved)

        def save(checked: bool) -> None:
            nonlocal saved
            if _write_source_objective(
                lambda: self._source_objective_is_current(action_id),
                lambda: write(*args, checked, expected=saved), check,
            ):
                saved = read(*args)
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
            self.source_rows.append((target_layout, target_layout.count()))
            kind = block["type"]
            if kind in {"paragraph", "heading"}:
                runs = block["runs"]
                label = QLabel()
                label.setObjectName(
                    "GuideManualSectionTitle" if kind == "heading"
                    else "GuideManualLine"
                )
                self._set_clickable_text(label, self._line_markup(runs))
                label.setWordWrap(True)
                target_layout.addWidget(label)
                if allow_objectives:
                    self._add_source_dungeon(target_layout, runs, action_id)
            elif kind == "checklist_item":
                item = block["item"]
                if allow_objectives and self._add_source_monster(target_layout, item, action_id):
                    rows = target_layout.itemAt(target_layout.count() - 1).widget().layout()  # one panel for them all
                    self.source_rows[-1] = (rows, rows.count() - 1)
                    continue
                label = QLabel()
                label.setObjectName("GuideManualSourceChecklistText")
                runs = item.get("runs") or [{"text": item["text"], "role": "plain"}]
                self._set_clickable_text(label, self._line_markup(runs))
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
