"""Resolve one extracted Ganymede action against the game data.

Every status is resolved, ambiguous (with candidates) or unknown (with a reason).
Coordinates only ever confirm or contradict a map that a game fact already names;
they never pick a map or an objective on their own beyond exact equality.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from tools.ganymede_ids.game import GameData, Objective
from tools.ganymede_ids.worlds import map_candidates, quest_id

# Action type -> objective types that can carry it.
ACTION_OBJECTIVES: dict[str, frozenset[int]] = {
    "combat": frozenset({6, 14, 16, 12}),
    "deliver": frozenset({2, 3, 12}),
    "craft": frozenset({17}),
    "npc_talk": frozenset({1, 9, 10, 2, 3, 12}),
    "quest_end": frozenset({1, 9, 2, 3, 12}),
}
_ENTITY_OF_REF = {"monster": "monster", "item": "item"}
_GAME_KINDS = ("quest", "item", "monster", "dungeon")


def _target(here: tuple[int, int] | None, action: Mapping[str, Any]) -> tuple[int, int] | None:
    """Where the action happens: its own single coordinate, else the current place."""
    coords = action.get("coords") or []
    if "zaap" in action and not coords:
        return int(action["zaap"][0]), int(action["zaap"][1])
    if len(coords) == 1:
        return int(coords[0][0]), int(coords[0][1])
    if len(coords) > 1 or "relative" in action:
        return None
    return here


def next_place(here: tuple[int, int] | None, action: Mapping[str, Any]) -> tuple[int, int] | None:
    """The place after this action: a move leaves the previous place behind."""
    if action["type"] != "move":
        return here
    return _target(here, action)


def _map_xy(game: GameData, map_id: int | None) -> tuple[int, int] | None:
    fact = game.maps.get(map_id) if map_id else None
    return (fact.x, fact.y) if fact else None


def _entity_table(game: GameData, kind: str) -> Mapping[int, Any]:
    return {"quest": game.quests, "item": game.items, "monster": game.monsters,
            "dungeon": game.dungeons}[kind]


def resolve_refs(action: Mapping[str, Any], game: GameData) -> list[dict[str, Any]]:
    rows = []
    for ref in action.get("refs", []):
        kind = ref["kind"]
        row: dict[str, Any] = {"kind": kind}
        if kind not in _GAME_KINDS:
            row.update(ganymede_guide_id=ref.get("ganymede_guide_id"),
                       status="not_a_game_entity")
        else:
            row["id"] = ref["dofusdb_id"]
            row["status"] = ("resolved" if ref["dofusdb_id"] in _entity_table(game, kind)
                             else "unknown")
            if row["status"] == "unknown":
                row["reason"] = "id_not_in_game_data"
        if "quantity" in ref:
            row["quantity"] = ref["quantity"]
            if ref["quantity"] is not None:
                row["quantity_source"] = "guide"
        rows.append(row)
    return rows


def _candidate_objectives(action: Mapping[str, Any], qid: int, game: GameData) -> list[Objective]:
    kinds = ACTION_OBJECTIVES[action["type"]]
    objectives = game.quest_objectives(qid)
    if action["type"] == "quest_end" and game.quest_steps.get(qid):
        last = game.quest_steps[qid][-1]
        objectives = [o for o in objectives if o.step == last]
    found = [o for o in objectives if o.type in kinds]
    wanted = {(_ENTITY_OF_REF[r["kind"]], r["dofusdb_id"]) for r in action.get("refs", [])
              if r["kind"] in _ENTITY_OF_REF}
    if wanted:
        found = [o for o in found
                 if any((role, value) in wanted for role, value in o.params.items())]
    return found


def _objective_map(o: Objective) -> int | None:
    return o.params.get("map") or o.map


def _unique(values: list[int | None]) -> int | None:
    distinct = {v for v in values if v}
    return distinct.pop() if len(distinct) == 1 and all(values) else None


def _place(game: GameData, map_ids: list[int | None], target: tuple[int, int] | None,
           basis: str) -> dict[str, Any]:
    chosen = _unique(map_ids)
    if chosen is None:
        known = sorted({m for m in map_ids if m})
        if not known:
            return {"status": "unknown", "reason": "no_map_in_game_fact"}
        return {"status": "ambiguous", "candidates": known, "basis": basis}
    xy = _map_xy(game, chosen)
    match = None if xy is None or target is None else xy == target
    return {"id": chosen, "status": "resolved", "basis": basis, "coords_match": match}


def _npc(values: list[int | None], basis: str) -> dict[str, Any]:
    chosen = _unique(values)
    if chosen is not None:
        return {"id": chosen, "status": "resolved", "basis": basis}
    known = sorted({v for v in values if v})
    if known:
        return {"status": "ambiguous", "candidates": known, "basis": basis}
    return {"status": "unknown", "reason": "no_npc_in_game_fact"}


def _resolve_objective(row: dict[str, Any], action: Mapping[str, Any], qid: int,
                       game: GameData, target: tuple[int, int] | None) -> None:
    candidates = _candidate_objectives(action, qid, game)
    if not candidates:
        row["objective"] = {"status": "unknown", "reason": "no_matching_objective_in_quest"}
        return
    if len(candidates) > 1 and target is not None:
        exact = [o for o in candidates if _map_xy(game, _objective_map(o)) == target]
        candidates = exact or candidates
    if len(candidates) == 1:
        o = candidates[0]
        row["objective"] = {"id": o.id, "type": o.type, "status": "resolved",
                            "basis": "quest_objective"}
        _fill_quantity(row, o)
    else:
        row["objective"] = {"status": "ambiguous", "candidates": sorted(o.id for o in candidates),
                            "basis": "quest_objective"}
    if any("npc" in o.params for o in candidates):
        row["npc"] = _npc([o.params.get("npc") for o in candidates], "quest_objective")
    row["map"] = _place(game, [_objective_map(o) for o in candidates], target, "objective_map")


def _fill_quantity(row: dict[str, Any], o: Objective) -> None:
    game_qty = o.params.get("quantity")
    if not game_qty:
        return
    entity = o.params.get("monster") or o.params.get("item")
    for ref in row.get("refs", []):
        if ref.get("id") != entity:
            continue
        if ref.get("quantity") is None:
            ref.update(quantity=game_qty, quantity_source="game_objective")
        elif ref["quantity"] != game_qty:
            ref["contradiction"] = {"kind": "quantity_mismatch", "game": game_qty}


def _no_place_reason(action: Mapping[str, Any], here: tuple[int, int] | None,
                     unknown_place: str) -> str:
    if "relative" in action:
        return "relative_move_without_coords"
    if len(action.get("coords") or []) > 1:
        return "several_coordinates_in_action"
    if here is None:
        return unknown_place
    return "no_world_in_source"


def resolve_action(world: str | None, here: tuple[int, int] | None, action: Mapping[str, Any],
                   game: GameData, worlds: Mapping[str, Mapping[str, Any]],
                   unknown_place: str = "place_unknown_after_relative_move") -> dict[str, Any]:
    row: dict[str, Any] = {"n": action["n"], "type": action["type"]}
    refs = resolve_refs(action, game)
    if refs:
        row["refs"] = refs
    target = _target(here, action)
    context = action.get("quest")
    qid = quest_id(action)
    if isinstance(context, dict):
        if qid is None:
            row["quest"] = {"status": context.get("resolution", "unknown"),
                            **({"candidates": context["candidates"]} if "candidates" in context
                               else {"reason": context.get("reason", "no_dofusdb_quest_id")})}
        elif qid not in game.quests:
            row["quest"] = {"id": qid, "status": "unknown", "reason": "id_not_in_game_data"}
            qid = None
        else:
            row["quest"] = {"id": qid, "status": "resolved"}
    if qid is not None and action["type"] == "quest_start":
        starts = list(game.quests[qid])
        if len(starts) > 1 and target is not None:
            exact = [s for s in starts if _map_xy(game, s[0]) == target]
            starts = exact or starts
        row["npc"] = _npc([s[1] for s in starts], "quest_start_position")
        row["map"] = _place(game, [s[0] for s in starts], target, "quest_start_position")
    elif qid is not None and action["type"] in ACTION_OBJECTIVES:
        _resolve_objective(row, action, qid, game, target)
    elif action["type"] == "dungeon":
        dungeons = [r["dofusdb_id"] for r in action.get("refs", []) if r["kind"] == "dungeon"]
        entrances = [(game.dungeons.get(d) or {}).get("entrance_map") for d in dungeons]
        if entrances:
            row["map"] = _place(game, entrances, target, "dungeon_entrance")
    elif action["type"] in ("npc_talk", "deliver") or "npc" in action:
        row["npc"] = {"status": "unknown", "reason": "no_npc_tag_and_no_quest_context"}
    if "map" not in row and target is not None and world:
        candidates = map_candidates(world, target[0], target[1], worlds, game)
        key = f"{world}:{target[0]},{target[1]}"
        # A zaap is resolved only when it is the game's only zaap at these
        # coordinates, whatever the world: the world table may be incomplete.
        zaaps = [m for m in sorted(game.zaap_maps) if _map_xy(game, m) == target]
        if "zaap" in action and len(zaaps) == 1:
            row["map"] = {"id": zaaps[0], "status": "resolved",
                          "basis": "only_zaap_map_at_exact_coords"}
        elif candidates:
            # Coordinates alone never pick a map, even a single candidate.
            row["map"] = {"status": "ambiguous", "coords_key": key}
        else:
            row["map"] = {"status": "unknown", "reason": "no_map_at_exact_coords_in_world"}
    elif "map" not in row:
        row["map"] = {"status": "unknown", "reason": _no_place_reason(action, here, unknown_place)}
    place: dict[str, Any] = row["map"]
    map_id = place.get("id")
    if place.get("coords_match") is False and isinstance(map_id, int):
        row["contradiction"] = {"kind": "coords_mismatch", "guide": list(target or ()),
                                "game": list(_map_xy(game, map_id) or ())}
    return row
