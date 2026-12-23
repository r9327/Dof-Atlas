"""Items and activities to prepare for a Quest or a Guide."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable
from app.core.item_artwork import (
    item_icon_path,
)
from app.core.numbers import optional_int as _safe_int
from app.modules.encyclopedia.models import (
    Guide,
    GuideActivity,
    GuideRequiredItem,
    GuideStep,
)
from app.quest_catalog import (
    QuestObjective,
    QuestRecord,
    QuestSolutionBlock,
    normalize_text,
    safe_int,
)
from app.modules.encyclopedia.services.guide_quest_text import _add_unique_line, _looks_technical, clean_text

ITEM_OBJECTIVE_TYPES = {2, 3, 17}


@dataclass(frozen=True, slots=True)
class DisplayItem:
    item_id: int | None
    name: str
    quantity: int | None = None
    image_path: str = ""
    consumed: bool = True
    preparable: bool = False


ACTIVITY_LABELS = {
    "quest": "Quêtes",
    "solo_fight": "Solo",
    "group_fight": "Groupe",
    "tactical_fight": "Combat tactique",
    "dungeon": "Donjon",
    "farm": "Farm",
    "boss": "Boss",
    "dreams": "Songes",
    "slab": "Dalle",
}


def guide_items(guide: Guide) -> tuple[DisplayItem, ...]:
    return _merge_items(
        item
        for part in guide.parts
        for item in (*part.required_items, *tuple(item for chapter in part.chapters for item in chapter.required_items), *tuple(item for chapter in part.chapters for series in chapter.series for item in series.required_items))
    )


def quest_items(
    guide: Guide,
    quest: QuestRecord,
) -> tuple[DisplayItem, ...]:
    guide_rows = _merge_items(item for item in _raw_required_items(guide) if item.quest_id == quest.id)
    objective_rows = quest_items_from_objectives(quest)
    return _merge_display_items([*guide_rows, *objective_rows])


def quest_items_from_objectives(quest: QuestRecord) -> tuple[DisplayItem, ...]:
    rows: list[DisplayItem] = []
    for step in quest.steps:
        for objective in step.objectives:
            if objective.item_id is None:
                continue
            if int(objective.type_id or 0) not in ITEM_OBJECTIVE_TYPES:
                continue
            if _is_alteration_objective(objective):
                continue
            rows.append(
                DisplayItem(
                    item_id=int(objective.item_id),
                    name=objective.image_label or clean_text(objective.text),
                    quantity=max(1, int(objective.item_quantity)) if int(objective.item_quantity or 0) > 0 else None,
                    image_path=objective.image_path or item_icon_path(objective.item_id),
                    consumed=True,
                    preparable=False,
                )
            )
    source_info = getattr(quest, "source_info", {}) or {}
    if isinstance(source_info, dict):
        for item in source_info.get("required_items", []) or []:
            if not isinstance(item, dict):
                continue
            name = clean_text(item.get("name", ""))
            if not name:
                continue
            rows.append(
                DisplayItem(
                    item_id=_safe_int(item.get("item_id")),
                    name=name,
                    quantity=_safe_int(item.get("quantity")),
                    image_path=str(item.get("image_path") or "") or item_icon_path(_safe_int(item.get("item_id"))),
                    consumed=bool(item.get("consumed")) if item.get("consumed") is not None else True,
                    preparable=bool(item.get("preparable")),
                )
            )
    return _merge_display_items(rows)


def guide_activities(guide: Guide) -> tuple[str, ...]:
    activities = [
        activity
        for part in guide.parts
        for activity in (
            *part.activities,
            *tuple(activity for chapter in part.chapters for activity in chapter.activities),
            *tuple(activity for chapter in part.chapters for series in chapter.series for activity in series.activities),
        )
    ]
    return activity_labels(activities)


def quest_activity_labels(
    guide: Guide | None,
    quest: QuestRecord,
    step: GuideStep | None = None,
) -> tuple[str, ...]:
    labels = list(_guide_activity_labels_for_quest(guide, quest, step))
    source_labels = _source_preparation_labels(quest)
    if source_labels:
        for label in source_labels:
            _add_unique_line(labels, label)
        return tuple(labels)

    block_labels = _solution_block_preparation_labels(quest)
    if block_labels:
        for label in block_labels:
            _add_unique_line(labels, label)
        return tuple(labels)

    for info in quest.info:
        clean = clean_text(info)
        if not clean or _looks_technical(clean) or normalize_text(clean).startswith("aucun_combat"):
            continue
        local_label = _local_preparation_label(clean)
        if local_label:
            _add_unique_line(labels, local_label)
    return tuple(labels)


def _guide_activity_labels_for_quest(
    guide: Guide | None,
    quest: QuestRecord,
    step: GuideStep | None = None,
) -> tuple[str, ...]:
    if guide is None:
        return ()
    activities = [
        activity
        for part in guide.parts
        for activity in (
            *part.activities,
            *tuple(activity for chapter in part.chapters for activity in chapter.activities),
            *tuple(activity for chapter in part.chapters for series in chapter.series for activity in series.activities),
        )
        if activity.quest_id == quest.id or (step is not None and activity.quest_id == step.entity_id)
    ]
    return activity_labels(activities)


def _source_preparation_labels(quest: QuestRecord) -> tuple[str, ...]:
    source_info = getattr(quest, "source_info", {}) or {}
    if not isinstance(source_info, dict):
        return ()
    labels: list[str] = []
    for value in source_info.get("preparation", []) or []:
        label = _normalize_preparation_label(str(value or ""))
        if label:
            _add_unique_line(labels, label)
    return tuple(labels)


def _solution_block_preparation_labels(quest: QuestRecord) -> tuple[str, ...]:
    group_count = 0
    solo_count = 0
    tactical_count = 0
    dungeon_count = 0
    farm_labels: list[str] = []
    for block in getattr(quest, "solution_blocks", ()) or ():
        if not isinstance(block, QuestSolutionBlock):
            continue
        content = clean_text(block.content)
        key = normalize_text(content)
        data = block.data if isinstance(block.data, dict) else {}
        is_fight = block.block_type == "combat" and str(data.get("interaction") or "") == "fight"
        if bool(data.get("dungeon")):
            dungeon_count += 1
        if bool(data.get("tactical")) or "combat_tactique" in key or "sorte_de_combat_tactique" in key:
            tactical_count += 1
        if is_fight:
            if bool(data.get("group")) or "plusieurs" in key or "realisable_en_groupe" in key:
                group_count += 1
            elif not bool(data.get("dungeon")):
                solo_count += 1
        if bool(data.get("farm")) or "drop" in key or "taux_de_drop" in key:
            label = _drop_preparation_label(content)
            if label:
                _add_unique_line(farm_labels, label)
    labels: list[str] = []
    if solo_count:
        _add_unique_line(labels, _count_label(solo_count, "combat solo", "combats solo"))
    if group_count:
        _add_unique_line(labels, _count_label(group_count, "combat en groupe", "combats en groupe"))
    if tactical_count:
        _add_unique_line(labels, _count_label(tactical_count, "combat tactique", "combats tactiques"))
    if dungeon_count:
        _add_unique_line(labels, _count_label(dungeon_count, "Donjon", "Donjons"))
    for label in farm_labels:
        _add_unique_line(labels, label)
    return tuple(labels)


def _local_preparation_label(text: str) -> str:
    key = normalize_text(text)
    count_match = re.search(r"\b(\d+)\s+objectif", text, re.IGNORECASE)
    count = safe_int(count_match.group(1)) if count_match else None
    if "donjon" in key:
        return _count_label(1, "Donjon", "Donjons")
    if "combat_de_groupe" in key or "quete_de_groupe" in key or "groupe" in key:
        return _count_label(count or 1, "combat en groupe", "combats en groupe")
    if "combat" in key:
        return _count_label(count or 1, "combat", "combats")
    return ""


def _normalize_preparation_label(value: str) -> str:
    text = clean_text(value).rstrip(".")
    if not text or _looks_technical(text):
        return ""
    dungeon_match = re.match(r"^(\d+)\s*x\s+Donjon\s+(.+)$", text, re.IGNORECASE)
    if dungeon_match:
        count = safe_int(dungeon_match.group(1)) or 1
        name = clean_text(dungeon_match.group(2)).rstrip(".")
        return f"{count} x Donjon : {name}" if name else _count_label(count, "Donjon", "Donjons")
    count_match = re.match(r"^(\d+)\s*x\s+combats?\b(.*)$", text, re.IGNORECASE)
    if count_match:
        count = safe_int(count_match.group(1)) or 1
        suffix = normalize_text(count_match.group(2))
        wave = " à vagues" if "vagues" in suffix else ""
        if "tactique" in suffix:
            return _count_label(count, f"combat{wave} tactique", f"combats{wave} tactiques")
        if "groupe" in suffix:
            return _count_label(count, f"combat{wave} en groupe", f"combats{wave} en groupe")
        if "seul" in suffix or "solo" in suffix:
            return _count_label(count, f"combat{wave} solo", f"combats{wave} solo")
        return _count_label(count, f"combat{wave}", f"combats{wave}")
    drop = _drop_preparation_label(text)
    return drop or text


def _drop_preparation_label(text: str) -> str:
    clean = clean_text(text).rstrip(".")
    key = normalize_text(clean)
    if "drop" not in key:
        return ""
    rate_match = re.search(r"(\d+)\s*%", clean)
    if "monstres" in key and "zone" in key:
        return f"Drop : combats de zone à {rate_match.group(1)}%" if rate_match else "Drop : combats de zone"
    return clean


def _count_label(count: int, singular: str, plural: str) -> str:
    count = max(1, int(count or 1))
    return f"{count} x {singular if count == 1 else plural}"


def activity_labels(activities: Iterable[GuideActivity]) -> tuple[str, ...]:
    labels: list[str] = []
    for activity in activities:
        label = ACTIVITY_LABELS.get(activity.activity_type)
        if label:
            _add_unique_line(labels, label)
    return tuple(labels)


def _raw_required_items(guide: Guide) -> tuple[GuideRequiredItem, ...]:
    return tuple(
        item
        for part in guide.parts
        for item in (
            *part.required_items,
            *tuple(item for chapter in part.chapters for item in chapter.required_items),
            *tuple(item for chapter in part.chapters for series in chapter.series for item in series.required_items),
        )
    )


def _merge_items(items: Iterable[GuideRequiredItem]) -> tuple[DisplayItem, ...]:
    return _merge_display_items(
        DisplayItem(
            item_id=item.item_id,
            name=item.name,
            quantity=max(1, int(item.quantity)) if int(item.quantity or 0) > 0 else None,
            image_path=item.image_path or item_icon_path(item.item_id),
            consumed=item.consumed,
            preparable=True,
        )
        for item in items
        if item.name or item.item_id is not None
    )


def _merge_display_items(items: Iterable[DisplayItem]) -> tuple[DisplayItem, ...]:
    merged: dict[tuple[str, str, bool, bool], DisplayItem] = {}
    for item in items:
        name = clean_text(item.name)
        if not name:
            continue
        key = (str(item.item_id or normalize_text(name)), name.casefold(), bool(item.consumed), bool(item.preparable))
        if key in merged:
            previous = merged[key]
            quantity = None
            if previous.quantity is not None and item.quantity is not None:
                quantity = max(1, previous.quantity) + max(1, item.quantity)
            merged[key] = DisplayItem(
                item_id=previous.item_id or item.item_id,
                name=previous.name,
                quantity=quantity,
                image_path=previous.image_path or item.image_path,
                consumed=previous.consumed,
                preparable=previous.preparable,
            )
        else:
            merged[key] = DisplayItem(
                item_id=item.item_id,
                name=name,
                quantity=max(1, item.quantity) if item.quantity is not None else None,
                image_path=item.image_path or item_icon_path(item.item_id),
                consumed=item.consumed,
                preparable=item.preparable,
            )
    return tuple(sorted(merged.values(), key=lambda item: normalize_text(item.name)))


def _is_alteration_objective(objective: QuestObjective) -> bool:
    text = normalize_text(f"{objective.image_label} {objective.text}")
    return "alteration" in text or "alterations" in text
