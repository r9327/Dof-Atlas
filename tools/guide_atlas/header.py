"""Header of one guide: what to have done and what to bring, with game IDs.

Prerequisites come from the start conditions of the quests the guide starts;
preparation comes from the guide lines and the quest objectives. One need shared
by the guide and the game is counted once (the larger amount). What stays
unknown is written as unknown.
"""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from tools.guide_atlas import catalog, ready
from tools.guide_atlas.facts import RETIRED_ITEMS, SOUL_STONE_TYPES, WORN, Facts
from tools.guide_base.criteria import mandatory, referenced

# Named without a number in the source, and read there: one is enough, or the guide itself gives them.
ONE = frozenset({9718, 9688, 23324, 9687, 15910, 9973, 17442, 17443, 17444, 28342, 29100})
AT_LEAST = dict.fromkeys(range(13521, 13527), 8)  # quest "Du rire en barre": 8 different jokes of each flavour, one in each bar
FOUND_THERE = frozenset({10417, *range(23875, 23882), 23891, 23892, 23893})
NEXT = 1  # quests of one story follow each other in the game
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
    hardest = (0, 0)  # the level the game shows for a quest: advice, not a condition
    for quest in quests:
        row = facts.quests.get(quest)
        if row is None:
            unread.append(quest)
            continue
        requires = row.get("requires") or {}
        minimum = _level_asked(requires)
        if minimum > level:
            level, level_quest = minimum, quest
        hardest = max(hardest, (int((row.get("level") or {}).get("min") or 0), quest))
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
        "hardest_quest": {"level": hardest[0], "id": hardest[1], "name": facts.name("quests", hardest[1]) or None}
        if hardest[0] else None,
        "quests": [{"id": other, "name": facts.name("quests", other) or None, "for": sorted(set(users))} for other, users in sorted(needed.items())],
        "one_of": one_of,
        "achievements": [{"id": number, "name": facts.name("achievements", number) or None, "for": sorted(set(users))} for number, users in sorted(achievements.items())],
        "alignments": [{"side": side, "name": ALIGNMENTS.get(side, str(side)), "rank": row["rank"] or None,
                        "for": row["for"]} for side, row in sorted(alignment.items())],
        "guides": [{"id": catalog.atlas_id(number), "title": catalog.title(number)} for number in earlier],
        "unread": sorted(unread),
    }


def _level_asked(requires: dict[str, Any]) -> int:
    """The lowest level at which one of the quest's start conditions can be met."""
    return min((max((atom["value"] + (atom["op"] == ">") for atom in branch
                     if atom.get("kind") == "level" and atom["op"] in ("=", ">", ">=") and isinstance(atom["value"], int)),
                    default=0) for branch in requires.get("any_of", ())), default=0)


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


def advised(steps: list[dict], listed: int | None) -> int | None:
    """The level the guide itself advises on its first page, else the one its list gives."""
    said = {fact["n"][-1] for action in steps[0]["actions"] for unit in action.get("units", ()) for fact in unit.get("path", ())
            if fact.get("key") == "level_advised"}
    return said.pop() if len(said) == 1 else listed


_GUIDE = re.compile(r"guide « (.+?) »")
_NOTHING_MORE = re.compile(r"(Avoir terminé|Terminer|la quête|le|du|et|[ ,])*", re.IGNORECASE)


def once(header: dict[str, Any]) -> None:
    """Drop the lines that only name a quest or a guide listed already, and those left empty."""
    needs = header["prerequisites"]
    listed = {("quest", row["id"]) for row in needs["quests"]} | {("guide", row["title"]) for row in needs["guides"]}
    seen: set[str] = set()
    rows = []
    for row in needs["told"]:
        text = "".join(run[0] for run in row["t"])
        named = {("quest", run[2]) for run in row["t"] if len(run) == 3} | {("guide", title) for title in _GUIDE.findall(text)}
        rest = _GUIDE.sub("", "".join(run[0] for run in row["t"] if len(run) != 3))
        if text and text not in seen and not (named and named <= listed and _NOTHING_MORE.fullmatch(rest)):
            rows.append(row)
        seen.add(text)
    needs["told"] = rows
    items = header["preparation"].get("items", [])
    current = {row["name"]: row["quantity"] or 0 for row in items if row["id"] not in RETIRED_ITEMS}
    header["preparation"]["items"] = [row for row in items if row["id"] not in RETIRED_ITEMS
                                      or current.get(row["name"], -1) < (row["quantity"] or 0)]
    header["preparation"]["notes"] = [row for row in header["preparation"]["notes"] if row["t"]]


def counted(header: dict[str, Any]) -> dict[int, int | None]:
    """Item -> quantity said by the header, None when the source gives none."""
    bring = header["preparation"]
    keys = {key["id"]: None for dungeon in bring["dungeons"] for key in dungeon["keys"]}
    return {**keys, **{row["id"]: row["quantity"] for row in bring["items"]}}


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
    optional = {step["step"]: ready.optional_things(step) for step, _ in steps}
    for step, action, solved in _pairs(steps):
        quest = (solved.get("quest") or {}).get("id")
        for ref in solved.get("refs", ()):
            item = ref.get("id")
            if ref["kind"] != "item" or not item or item in FOUND_THERE:
                continue
            # A soul stone is always brought from outside, wherever the guide names it.
            given = action["type"] in GIVEN and action["checklist"]
            if not given and facts.item_type(item) not in SOUL_STONE_TYPES:
                continue
            if facts.is_quest_item(item) or item in optional[step["step"]]:
                continue
            first.setdefault(item, step["step"])
            if action["type"] == "craft":
                made.add(item)
            if ref.get("quantity"):
                asked[item, quest] = max(asked[item, quest], int(ref["quantity"]))
            elif item in ONE or item in AT_LEAST or facts.item_type(item) == WORN:
                asked[item, quest] = max(asked[item, quest], AT_LEAST.get(item, 1))
            else:
                unknown.add(item)
    for quest, start in quests_of(steps).items():
        for item, quantity in facts.quest_item_needs.get(quest, {}).items():
            if not facts.is_quest_item(item) and facts.name("items", item):
                first.setdefault(item, start)
                asked[item, quest] = max(asked[item, quest], quantity)
    for start, item, amount, title in ready.asked((step for step, _ in steps), facts):
        if facts.is_quest_item(item) or item in FOUND_THERE:
            continue
        first[item] = min(first.get(item, start), start)
        if amount or item in ONE or facts.item_type(item) == WORN:
            amount = amount or 1
            asked[item, title or None] = max(asked[item, title or None], amount)
        else:
            unknown.add(item)
    _same_need(asked, facts)
    totals: dict[int, int] = defaultdict(int)
    for (item, quest), quantity in asked.items():
        if quest is not None:
            totals[item] += quantity
    for (item, quest), quantity in asked.items():
        if quest is None:  # asked without naming the quest: it may be one already counted
            totals[item] = max(totals[item], quantity)
    asks = [needs for quest in quests_of(steps) if (needs := facts.quest_item_needs.get(quest))]
    for item, count in ready.totals(step for step, _ in steps).items():
        if item in totals:  # the source counted for the whole guide; the game may still ask for more
            totals[item] = max(count, sum(needs.get(item, 0) for needs in asks))
    # An item the game no longer knows keeps its number and no name: the reader says "inconnu".
    return [{"id": item, "name": facts.name("items", item) or None, "quantity": totals.get(item) or None, "step": step,
             **({"soul_stone": True} if facts.item_type(item) in SOUL_STONE_TYPES else {}),
             **({"craft": True} if item in made or item in facts.recipe_of else {})}
            for item, step in sorted(first.items(), key=lambda row: (row[1], row[0]))
            if totals.get(item) or item in unknown]


def _same_need(asked: dict[tuple[int, int | None], int], facts: Facts) -> None:
    """A guide lists under one quest what the game takes in the next: that is one need, not two."""
    needs = facts.quest_item_needs
    for (item, quest), quantity in list(asked.items()):
        if quest and item not in needs.get(quest, {}) and any(
                other and other != quest and needs.get(other, {}).get(item) == quantity == amount and abs(other - quest) <= NEXT
                for (thing, other), amount in asked.items() if thing == item):
            del asked[item, quest]


def _souls(steps: list[tuple[dict, dict]], facts: Facts) -> list[dict[str, Any]]:
    """Souls to catch: the quests that ask for one (objective type 12), and the guide's own captures."""
    found: dict[int, dict[str, Any]] = {}
    for quest, start in quests_of(steps).items():
        for row in (facts.quests.get(quest) or {}).get("objectives", ()):
            if row.get("type") == 12 and row.get("monster"):
                entry = found.setdefault(row["monster"], {"monster": row["monster"], "quantity": 0, "step": start,
                                                          "name": facts.name("monsters", row["monster"])})
                entry["quantity"] += int(row.get("quantity") or 1)
    for step, _ in steps:
        for monster, quantity in _captures(step):
            if monster not in found:
                found[monster] = {"monster": monster, "quantity": quantity, "step": step["step"],
                                  "name": facts.name("monsters", monster)}
    return sorted(found.values(), key=lambda entry: (entry["step"], entry["monster"]))


def _captures(step: dict) -> Iterable[tuple[int, int]]:
    """Monsters the guide says to capture: named in the gesture, or listed under a "to capture" title."""
    listed = False
    for unit in (unit for action in step["actions"] for unit in action.get("units", ())):
        path = unit.get("path", ())
        listed = any(fact["do"] == "capture_list" for fact in path) or (
            listed and bool(path) and all(fact["do"] == "ref" and "monster" in fact for fact in path))
        for fact in path:
            if fact.get("monster") and (listed or fact["do"] == "capture"):
                yield fact["monster"], fact.get("quantity") or 1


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
                      "level": row.get("optimalPlayerLevel") or None,
                      "keys": [{"id": key["id"], "name": facts.name("items", key["id"]) or None, "quantity": key["quantity"]}
                               for key in (row.get("requiredObjects") or {}).get("Array", ())],
                      "keyring": bool(row.get("availableOnKeyring"))})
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
