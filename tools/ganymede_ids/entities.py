"""NPC, map, quantity and reference statuses, read from pinned game data only.

* NPC: from the resolved quest's start position or objectives (never from map
  proximity). Only talk-type actions carry an NPC role.
* Map: the world-map cell named by Ganymède's world and coordinates; resolved
  only when exactly one outdoor map of that world sits on the cell.
* Quantity: from the resolved quest's objectives naming the same item/monster.
"""
from __future__ import annotations

from typing import Any

from collections import defaultdict

from tools.ganymede_ids.game_data import GameData, Objective, normalize_name

NPC_ROLE_TYPES = {"npc_talk", "quest_start", "quest_end", "deliver"}
# Ganymède world names that are not themselves a game area/super-area name.
# Declared, not inferred: "Douze" is Ganymède's short name for this super-area.
WORLD_ALIASES = {"douze": "monde des douze"}
REF_TABLES = {"item": "items", "monster": "monsters", "dungeon": "dungeons", "quest": "quest_names"}
INDOOR_WORLD_MAP = -1


MAX_LISTED_CANDIDATES = 20


def _candidates(values: list[int]) -> dict[str, Any]:
    shown = sorted(set(values))
    out: dict[str, Any] = {"status": "ambiguous", "candidates": shown[:MAX_LISTED_CANDIDATES]}
    if len(shown) > MAX_LISTED_CANDIDATES:
        out["candidate_count"] = len(shown)
    return out


def _objective_basis(objective: Objective) -> str:
    return (f"quest:{objective.quest_id}/step:{objective.step_id}/"
            f"objective:{objective.id}(type {objective.type_id})")


def _resolved_npc(game: GameData, npc: int, basis: str) -> dict[str, Any]:
    return {"status": "resolved", "id": npc, "label": game.npc_names.get(npc, ""), "basis": basis}


def _one_npc(game: GameData, objectives: list[Objective], step_map: int | None,
             basis: str | None = None) -> dict[str, Any] | None:
    """One NPC among the objectives; if several, the only one whose objective
    is set on the step's own (uniquely resolved) map ID. Exact IDs only."""
    npcs = sorted({o.npc for o in objectives if o.npc})
    if not npcs:
        return None
    if len(npcs) == 1:
        first = next(o for o in objectives if o.npc == npcs[0])
        return _resolved_npc(game, npcs[0], basis or _objective_basis(first))
    on_map = [(o, o.npc) for o in objectives if o.npc and step_map and o.at_map == step_map]
    if len({npc for _, npc in on_map}) == 1:
        objective, npc = on_map[0]
        return _resolved_npc(game, npc, f"{_objective_basis(objective)}/at_step_map:{step_map}")
    return _candidates(npcs)


def resolve_npc(game: GameData, action: dict[str, Any], quest: dict[str, Any] | None,
                step_map: int | None = None) -> dict[str, Any]:
    if action["type"] not in NPC_ROLE_TYPES:
        return {"status": "unknown", "reason": "action_type_has_no_npc_role"}
    if not quest or quest["status"] != "resolved":
        return {"status": "unknown", "reason": f"quest_context_{(quest or {}).get('status', 'absent')}"}
    qid = quest["id"]
    if action["type"] == "quest_start":
        npcs = sorted({n for n, _ in game.quest_starts.get(qid, []) if n})
        if len(npcs) == 1:
            return _resolved_npc(game, npcs[0], f"quest:{qid}/startPosition")
        return _candidates(npcs) if npcs else {"status": "unknown", "reason": "no_start_npc_in_game_data"}
    if action["type"] == "quest_end":
        found = _one_npc(game, game.last_step_objectives(qid), step_map)
        return found or {"status": "unknown", "reason": "no_npc_objective_in_last_step"}
    items = {r["dofusdb_id"] for r in action["refs"] if r.get("kind") == "item"}
    by_item = [o for o in game.quest_objectives(qid) if o.item in items and o.npc]
    found = _one_npc(game, by_item, step_map) if by_item else None
    if found and found["status"] == "resolved":
        return found
    found = _one_npc(game, game.quest_objectives(qid), step_map, f"only_npc_in_quest_objectives:quest:{qid}")
    return found or {"status": "unknown", "reason": "no_npc_objective_in_quest"}


class MapIndex:
    """World-map cells -> outdoor map IDs, per Ganymède world name."""

    def __init__(self, game: GameData):
        self.game = game
        self.cells: dict[tuple[int, int], list[int]] = defaultdict(list)
        for map_id, (x, y, world_map, _sub) in game.maps.items():
            if world_map != INDOOR_WORLD_MAP:
                self.cells[(x, y)].append(map_id)
        self.areas: dict[str, set[int]] = defaultdict(set)
        for area_id, name in game.area_names.items():
            self.areas[normalize_name(name)].add(area_id)
        self._cache: dict[tuple[str | None, int, int], dict[str, Any]] = {}

    def _in_world(self, key: str, map_id: int) -> bool:
        x, y, world_map, subarea = self.game.maps[map_id]
        if key in self.game.superarea_worldmaps:
            return world_map == self.game.superarea_worldmaps[key]
        return self.game.subarea_area.get(subarea) in self.areas[key]

    def resolve(self, world: str | None, x: int, y: int) -> dict[str, Any]:
        cache_key = (world, x, y)
        if cache_key not in self._cache:
            self._cache[cache_key] = self._resolve(world, x, y)
        return dict(self._cache[cache_key])

    def _resolve(self, world: str | None, x: int, y: int) -> dict[str, Any]:
        if not world:
            return {"status": "unknown", "reason": "no_world_in_step"}
        key = WORLD_ALIASES.get(normalize_name(world), normalize_name(world))
        if key not in self.game.superarea_worldmaps and key not in self.areas:
            return {"status": "unknown", "reason": "world_name_not_in_game_data"}
        maps = sorted(m for m in self.cells.get((x, y), []) if self._in_world(key, m))
        if not maps:
            return {"status": "unknown", "reason": "no_map_at_cell"}
        if len(maps) > 1:
            return _candidates(maps)
        return {"status": "resolved", "id": maps[0], "basis": f"cell:{world}[{x},{y}]"}


def resolve_quantity(game: GameData, ref: dict[str, Any], quest: dict[str, Any] | None) -> dict[str, Any]:
    if type(ref.get("quantity")) is int:
        return {"status": "resolved", "value": ref["quantity"], "basis": "lot1:source"}
    if not quest or quest["status"] != "resolved":
        return {"status": "unknown", "reason": "no_resolved_quest_context"}
    named = [o for o in game.quest_objectives(quest["id"])
             if getattr(o, ref["kind"]) == ref["dofusdb_id"] and o.quantity]
    values = sorted({o.quantity for o in named if o.quantity})
    if not values:
        return {"status": "unknown", "reason": "quantity_not_in_quest_objectives"}
    if len(values) > 1:
        return {"status": "ambiguous", "candidates": values}
    return {"status": "resolved", "value": values[0], "basis": _objective_basis(named[0])}


def ref_known(game: GameData, ref: dict[str, Any]) -> bool | None:
    table = REF_TABLES.get(ref.get("kind", ""))
    return None if table is None else ref.get("dofusdb_id") in getattr(game, table)
