"""Ganymede world name -> game world keys, learnt from exact facts only.

A vote is cast when a quest_start action names a quest whose game start map has
exactly the step's coordinates. A world with one observed key is resolved; with
several it stays ambiguous and keeps every key, so nothing is chosen silently.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from typing import Any

from tools.ganymede_ids.game import GameData


def quest_id(action: Mapping[str, Any]) -> int | None:
    quest = action.get("quest")
    return quest.get("dofusdb_quest_id") if isinstance(quest, dict) else None


def learn_worlds(guides: Iterable[Mapping[str, Any]], game: GameData) -> dict[str, dict[str, Any]]:
    votes: dict[str, Counter[str]] = defaultdict(Counter)
    for guide in guides:
        for step in guide["steps"]:
            position = step.get("position")
            if not position:
                continue
            for action in step["actions"]:
                qid = quest_id(action)
                if action["type"] != "quest_start" or qid not in game.quests:
                    continue
                for map_id, _npc in game.quests[qid]:
                    fact = game.maps.get(map_id)
                    if fact and (fact.x, fact.y) == (position["x"], position["y"]):
                        votes[position["world"]][fact.world_key] += 1
    worlds = {}
    for world in sorted(votes):
        keys = dict(sorted(votes[world].items()))
        worlds[world] = ({"status": "resolved", "keys": keys} if len(keys) == 1
                         else {"status": "ambiguous", "keys": keys})
    return worlds


def world_status(world: str | None, worlds: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    if not world:
        return {"status": "unknown", "reason": "no_position_in_source"}
    row = worlds.get(world)
    if row is None:
        return {"status": "unknown", "reason": "world_not_observed_in_exact_matches"}
    if row["status"] == "resolved":
        return {"status": "resolved", "key": next(iter(row["keys"]))}
    return {"status": "ambiguous", "keys": sorted(row["keys"])}


def map_candidates(world: str | None, x: int, y: int, worlds: Mapping[str, Mapping[str, Any]],
                   game: GameData) -> tuple[int, ...]:
    """Every game map at exactly (x, y) under one of the world's observed keys."""
    row = worlds.get(world or "")
    if row is None:
        return ()
    found = {m for key in row["keys"] for m in game.coords.get((key, x, y), ())}
    return tuple(sorted(found))
