"""Tips written by Atlas from game facts only: group, keep, prepare, fight."""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.core.doduda_rows import array_rows
from tools.guide_atlas.facts import Facts
from tools.guide_atlas.header import quests_of
from tools.guide_atlas.french import Run, entity

MAX_PER_STEP = 3


def tips(steps: list[tuple[dict, dict]], facts: Facts, header: dict[str, Any]) -> dict[int, list[list[Run]]]:
    """Step number -> tips. The order puts what cannot be made up for later first."""
    found: dict[int, list[list[Run]]] = defaultdict(list)
    _levels(steps, facts, found)
    _fights(steps, facts, header, found)
    _grouped_dungeons(facts, header, found)
    _kept_items(steps, facts, found)
    return {step: rows[:MAX_PER_STEP] for step, rows in found.items()}


def _levels(steps, facts, found) -> None:
    highest = 0
    asked: dict[int, tuple[int, int]] = {}  # one tip per step: its most demanding quest
    for quest, step in quests_of(steps).items():
        level = int(((facts.quests.get(quest) or {}).get("level") or {}).get("min") or 0)
        if level > highest and highest and level >= highest + 5:
            asked[step] = (level, quest)
        highest = max(highest, level)
    for step, (level, quest) in asked.items():
        found[step].append([["À préparer : la quête "], *entity(facts, "quest", quest),
                            [f" demande le niveau {level}."]])


def _fights(steps, facts, header, found) -> None:
    for step, _ in steps:
        codes = {fact["do"] for action in step["actions"] for unit in action.get("units", ())
                 for fact in unit.get("path", ())}
        if "solo_fight" in codes:
            found[step["step"]].append([["Combat : en solo. Chaque personnage doit pouvoir le gagner seul."]])
    for dungeon in header["preparation"]["dungeons"]:
        row = facts.tables["dungeons"].get(dungeon["id"]) or {}
        runs: list[Run] = [["Combat : donjon de niveau "], [str(dungeon["level"] or "inconnu")]]
        bosses = [int(boss) for boss in array_rows(row.get("bosses")) if facts.name("monsters", int(boss))]
        for index, boss in enumerate(bosses[:3]):
            runs += [[", boss " if not index else ", "], *entity(facts, "monster", boss)]
        for index, key in enumerate(array_rows(row.get("requiredObjects"))):
            runs += [[". Clé : " if not index else ", "],
                     *entity(facts, "item", int(key["id"]), int(key.get("quantity") or 1))]
        found[dungeon["steps"][0]].append([*runs, ["."]])


def _grouped_dungeons(facts, header, found) -> None:
    for dungeon in header["preparation"]["dungeons"]:
        first, *later = dungeon["steps"]
        if later:
            where = ", ".join(str(number) for number in later[:6])
            found[first].append([["À regrouper : le donjon "], *entity(facts, "dungeon", dungeon["id"]),
                                 [f" revient à l'étape {where}. Lisez-la avant d'entrer."]])


def _kept_items(steps, facts, found) -> None:
    """An item two quests ask for: do not sell what is left after the first one."""
    asked: dict[int, list[tuple[int, int, int]]] = defaultdict(list)
    for quest, step in quests_of(steps).items():
        for item, quantity in facts.quest_item_needs.get(quest, {}).items():
            if facts.name("items", item) and not facts.is_quest_item(item):
                asked[item].append((step, quantity, quest))
    for item, rows in asked.items():
        rows.sort()
        (first, *_), later = rows[0], next((row for row in rows[1:] if row[0] > rows[0][0]), None)
        if later:
            found[first].append([["À garder : "], *entity(facts, "item", item, later[1]),
                                 [f" sera redemandé à partir de l'étape {later[0]}."]])
