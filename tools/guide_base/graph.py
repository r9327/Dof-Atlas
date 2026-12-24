"""Unified nodes: quests, achievements, dungeons and farmed monsters.

Every game quest is present, with its typed prerequisites, localized start
and objectives, the reverse edges it unlocks and every guide occurrence.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from tools.guide_base.criteria import mandatory, referenced
from tools.guide_base.game import BaseData
from tools.guide_base.sources import Occurrence

MONSTER_OBJECTIVES = {6, 12, 14, 16}


def _place(base: BaseData, map_id: int | None) -> dict[str, Any]:
    fact = base.ids.maps.get(map_id) if map_id else None
    if map_id is None:
        return {"map": None}
    if fact is None:
        return {"map": map_id, "subarea": None, "reason": "map_not_in_game_data"}
    return {"map": map_id, "subarea": fact.subarea}


def _sources(occurrences: Iterable[Occurrence]) -> dict[tuple[str, int], list[dict[str, Any]]]:
    rows: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for occ in sorted(occurrences, key=lambda o: (o.source, o.guide, o.seq, o.at, o.role)):
        rows[(occ.entity, occ.id)].append(occ.ref())
    return rows


def quest_nodes(base: BaseData, occurrences: list[Occurrence]) -> list[dict[str, Any]]:
    unlocks_quests: dict[int, set[int]] = defaultdict(set)
    for qid, quest in base.quests.items():
        for need in referenced(quest["requires"], "quest_done") | referenced(quest["requires"], "quest_active"):
            unlocks_quests[need].add(qid)
    unlocks_achievements: dict[int, set[int]] = defaultdict(set)
    for aid, ach in base.achievements.items():
        for objective in ach["objectives"]:
            for need in referenced(objective["requires"], "quest_done"):
                unlocks_achievements[need].add(aid)
    sources = _sources(occurrences)
    nodes = []
    for qid in sorted(base.quests):
        quest = base.quests[qid]
        objectives = [{"id": o.id, "step": o.step, "type": o.type, **o.params, **_place(base, o.map)}
                      for o in base.ids.quest_objectives(qid)]
        nodes.append({
            "id": qid, **quest,
            "start": [{"npc": npc, **_place(base, map_id)} for map_id, npc in base.ids.quests.get(qid, ())],
            "objectives": objectives,
            "unlocks": {"quests": sorted(unlocks_quests[qid]),
                        "achievements": sorted(unlocks_achievements[qid])},
            "sources": sources.get(("quest", qid), []),
        })
    return nodes


def achievement_nodes(base: BaseData, occurrences: list[Occurrence]) -> list[dict[str, Any]]:
    sources = _sources(occurrences)
    return [{"id": aid, **base.achievements[aid], "sources": sources.get(("achievement", aid), [])}
            for aid in sorted(base.achievements)]


def dungeon_nodes(base: BaseData, occurrences: list[Occurrence]) -> list[dict[str, Any]]:
    sources = _sources(occurrences)
    rows = []
    for did in sorted(base.ids.dungeons):
        facts = base.ids.dungeons[did]
        rows.append({"id": did, "entrance": _place(base, facts["entrance_map"]),
                     "exit_map": facts["exit_map"], "maps": facts["maps"],
                     "sources": sources.get(("dungeon", did), [])})
    return rows


def monster_nodes(base: BaseData) -> list[dict[str, Any]]:
    """Monsters that quest objectives ask to fight, with their zones and quests."""
    quests: dict[int, set[int]] = defaultdict(set)
    for objective in base.ids.objectives.values():
        if objective.type in MONSTER_OBJECTIVES and objective.params.get("monster"):
            quests[objective.params["monster"]].add(objective.quest)
    rows = []
    for mid in sorted(quests):
        zones = base.ids.monsters.get(mid)
        row: dict[str, Any] = {"id": mid, "quests": sorted(quests[mid])}
        if zones is None:
            row.update(zones=[], reason="monster_not_in_game_data")
        elif not zones:
            row.update(zones=[], reason="no_zone_in_game_data")
        else:
            row["zones"] = list(zones)
        rows.append(row)
    return rows


def cycles(base: BaseData) -> list[list[int]]:
    """Strongly connected components of mandatory ``quest_done`` edges."""
    edges = {qid: sorted(mandatory(q["requires"], "quest_done") & set(base.quests))
             for qid, q in base.quests.items()}
    index: dict[int, int] = {}
    low: dict[int, int] = {}
    stack: list[int] = []
    on_stack: set[int] = set()
    found: list[list[int]] = []
    counter = 0
    for root in sorted(edges):
        if root in index:
            continue
        work = [(root, iter(edges[root]))]
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack.add(root)
        while work:
            node, children = work[-1]
            child = next(children, None)
            if child is None:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[node])
                if low[node] == index[node]:
                    component = []
                    while True:
                        top = stack.pop()
                        on_stack.discard(top)
                        component.append(top)
                        if top == node:
                            break
                    if len(component) > 1 or node in edges[node]:
                        found.append(sorted(component))
            elif child not in index:
                index[child] = low[child] = counter
                counter += 1
                stack.append(child)
                on_stack.add(child)
                work.append((child, iter(edges[child])))
            elif child in on_stack:
                low[node] = min(low[node], index[child])
    return sorted(found)
