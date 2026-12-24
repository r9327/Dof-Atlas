"""Occurrences of game entities in the three guide sources.

Each occurrence keeps where it comes from (source, guide, position) and an
integer ``seq`` that orders it inside its guide, for order checks. Nothing is
copied from the sources but IDs, positions and the Atlas step's own declared
prerequisites.
"""
from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tools.guide_base.game import BaseData, norm

ROLES = {"quest_start": "start", "quest_end": "end"}
SKIPPED_ATLAS = {"catalog.json", "manifest.json"}


@dataclass(frozen=True)
class Occurrence:
    entity: str  # quest | achievement | dungeon
    id: int
    source: str  # ganymede | atlas | manual
    guide: str
    at: str
    seq: int
    role: str
    declared: tuple[int, ...] = ()  # Atlas step prerequisites (quest IDs)

    def ref(self) -> dict[str, Any]:
        row: dict[str, Any] = {"source": self.source, "guide": self.guide, "at": self.at,
                               "role": self.role}
        if self.declared:
            row["declared_prerequisites"] = list(self.declared)
        return row


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def ganymede(directory: Path) -> Iterator[Occurrence]:
    """Quest starts, ends and resolved objectives of the resolved guides."""
    for path in sorted(directory.glob("[0-9]*.json"), key=lambda p: int(p.stem)):
        doc = _json(path)
        guide = str(doc["source"]["guide_id"])
        for step in doc["steps"]:
            for action in step["actions"]:
                quest = action.get("quest") or {}
                if quest.get("status") != "resolved":
                    continue
                role = ROLES.get(action["type"])
                objective = action.get("objective") or {}
                if role is None and objective.get("status") == "resolved":
                    # One visit can hold several objectives ("ids").
                    role = "objective:" + "+".join(str(i) for i in objective.get("ids") or [objective["id"]])
                if role:
                    yield Occurrence("quest", quest["id"], "ganymede", guide,
                                     f"{step['stable_id']}.{action['n']}",
                                     step["step"] * 1000 + action["n"], role)


def atlas(directory: Path) -> Iterator[Occurrence]:
    """Quest steps of the Atlas guides, with the prerequisites they declare."""
    for path in sorted(directory.glob("*.json")):
        if path.name in SKIPPED_ATLAS or path.name.startswith("ganymede_"):
            continue
        doc = _json(path)
        seq = 0
        for section in doc.get("sections", []):
            for step in section.get("steps", []):
                seq += 1
                if step.get("type") != "quest" or not isinstance(step.get("entity_id"), int):
                    continue
                declared = tuple(sorted({int(p["entity_id"]) for p in step.get("prerequisites") or []
                                         if p.get("type") == "quest" and isinstance(p.get("entity_id"), int)}))
                yield Occurrence("quest", step["entity_id"], "atlas", str(doc["id"]), str(step["id"]),
                                 seq, str(step.get("relation") or "step"), declared)


MANUAL_FIELDS = (("quests", "quest"), ("successes", "achievement"))


def _manual_names(stage: dict[str, Any]) -> Iterator[tuple[str, str]]:
    for key, entity in MANUAL_FIELDS:
        for name in stage.get(key) or []:
            if isinstance(name, str):
                yield entity, name
    dungeons = list(stage.get("dungeons") or [])
    if isinstance(stage.get("dungeon"), dict):
        dungeons.insert(0, stage["dungeon"])
    for row in dungeons:
        if isinstance(row, dict) and isinstance(row.get("name"), str):
            yield "dungeon", row["name"]


def manual(chapters: list[tuple[str, dict[str, Any]]], base: BaseData,
           ) -> tuple[list[Occurrence], list[dict[str, Any]]]:
    """Resolve the manual route's names by exact game name.

    A name matching no game entity or several is returned as unresolved with
    its candidates: it is never matched approximately.
    """
    tables = {"quest": base.quest_names, "achievement": base.achievement_names,
              "dungeon": base.dungeon_names}
    found: list[Occurrence] = []
    unresolved: list[dict[str, Any]] = []
    for order, (chapter, resolved) in enumerate(chapters):
        for index, stage in enumerate(resolved.get("stages", [])):
            for entity, name in _manual_names(stage):
                ids = tables[entity].get(norm(name), [])
                at = str(stage.get("id"))
                if len(ids) == 1:
                    found.append(Occurrence(entity, ids[0], "manual", chapter, at,
                                            order * 1000 + index, "stage"))
                else:
                    unresolved.append({"entity": entity, "chapter": chapter, "stage": at,
                                       "name": name, "candidates": ids,
                                       "reason": "several_game_names" if ids else "no_game_name"})
    return found, unresolved
