"""Quest steps shared by every generated Guide."""
from __future__ import annotations

from typing import Any


def _quest_chain_steps(prefix: str, quest_ids: list[int]) -> list[dict[str, Any]]:
    steps = []
    previous: int | None = None
    for quest_id in quest_ids:
        steps.append(_quest_step(prefix, quest_id, previous))
        previous = quest_id
    return steps


def _quest_step(prefix: str, quest_id: int, previous_quest_id: int | None = None, optional: bool = False, notes: str = "") -> dict[str, Any]:
    prerequisites = [{"type": "quest", "entity_id": previous_quest_id}] if previous_quest_id is not None else []
    return {
        "id": f"{prefix}_quest_{quest_id}",
        "type": "quest",
        "entity_id": int(quest_id),
        "optional": bool(optional),
        "notes": notes,
        "prerequisites": prerequisites,
    }
