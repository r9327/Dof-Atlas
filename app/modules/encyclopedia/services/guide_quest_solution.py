"""Solution steps, blocks and trackable objectives of a Quest."""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Iterable
from app.quest_catalog import (
    QuestObjective,
    QuestRecord,
    QuestSolutionBlock,
    normalize_text,
)
from app.modules.encyclopedia.services.guide_quest_text import (
    _canonical_source_coordinate,
    _looks_like_stat_table_row,
    _looks_technical,
    clean_text,
    documentary_instruction_text,
    meaningful_quest_instruction,
)

COMBAT_OBJECTIVE_TYPES = {6, 7}
DISCOVER_MAP_RE = re.compile(r"^Découvrir la carte\s*:\s*\d+", re.IGNORECASE)
ARTIFICIAL_STEP_TITLE_RE = re.compile(r"^(?:É|E)tape\s+\d+$", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class SolutionObjective:
    text: str
    objective_id: int | None = None
    image_path: str = ""
    item_id: int | None = None
    quantity: int = 0
    combat: bool = False
    position: str = ""


@dataclass(frozen=True, slots=True)
class SolutionStep:
    title: str
    description: str
    objectives: tuple[SolutionObjective, ...] = ()


@dataclass(frozen=True, slots=True)
class DisplaySolutionBlock:
    block_type: str
    content: str = ""
    position: str = ""
    image_path: str = ""
    caption: str = ""
    data: dict[str, object] = field(default_factory=dict)


def quest_solution_steps(
    quest: QuestRecord, *, prefer_source: bool = True,
) -> tuple[SolutionStep, ...]:
    rows: list[SolutionStep] = []
    source_steps = getattr(quest, "source_solution_steps", None) if prefer_source else None
    source_to_local = _verified_source_objective_ids(quest) if source_steps else {}
    for step in source_steps or quest.steps:
        projected_rows = [
            (raw_objective, projected)
            for raw_objective in step.objectives
            if (projected := solution_objective(raw_objective)) is not None
        ]
        objectives = tuple(
            replace(projected, objective_id=source_to_local.get(id(raw_objective)))
            if source_steps else projected
            for raw_objective, projected in projected_rows
        )
        # Fallback steps follow the same documentary visibility contract as
        # explicit blocks; raw protocol criteria and mini-map placeholders
        # must not appear as false instructions in the reader or source audit.
        description = documentary_instruction_text(step.description)
        if not description and not objectives and not step.name:
            continue
        title = clean_text(step.name)
        if ARTIFICIAL_STEP_TITLE_RE.match(title):
            title = ""
        rows.append(
            SolutionStep(
                title=title,
                description=description,
                objectives=objectives,
            )
        )
    return tuple(rows)


def quest_blocks_have_instructions(blocks: Iterable[DisplaySolutionBlock]) -> bool:
    """A heading, illustration or bare waypoint is not an instruction."""
    return any(
        meaningful_quest_instruction(block.content)
        and block.block_type not in {"image", "heading", "title", "subtitle", "section_heading"}
        for block in blocks
    )


def quest_fallback_instruction_steps(quest: QuestRecord) -> tuple[SolutionStep, ...]:
    """Reuse real local objectives; skip title-only and empty placeholders."""
    def meaningful(steps: Iterable[SolutionStep]) -> tuple[SolutionStep, ...]:
        return tuple(
            step for step in steps
            if meaningful_quest_instruction(step.description)
            or any(meaningful_quest_instruction(objective.text) for objective in step.objectives)
        )

    steps = meaningful(quest_solution_steps(quest))
    if not steps and getattr(quest, "source_solution_steps", None):
        # An imported array containing only placeholders must not hide the
        # actual native game objectives. Their IDs and text remain canonical.
        return meaningful(quest_solution_steps(quest, prefer_source=False))
    return steps


def quest_solution_blocks(quest: QuestRecord) -> tuple[DisplaySolutionBlock, ...]:
    blocks = getattr(quest, "solution_blocks", None) or []
    rows: list[DisplaySolutionBlock] = []
    for block in blocks:
        if not isinstance(block, QuestSolutionBlock):
            continue
        content = documentary_instruction_text(block.content)
        if block.block_type == "heading" and _is_artificial_step_title(content):
            continue
        image_path = str(block.image_path or "")
        # A documentary block may carry a real map coordinate separately
        # from its text. Normalize it before the UI ever offers /travel.
        position = _canonical_source_coordinate(block.position)
        textual = block.block_type not in {
            "image", "heading", "title", "subtitle", "section_heading",
        }
        if not content and not image_path and not (position and textual):
            continue
        rows.append(
            DisplaySolutionBlock(
                block_type=str(block.block_type or "text"),
                content=content,
                position=position,
                image_path=image_path,
                caption=clean_text(block.caption),
                data=dict(block.data or {}),
            )
        )
    return tuple(rows)


def _is_artificial_step_title(text: str) -> bool:
    key = normalize_text(str(text or "").rstrip(" :"))
    return bool(re.fullmatch(r"e?tape_\d+", key))


def trackable_quest_objective_ids(quest: QuestRecord) -> tuple[int, ...]:
    """Collect real documentary objectives once for view and progress services."""
    ids: list[int] = []
    seen: set[int] = set()
    for quest_step in quest.steps:
        for raw_objective in quest_step.objectives:
            objective = solution_objective(raw_objective)
            if objective is None or objective.objective_id is None:
                continue
            objective_id = int(objective.objective_id)
            if objective_id not in seen:
                seen.add(objective_id)
                ids.append(objective_id)
    return tuple(ids)


def _local_trackable_objective_ids(quest: QuestRecord) -> tuple[int, ...]:
    """Compatibility alias for established source-objective matching."""
    return trackable_quest_objective_ids(quest)


def _verified_source_objective_ids(quest: QuestRecord) -> dict[int, int]:
    """Map only uniquely matching source instructions to local progress IDs.

    Enriched walkthroughs are documentary, not a guaranteed one-to-one copy
    of gameplay objectives. Positional matching can silently check the wrong
    quest objective when the source inserts, omits or reorders an instruction.
    Unmatched and ambiguous rows deliberately remain read-only.
    """

    trackable = frozenset(_local_trackable_objective_ids(quest))
    if not trackable:
        return {}
    local = [
        objective
        for step in quest.steps
        for objective in step.objectives
        if objective.id in trackable
    ]
    source = [
        objective
        for step in quest.source_solution_steps
        for objective in step.objectives
        if solution_objective(objective) is not None
    ]

    def matches(left: QuestObjective, right: QuestObjective) -> bool:
        left_text = normalize_text(documentary_instruction_text(left.text))
        right_text = normalize_text(documentary_instruction_text(right.text))
        if not left_text or left_text != right_text:
            return False
        left_combat = left.is_combat or left.type_id in COMBAT_OBJECTIVE_TYPES
        right_combat = right.is_combat or right.type_id in COMBAT_OBJECTIVE_TYPES
        if bool(left_combat) != bool(right_combat):
            return False
        if (
            left.item_id is not None and right.item_id is not None
            and left.item_id != right.item_id
        ):
            # The same instruction can refer to different inventory items.
            # Conflicting verified item IDs must never share completion state.
            return False
        left_pos = _canonical_source_coordinate(left.map_label)
        right_pos = _canonical_source_coordinate(right.map_label)
        # A verified mismatch is evidence against identity, not permission
        # to attach a different local objective's completion state.
        return not (left_pos and right_pos and left_pos != right_pos)

    tentative: dict[int, int] = {}
    for source_objective in source:
        candidates = [
            objective.id for objective in local
            if matches(source_objective, objective)
        ]
        if len(candidates) == 1:
            tentative[id(source_objective)] = candidates[0]

    usage: dict[int, int] = {}
    for objective_id in tentative.values():
        usage[objective_id] = usage.get(objective_id, 0) + 1
    return {
        source_id: objective_id
        for source_id, objective_id in tentative.items()
        if usage[objective_id] == 1
    }


def solution_objective(objective: QuestObjective) -> SolutionObjective | None:
    text = documentary_instruction_text(objective.text)
    if not text:
        return None
    if _looks_like_stat_table_row(text):
        return None
    position = _canonical_source_coordinate(objective.map_label)
    if DISCOVER_MAP_RE.match(text):
        # Doduda can supply the documentary "Découvrir la carte : <id>"
        # without usable coordinates. Keep the real objective text, but
        # provide no copyable travel target until a valid map is known.
        # Dropping the row also loses a real progression objective.
        text = f"Rendez-vous en {position}." if position else text
    elif objective.type_id in COMBAT_OBJECTIVE_TYPES and objective.image_label:
        text = f"Lancez le combat contre {objective.image_label}"
        if position:
            text = f"{text} en {position}"
        text += "."
    if not text or _looks_technical(text):
        return None
    return SolutionObjective(
        text=text,
        objective_id=objective.id,
        image_path=objective.image_path,
        item_id=objective.item_id,
        quantity=max(0, int(objective.item_quantity or 0)),
        combat=objective.is_combat,
        position=position,
    )
