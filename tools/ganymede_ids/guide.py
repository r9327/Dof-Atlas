"""Resolve one extracted guide; gather the shared facts it relies on."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping
from typing import Any

from tools.ganymede_guides.extract import fingerprint
from tools.ganymede_ids.game import GameData
from tools.ganymede_ids.resolve import next_place, resolve_action
from tools.ganymede_ids.worlds import map_candidates, world_status

FORMAT = "atlas.ganymede_resolved/v1"
FIELDS = ("quest", "objective", "npc", "map")


def resolve_steps(doc: Mapping[str, Any], game: GameData,
                  worlds: Mapping[str, Mapping[str, Any]]) -> list[dict[str, Any]]:
    steps = []
    for step in doc["steps"]:
        position = step.get("position")
        world = position["world"] if position else None
        here = (int(position["x"]), int(position["y"])) if position else None
        actions = []
        reason = "place_unknown_after_relative_move" if position else "no_position_in_source"
        for action in step["actions"]:
            actions.append(resolve_action(world, here, action, game, worlds, reason))
            moved = next_place(here, action)
            if moved != here and moved is None:
                reason = "place_unknown_after_relative_move"
            here = moved
        steps.append({"step": step["step"], "stable_id": step["stable_id"],
                      "world": world_status(world, worlds), "actions": actions})
    return steps


def _statuses(steps: list[dict[str, Any]]) -> Iterator[tuple[str, str, str, dict[str, Any]]]:
    """(field, status, action reference, row) for every resolvable value."""
    for step in steps:
        for action in step["actions"]:
            where = f"{step['stable_id']}.{action['n']}"
            for name in FIELDS:
                if name in action:
                    yield name, action[name]["status"], where, action[name]
            for ref in action.get("refs", []):
                if ref["status"] != "not_a_game_entity":
                    yield f"ref:{ref['kind']}", ref["status"], where, ref


def contradictions(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    found = []
    for step in steps:
        for action in step["actions"]:
            where = f"{step['stable_id']}.{action['n']}"
            if "contradiction" in action:
                found.append({"at": where, **action["contradiction"]})
            for ref in action.get("refs", []):
                if "contradiction" in ref:
                    found.append({"at": where, "ref": f"{ref['kind']}:{ref['id']}",
                                  **ref["contradiction"]})
    return found


def coverage(steps: list[dict[str, Any]]) -> dict[str, Any]:
    by_field: dict[str, Counter[str]] = defaultdict(Counter)
    unresolved: dict[str, list[str]] = defaultdict(list)
    for name, status, where, row in _statuses(steps):
        by_field[name][status] += 1
        if status != "resolved":
            unresolved[f"{name}:{status}:{row.get('reason', 'candidates')}"].append(where)
    worlds = Counter(s["world"]["status"] for s in steps)
    return {"by_field": {k: dict(sorted(v.items())) for k, v in sorted(by_field.items())},
            "steps_by_world_status": dict(sorted(worlds.items())),
            "contradictions": contradictions(steps),
            "unresolved": {k: v for k, v in sorted(unresolved.items())}}


def build_resolved(doc: Mapping[str, Any], game: GameData,
                   worlds: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    steps = resolve_steps(doc, game, worlds)
    guide_id = doc["source"]["guide_id"]
    return {"schema_version": 1, "format": FORMAT,
            "source": {"guide_id": guide_id, "extracted_fingerprint": doc["coverage"]["fingerprint"],
                       "game_release": game.release},
            "coverage": coverage(steps), "fingerprint": fingerprint(guide_id, steps),
            "steps": steps}


def used_facts(resolved: list[dict[str, Any]], game: GameData,
               worlds: Mapping[str, Mapping[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Map candidates per coordinate key, and the game facts of every entity used."""
    keys: set[str] = set()
    used: dict[str, set[int]] = defaultdict(set)
    for doc in resolved:
        for step in doc["steps"]:
            for action in step["actions"]:
                if "coords_key" in action["map"]:
                    keys.add(action["map"]["coords_key"])
                for ref in action.get("refs", []):
                    if ref["status"] == "resolved":
                        used[ref["kind"]].add(ref["id"])
    coords = {}
    for key in sorted(keys):
        world, _, xy = key.rpartition(":")
        x, y = (int(v) for v in xy.split(","))
        coords[key] = list(map_candidates(world, x, y, worlds, game))
    entities = {
        "monster": {str(m): ({"zones": list(game.monsters[m])} if game.monsters[m]
                             else {"zones": [], "gap": "no_zone_in_game_data"})
                    for m in sorted(used["monster"])},
        "dungeon": {str(d): game.dungeons[d] for d in sorted(used["dungeon"])},
        "item": {str(i): {"drop_monsters": list(game.items[i]),
                          "craft_jobs": list(game.recipes.get(i, ())),
                          "purchase": {"status": "unknown",
                                       "reason": "no_shop_data_in_pinned_sources"}}
                 for i in sorted(used["item"])},
    }
    return coords, entities
