"""Resolve one extracted Ganymede action against the game data.

Every status is resolved, ambiguous (with candidates) or unknown (with a reason).
Coordinates only ever confirm or contradict a map that a game fact already names;
they never pick a map or an objective on their own beyond exact equality. An NPC
name the source highlights (``npc.name_ids``, game NPCs bearing that exact
name) narrows the game's candidates; alone it names an NPC only when exactly
one game NPC bears that name.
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
    "objective": frozenset({2, 3, 6, 12, 14, 16, 17}),
    "obtain": frozenset({2, 3, 17}),
    "collect": frozenset({2, 3, 17}),
    "prepare": frozenset({2, 3, 17}),
}
# These actions only reach an objective that names one of their own items or monsters.
ENTITY_ONLY = frozenset({"objective", "obtain", "collect", "prepare"})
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


def named_npcs(action: Mapping[str, Any]) -> frozenset[int]:
    npc = action.get("npc")
    return frozenset(npc.get("name_ids") or ()) if isinstance(npc, Mapping) else frozenset()


def _by_name(items: list[Any], npc_of, named: frozenset[int]) -> tuple[list[Any], bool]:
    """Keep the game candidates whose NPC the source names, when that narrows them."""
    if len({npc_of(i) for i in items}) < 2 or not named:
        return items, False
    kept = [i for i in items if npc_of(i) in named]
    return (kept, True) if kept else (items, False)


def _npc(values: list[int | None], basis: str, named: frozenset[int] = frozenset()) -> dict[str, Any]:
    chosen = _unique(values)
    if chosen is not None:
        row = {"id": chosen, "status": "resolved", "basis": basis}
        if named and chosen not in named:
            row["source_name_differs"] = sorted(named)
        return row
    known = sorted({v for v in values if v})
    if known:
        return {"status": "ambiguous", "candidates": known, "basis": basis}
    return {"status": "unknown", "reason": "no_npc_in_game_fact"}


def _npc_from_name(named: frozenset[int]) -> dict[str, Any]:
    if len(named) == 1:
        return {"id": next(iter(named)), "status": "resolved", "basis": "source_name_unique_in_game"}
    return {"status": "ambiguous", "candidates": sorted(named), "basis": "source_name_shared_in_game"}


def _resolve_objective(row: dict[str, Any], action: Mapping[str, Any], qid: int,
                       game: GameData, target: tuple[int, int] | None) -> None:
    candidates = _candidate_objectives(action, qid, game)
    named = named_npcs(action)
    if action["type"] in ENTITY_ONLY:
        _link_entity_objective(row, candidates)
        return
    if not candidates:
        row["objective"] = {"status": "unknown", "reason": "no_matching_objective_in_quest"}
        if named:
            row["npc"] = _npc_from_name(named)
        return
    if named and all("npc" in o.params for o in candidates) \
            and not any(o.params["npc"] in named for o in candidates):
        # The source names another NPC than every objective of the quest:
        # the action is not one of them, whatever the elimination would say.
        row["objective"] = {"status": "unknown", "reason": "source_npc_not_in_quest_objectives",
                            "game_candidates": sorted(o.id for o in candidates)}
        row["npc"] = _npc_from_name(named)
        return
    if len(candidates) > 1 and target is not None:
        exact = [o for o in candidates if _map_xy(game, _objective_map(o)) == target]
        candidates = exact or candidates
    candidates, by_name = _by_name(candidates, lambda o: o.params.get("npc"), named)
    basis = "quest_objective_and_source_name" if by_name else "quest_objective"
    if len(candidates) == 1:
        o = candidates[0]
        row["objective"] = {"id": o.id, "type": o.type, "status": "resolved", "basis": basis}
        _fill_quantity(row, o)
    elif _one_visit(candidates):
        # Same quest step, same NPC, same map: one visit meets them all.
        row["objective"] = {"ids": sorted(o.id for o in candidates), "status": "resolved",
                            "basis": "same_step_npc_and_map"}
        _fill_agreed_quantity(row, candidates)
    else:
        row["objective"] = {"status": "ambiguous", "candidates": sorted(o.id for o in candidates),
                            "basis": basis}
        _fill_agreed_quantity(row, candidates)
    if any("npc" in o.params for o in candidates):
        row["npc"] = _npc([o.params.get("npc") for o in candidates], basis, named)
    elif named:
        row["npc"] = _npc_from_name(named)
    row["map"] = _place(game, [_objective_map(o) for o in candidates], target, "objective_map")


def _link_entity_objective(row: dict[str, Any], candidates: list[Objective]) -> None:
    """Obtaining or preparing an item: the objective that names it gives the quantity.

    Its NPC and map are where the item is handed in, not where it is obtained,
    so neither is taken. Gathering more than the quest asks (for later quests)
    is no disagreement; gathering less is.
    """
    if not candidates:
        row["objective"] = {"status": "unknown", "reason": "no_objective_names_this_entity"}
        return
    ids = sorted(o.id for o in candidates)
    row["objective"] = ({"id": ids[0], "type": candidates[0].type, "status": "resolved",
                         "basis": "quest_objective_names_entity"} if len(ids) == 1 else
                        {"status": "ambiguous", "candidates": ids, "basis": "quest_objective_names_entity"})
    for ref in row.get("refs", []):
        quantities = {o.params.get("quantity") for o in candidates
                      if ref.get("id") in (o.params.get("monster"), o.params.get("item"))}
        if len(quantities) != 1 or not (game_qty := quantities.pop()):
            continue
        if ref.get("quantity") is None:
            ref.update(quantity=game_qty, quantity_source="game_objective")
        elif ref["quantity"] < game_qty:
            ref["contradiction"] = {"kind": "quantity_below_quest", "game": game_qty}


def _one_visit(candidates: list[Objective]) -> bool:
    return (len({o.step for o in candidates}) == 1 and len({_objective_map(o) for o in candidates}) == 1
            and _objective_map(candidates[0]) is not None
            and len({o.params.get("npc") for o in candidates}) == 1
            and candidates[0].params.get("npc") is not None)


def _fill_agreed_quantity(row: dict[str, Any], candidates: list[Objective]) -> None:
    """A quantity every candidate objective gives for the same entity is a game fact."""
    for ref in row.get("refs", []):
        if ref.get("quantity") is not None or ref.get("status") != "resolved":
            continue
        quantities = {o.params.get("quantity") for o in candidates
                      if ref["id"] in (o.params.get("monster"), o.params.get("item"))}
        relevant = [o for o in candidates if ref["id"] in (o.params.get("monster"), o.params.get("item"))]
        if relevant and len(relevant) == len(candidates) and len(quantities) == 1 and all(quantities):
            ref.update(quantity=quantities.pop(), quantity_source="game_objectives_agree")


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
        named = named_npcs(action)
        starts, by_name = _by_name(starts, lambda s: s[1], named)
        basis = "quest_start_position_and_source_name" if by_name else "quest_start_position"
        row["npc"] = _npc([s[1] for s in starts], basis, named)
        row["map"] = _place(game, [s[0] for s in starts], target, basis)
    elif qid is not None and action["type"] in ACTION_OBJECTIVES and (
            action["type"] not in ENTITY_ONLY
            or any(r["kind"] in _ENTITY_OF_REF for r in action.get("refs", []))):
        _resolve_objective(row, action, qid, game, target)
    elif action["type"] == "dungeon":
        dungeons = [r["dofusdb_id"] for r in action.get("refs", []) if r["kind"] == "dungeon"]
        entrances = [(game.dungeons.get(d) or {}).get("entrance_map") for d in dungeons]
        if entrances:
            row["map"] = _place(game, entrances, target, "dungeon_entrance")
    elif named_npcs(action):
        row["npc"] = _npc_from_name(named_npcs(action))
    elif action["type"] in ("npc_talk", "deliver") or "npc" in action:
        row["npc"] = {"status": "unknown", "reason": "no_npc_name_and_no_quest_context"}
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
    for ref in row.get("refs", []):
        if ref["kind"] in _ENTITY_OF_REF and ref.get("quantity", 0) is None:
            ref["quantity_reason"] = ("mention_only" if action["type"] == "mention"
                                      else "not_in_source_nor_in_a_game_objective")
    place: dict[str, Any] = row["map"]
    map_id = place.get("id")
    if place.get("coords_match") is False and isinstance(map_id, int):
        row["contradiction"] = {"kind": "coords_mismatch", "guide": list(target or ()),
                                "game": list(_map_xy(game, map_id) or ())}
    return row
