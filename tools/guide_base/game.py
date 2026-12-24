"""Pinned game facts for the unified base, on top of the ID-resolution index."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.doduda_rows import array_rows, keyed_rows, rows_by_id
from tools.ganymede_ids import game as ids_game
from tools.guide_base.criteria import requires

EXTRA = ("achievements", "achievement_objectives", "languages/fr")


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@dataclass
class BaseData:
    """Quest and achievement rows plus the exact French names used for matching.

    Names never leave memory: they only resolve the Atlas manual route, which
    cites quests by name.
    """

    ids: ids_game.GameData
    quests: dict[int, dict[str, Any]] = field(default_factory=dict)
    achievements: dict[int, dict[str, Any]] = field(default_factory=dict)
    quest_names: dict[str, list[int]] = field(default_factory=dict)
    achievement_names: dict[str, list[int]] = field(default_factory=dict)
    dungeon_names: dict[str, list[int]] = field(default_factory=dict)


def norm(name: str) -> str:
    return " ".join(str(name).split()).casefold()


def _names(rows: Mapping[int, Mapping[str, Any]], texts: Mapping[str, str]) -> dict[str, list[int]]:
    names: dict[str, list[int]] = defaultdict(list)
    for ident in sorted(rows):
        text = texts.get(str(rows[ident].get("nameId")), "")
        if text.strip():
            names[norm(text)].append(ident)
    return dict(names)


def build(ids: ids_game.GameData, rows: Mapping[str, Mapping[int, Mapping[str, Any]]],
          texts: Mapping[str, str]) -> BaseData:
    data = BaseData(ids=ids)
    for qid, r in rows["quests"].items():
        data.quests[qid] = {
            "level": {"min": _int(r.get("levelMin")), "max": _int(r.get("levelMax"))},
            "category": _int(r.get("categoryId")),
            "repeat": {"type": _int(r.get("repeatType")), "limit": _int(r.get("repeatLimit"))},
            "flags": sorted(k for k, key in (("dungeon", "isDungeonQuest"), ("party", "isPartyQuest"),
                                             ("event", "isEvent")) if _int(r.get(key))),
            "requires": requires(str(r.get("startCriterion") or "")),
        }
    objectives = rows["achievement_objectives"]
    for aid, r in rows["achievements"].items():
        data.achievements[aid] = {
            "level": _int(r.get("level")), "category": _int(r.get("categoryId")),
            "points": _int(r.get("points")),
            "objectives": [{"id": oid, "requires": requires(str(objectives[oid].get("criterion") or ""))}
                           for oid in (_int(v) for v in array_rows(r.get("objectiveIds")))
                           if oid in objectives],
        }
    data.quest_names = _names(rows["quests"], texts)
    data.achievement_names = _names(rows["achievements"], texts)
    data.dungeon_names = _names(rows["dungeons"], texts)
    return data


def load(source: Path = ids_game.DEFAULT_SOURCE,
         reader: Callable[..., tuple[str, dict[str, Any], dict[str, str]]] = ids_game.read_verified,
         ) -> BaseData:
    ids = ids_game.load(source, reader)
    _, payloads, digests = reader(source, ("quests", "dungeons", *EXTRA))
    ids.file_sha256.update(digests)
    rows = {name: rows_by_id(payloads[name]) or keyed_rows(payloads[name])
            for name in ("quests", "dungeons", "achievements", "achievement_objectives")}
    texts = payloads["languages/fr"].get("entries", {})
    return build(ids, rows, texts)
