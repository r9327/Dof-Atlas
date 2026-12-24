"""Header of one guide: what to have done and what to bring, with game IDs.

Prerequisites come from the start conditions of the quests the guide starts;
preparation comes from the guide lines and the quest objectives. One need shared
by the guide and the game is counted once (the larger amount). What stays
unknown is written as unknown.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from tools.guide_atlas import catalog
from tools.guide_atlas.facts import SOUL_STONE_TYPES, Facts
from tools.guide_base.criteria import mandatory, referenced

GIVEN = frozenset({"prepare", "deliver", "objective", "collect", "obtain", "craft"})
ALIGNMENTS = {0: "Neutre", 1: "Bonta", 2: "Brâkmar"}


def _pairs(steps: Iterable[tuple[dict, dict]]):
    for step, solved in steps:
        for action, facts in zip(step["actions"], solved["actions"], strict=True):
            yield step, action, facts


def quests_of(steps: list[tuple[dict, dict]]) -> dict[int, int]:
    """Quest -> first step where the guide works on it, in guide order."""
    found: dict[int, int] = {}
    for step, action, solved in _pairs(steps):
        ids = [(solved.get("quest") or {}).get("id")] if (solved.get("quest") or {}).get("status") == "resolved" else []
        if action["type"] in ("do_quest", "quest_start"):
            ids += [ref["dofusdb_id"] for ref in action.get("refs", ()) if ref["kind"] == "quest"]
        for number in ids:
            if number:
                found.setdefault(number, step["step"])
    return found


# -- prerequisites ------------------------------------------------------------
def prerequisites(steps: list[tuple[dict, dict]], facts: Facts, earlier: list[int]) -> dict[str, Any]:
    quests = quests_of(steps)
    needed: dict[int, list[int]] = defaultdict(list)
    one_of: list[dict[str, Any]] = []
    achievements: dict[int, list[int]] = defaultdict(list)
    level, level_quest, alignment, unread = 0, None, {}, []
    for quest in quests:
        row = facts.quests.get(quest)
        if row is None:
            unread.append(quest)
            continue
        minimum = int((row.get("level") or {}).get("min") or 0)
        if minimum > level:
            level, level_quest = minimum, quest
        requires = row.get("requires") or {}
        if requires.get("status") == "unknown":
            unread.append(quest)
        for other in mandatory(requires, "quest_done") - quests.keys():
            needed[other].append(quest)
        for achievement in mandatory(requires, "achievement"):
            achievements[achievement].append(quest)
        _alternatives(requires, quests, quest, facts, one_of)
        for side, rank in _alignments(requires):
            if rank >= alignment.get(side, {"rank": -1})["rank"]:
                alignment[side] = {"rank": rank, "for": quest}
    return {
        "level": {"value": level, "for": level_quest} if level else None,
        "quests": [{"id": other, "name": facts.name("quests", other) or None, "for": sorted(set(users))} for other, users in sorted(needed.items())],
        "one_of": one_of,
        "achievements": [{"id": number, "name": facts.name("achievements", number) or None, "for": sorted(set(users))} for number, users in sorted(achievements.items())],
        "alignments": [{"side": side, "name": ALIGNMENTS.get(side, str(side)), "rank": row["rank"] or None,
                        "for": row["for"]} for side, row in sorted(alignment.items())],
        "guides": [{"id": catalog.atlas_id(number), "title": catalog.title(number)} for number in earlier],
        "unread": sorted(unread),
    }


def _alternatives(requires: dict[str, Any], quests: dict[int, int], quest: int, facts: Facts,
                  out: list[dict[str, Any]]) -> None:
    """Quests of which one is enough: only shown when the guide itself does none of them."""
    choice = referenced(requires, "quest_done") - mandatory(requires, "quest_done")
    if choice and not choice & quests.keys():
        out.append({"quests": sorted(choice), "names": [facts.name("quests", other) or None for other in sorted(choice)],
                    "for": quest})


def _alignments(requires: dict[str, Any]) -> list[tuple[int, int]]:
    """(side, rank) asked by every branch; a quest open to several sides asks none."""
    found = []
    for branch in requires.get("any_of", ()):
        side = next((atom["value"] for atom in branch if atom.get("code") == "Ps" and atom["op"] == "="), None)
        rank = max((atom["value"] + (atom["op"] == ">") for atom in branch
                    if atom.get("code") == "Pa" and atom["op"] in ("=", ">", ">=") and isinstance(atom["value"], int)),
                   default=0)
        found.append((side, rank))
    sides = {side for side, _ in found}
    if len(sides) != 1 or None in sides:
        return []
    return [(found[0][0], min(rank for _, rank in found))]


# -- preparation --------------------------------------------------------------
def preparation(steps: list[tuple[dict, dict]], facts: Facts) -> dict[str, Any]:
    items = _items(steps, facts)
    return {
        "items": items,
        "soul_stones": _souls(steps, facts),
        "dungeons": _dungeons(steps, facts),
        "monsters": _monsters(steps, facts),
        "jobs": _jobs(steps, facts),
    }


def _items(steps: list[tuple[dict, dict]], facts: Facts) -> list[dict[str, Any]]:
    """Total per item: for each quest, the larger of what the guide and the game ask."""
    asked: dict[tuple[int, int | None], int] = defaultdict(int)  # (item, quest) -> guide quantity
    unknown: set[int] = set()
    first: dict[int, int] = {}
    made: set[int] = set()
    for step, action, solved in _pairs(steps):
        quest = (solved.get("quest") or {}).get("id")
        for ref in solved.get("refs", ()):
            item = ref.get("id")
            if ref["kind"] != "item" or not item or action["type"] not in GIVEN or not action["checklist"]:
                continue
            if facts.is_quest_item(item):
                continue
            first.setdefault(item, step["step"])
            if action["type"] == "craft":
                made.add(item)
            if ref.get("quantity"):
                asked[item, quest] = max(asked[item, quest], int(ref["quantity"]))
            else:
                unknown.add(item)
    for quest, start in quests_of(steps).items():
        for item, quantity in facts.quest_item_needs.get(quest, {}).items():
            if not facts.is_quest_item(item) and facts.name("items", item):
                first.setdefault(item, start)
                asked[item, quest] = max(asked[item, quest], quantity)
    totals: dict[int, int] = defaultdict(int)
    for (item, quest), quantity in asked.items():
        if quest is not None:
            totals[item] += quantity
    for (item, quest), quantity in asked.items():
        if quest is None:  # asked without naming the quest: it may be one already counted
            totals[item] = max(totals[item], quantity)
    # An item the game no longer knows keeps its number and no name: the reader says "inconnu".
    return [{"id": item, "name": facts.name("items", item) or None, "quantity": totals.get(item) or None, "step": step,
             **({"craft": True} if item in made or item in facts.recipe_of else {})}
            for item, step in sorted(first.items(), key=lambda row: (row[1], row[0]))
            if facts.item_type(item) not in SOUL_STONE_TYPES and (totals.get(item) or item in unknown)]


def _souls(steps: list[tuple[dict, dict]], facts: Facts) -> list[dict[str, Any]]:
    """Souls the quests ask to bring back (objective type 12)."""
    found: dict[int, dict[str, Any]] = {}
    for quest, start in quests_of(steps).items():
        for row in (facts.quests.get(quest) or {}).get("objectives", ()):
            if row.get("type") == 12 and row.get("monster"):
                entry = found.setdefault(row["monster"], {"monster": row["monster"], "quantity": 0, "step": start,
                                                          "name": facts.name("monsters", row["monster"])})
                entry["quantity"] += int(row.get("quantity") or 1)
    return sorted(found.values(), key=lambda entry: (entry["step"], entry["monster"]))


def _dungeons(steps: list[tuple[dict, dict]], facts: Facts) -> list[dict[str, Any]]:
    visits: dict[int, set[int]] = defaultdict(set)
    for step, action, _ in _pairs(steps):
        for ref in action.get("refs", ()):
            if ref["kind"] == "dungeon" and action["type"] == "dungeon":
                visits[ref["dofusdb_id"]].add(step["step"])
    found = []
    for number, at in sorted(visits.items(), key=lambda row: min(row[1])):
        row = facts.tables["dungeons"].get(number) or {}
        found.append({"id": number, "name": facts.name("dungeons", number), "steps": sorted(at),
                      "level": row.get("optimalPlayerLevel") or None})
    return found


def _monsters(steps: list[tuple[dict, dict]], facts: Facts) -> list[dict[str, Any]]:
    """Monsters the quests ask to beat outside bosses, with their zones."""
    asked: dict[tuple[int, int], int] = {}
    first: dict[int, int] = {}
    for quest, start in quests_of(steps).items():
        for row in (facts.quests.get(quest) or {}).get("objectives", ()):
            monster = row.get("monster")
            if row.get("type") in (6, 14, 16) and monster and not facts.is_boss(monster):
                asked[monster, quest] = asked.get((monster, quest), 0) + int(row.get("quantity") or 1)
                first.setdefault(monster, start)
    found = []
    for monster, start in sorted(first.items(), key=lambda row: (row[1], row[0])):
        zones = [facts.name("subareas", zone) for zone in facts.monster_zones(monster)]
        if not zones:
            continue  # only met inside a quest fight: nothing to farm beforehand
        found.append({"id": monster, "name": facts.name("monsters", monster), "step": start,
                      "quantity": sum(count for (number, _), count in asked.items() if number == monster),
                      "zones": sorted({zone for zone in zones if zone})[:4]})
    return found


def _jobs(steps: list[tuple[dict, dict]], facts: Facts) -> list[dict[str, Any]]:
    """Jobs of the items the guide has made, with the highest item level."""
    levels: dict[int, tuple[int, int]] = {}
    for _, action, solved in _pairs(steps):
        crafted = {fact["item"] for unit in action.get("units", ()) for fact in unit.get("path", ())
                   if fact["do"] == "craft" and "item" in fact}
        if action["type"] == "craft":
            crafted |= {ref["id"] for ref in solved.get("refs", ()) if ref["kind"] == "item" and ref.get("id")}
        for item in crafted:
            job, level = facts.recipe_of.get(item, (0, 0))
            if job > 1 and level > levels.get(job, (0, 0))[0]:
                levels[job] = (level, item)
    return [{"id": job, "name": facts.name("jobs", job), "level": level, "item": item,
             "item_name": facts.name("items", item)} for job, (level, item) in sorted(levels.items())]
