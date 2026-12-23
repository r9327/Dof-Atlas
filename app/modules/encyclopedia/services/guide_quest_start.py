"""Where and how a Quest starts."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from app.core.map_coordinates import (
    quest_launch_instruction,
    quest_launch_position_evidence,
    travel_command_from_position,
)
from app.modules.encyclopedia.models import (
    Guide,
)
from app.modules.encyclopedia.services.guide_progress_wording import guide_progress_noun
from app.quest_catalog import (
    QuestRecord,
    normalize_text,
    resolve_local_asset_path,
)
from app.modules.encyclopedia.services.guide_quest_text import (
    _canonical_source_coordinate,
    _positive_level,
    clean_text,
)

NPC_OBJECTIVE_TYPES = {1, 9, 10}


@dataclass(frozen=True, slots=True)
class QuestStartInfo:
    level: str = ""
    npc: str = ""
    position: str = ""
    zone: str = ""
    map_image_path: str = ""
    map_image_paths: tuple[str, ...] = ()
    declared_launch_position: str = ""
    declared_launch_npc: str = ""
    launch_status: str = "NO_DECLARED_START"
    launch_instruction: str = ""


def quest_level_text(quest: QuestRecord) -> str:
    minimum = _positive_level(quest.level_min)
    if minimum is not None:
        return f"Niveau minimum : {minimum}"
    return ""


def guide_step_count_text(guide: Guide) -> str:
    total = sum(1 for step in guide.required_steps if step.counts_for_completion)
    return f"{total} {guide_progress_noun(guide, total)}" if total else ""


def _documented_quest_position(quest: QuestRecord) -> str:
    """First explicit imported walkthrough coordinate, never inferred prose.

    This is an objective/solution waypoint, NOT a verified quest launch map.
    The reader labels it accordingly when no independent launch source exists.
    """
    for step in getattr(quest, "source_solution_steps", ()) or ():
        for objective in getattr(step, "objectives", ()) or ():
            position = _canonical_source_coordinate(
                getattr(objective, "map_label", ""),
            )
            if position:
                return position
    for block in getattr(quest, "solution_blocks", ()) or ():
        position = _canonical_source_coordinate(
            getattr(block, "position", ""),
        )
        if position:
            return position
    return ""


def quest_start_info(
    quest: QuestRecord, *, include_map_images: bool = True,
) -> QuestStartInfo:
    source_info = getattr(quest, "source_info", {}) or {}
    source_meta = source_info.get("source_meta") if isinstance(source_info, dict) else {}
    source_meta = source_meta if isinstance(source_meta, dict) else {}

    npc = clean_text(source_meta.get("startNpc"))
    # Normalize local source coordinates once: Guide copy links and /travel
    # expect [x,y], regardless of whitespace or zero-padding in the source.
    # A placeholder must not suppress a valid second source or objective hint.
    position, start_status, _declarations = quest_launch_position_evidence(source_info)
    launch_instruction = quest_launch_instruction(source_info)
    declared_launch_position = (
        position if start_status in {"NATIVE_START_DECLARED", "LOCAL_START_DECLARED"} else ""
    )
    declared_launch_npc = npc
    source_zone = clean_text(source_meta.get("zone"))
    zone = next(
        (value for value in quest.zones if source_zone and normalize_text(source_zone) in normalize_text(value)),
        source_zone or (quest.zones[0] if quest.zones else ""),
    )
    # Route generation needs only NPC, position and zone; avoid thousands of
    # filesystem image existence checks that never affect the GPS itinerary.
    map_image_paths = (
        _explicit_start_map_paths(source_meta)
        if include_map_images and start_status != "DOCUMENTED_START"
        else ()
    )
    map_image_path = map_image_paths[0] if map_image_paths else ""
    for step in quest.steps:
        for objective in step.objectives:
            if not position and objective.map_label:
                # Imported objective hints are not proven launch positions.
                # Normalize them before rendering a copyable coordinate.
                position = _canonical_source_coordinate(objective.map_label)
            if not zone and objective.zone:
                zone = objective.zone
            if not npc and objective.type_id in NPC_OBJECTIVE_TYPES and objective.image_label:
                npc = objective.image_label
            if position and zone and npc:
                break
        if position and zone and npc:
            break
    if not position:
        # The visible Quest sheet previously omitted perfectly valid GPS
        # metadata from source walkthrough objectives/blocks. Display the
        # first such waypoint as unconfirmed objective, not false start.
        position = _documented_quest_position(quest)
    return QuestStartInfo(
        level=quest_level_text(quest),
        npc=npc,
        position=position,
        zone=zone,
        map_image_path=map_image_path,
        map_image_paths=map_image_paths,
        declared_launch_position=declared_launch_position,
        declared_launch_npc=declared_launch_npc,
        launch_status=start_status,
        launch_instruction=launch_instruction,
    )


def _explicit_start_map_paths(source_meta: dict[str, object]) -> tuple[str, ...]:
    raw_paths = source_meta.get("startMapImages")
    candidates = list(raw_paths) if isinstance(raw_paths, list) else []
    if source_meta.get("startMapImage"):
        candidates.insert(0, source_meta["startMapImage"])
    paths: list[str] = []
    for value in candidates:
        candidate = resolve_local_asset_path(value)
        if candidate and Path(candidate).is_file() and candidate not in paths:
            paths.append(candidate)
    return tuple(paths)


def first_position_from_quest(
    quest: QuestRecord, *, start_info: QuestStartInfo | None = None,
) -> str:
    # Guide routing needs coordinates, not start-map artwork: avoid probing
    # image files for every candidate Quest when choosing its first waypoint.
    info = start_info if start_info is not None else quest_start_info(
        quest, include_map_images=False,
    )
    position = _canonical_source_coordinate(info.position)
    if position:
        return position
    for step in quest.steps:
        for objective in step.objectives:
            position = _canonical_source_coordinate(objective.map_label)
            if position:
                return position
    # Keep the Guide route and the Quest sheet on the exact same explicit
    # imported coordinate, even when callers supply an older start_info.
    return _documented_quest_position(quest)


def travel_command(position: str) -> str:
    return travel_command_from_position(position) or ""
