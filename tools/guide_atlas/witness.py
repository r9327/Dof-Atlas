"""The world of a step, proved by the game: whom one meets there, and what the quest asks there.

The source writes most dimensions as "World of the Twelve". The game knows on
which exact map each NPC of a quest stands and each objective is done: when the
step meets that NPC at its own position, before any way into another place, the
step is in the world of that map. The game wins over the source label.
"""
from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import TYPE_CHECKING, Any

from app.modules.encyclopedia.services.guide_atlas_worlds import TWELVE, UNSURE

if TYPE_CHECKING:
    from tools.guide_atlas.facts import Facts

# After these one may stand elsewhere than at the position of the step.
MOVES = frozenset({"enter", "enter_ref", "exit", "through", "up", "down", "walk", "at", "zaap", "zaapi", "ride", "go", "go_place",
                   "run_guide", "use_item", "next_map", "surface", "bag"})
FAR = frozenset({"zaap", "ride", "enter_ref", "run_guide", "complete", "surface", "use_item", "bag", "teleported"})
WITHIN = frozenset({"teleported", "complete", "use_item", "enter_ref"})
_DOORS = ("portail", "faille", "teleported", "echelle", "trou", "crevasse", "puits", "egout", "anomalie", "tronc")


def _facts(step: dict[str, Any]) -> Iterator[dict[str, Any]]:
    for action in step["actions"]:
        for unit in action.get("units", ()):
            if not unit.get("advice"):
                yield from ({"do": "teleported"} for when in unit.get("when", ()) if when in ("teleported", "end_of_dungeon"))
                yield from unit.get("path", ())


def _stays(fact: dict[str, Any], place: tuple[int, int] | None) -> bool:
    """A house is in the world of its door; the source also repeats where one stands."""
    return fact["do"] == "enter" and fact.get("at") == "maison" or fact["do"] == "at" and tuple(fact["to"]) == place


def _crosses(fact: dict[str, Any], world: str = TWELVE) -> bool:
    if world != TWELVE and fact["do"] in WITHIN:
        return False  # a dimension is left by a portal or a zaap, not by its own teleports and dungeons
    return fact["do"] in FAR or any(door in f"{fact.get('at')} {fact.get('key')}" for door in _DOORS)


def _place(step: dict[str, Any]) -> tuple[int, int] | None:
    where = step.get("position")
    return (where["x"], where["y"]) if where else None


def met(step: dict[str, Any], facts: Facts) -> set[str]:
    """Worlds where the game puts, at this very position, an NPC the step meets before it goes anywhere."""
    place = _place(step)
    found: set[str] | None = None
    housed = False
    for fact in _facts(step):
        if fact["do"] in MOVES or _crosses(fact):
            if _stays(fact, place):
                housed = housed or fact["do"] == "enter"
                continue
            break
        if housed and fact["do"] == "click":
            break  # what one clicks in a house may lead anywhere
        if fact["do"] == "talk":
            worlds = {world for npc in fact.get("npcs", ()) for world in facts.npc_worlds.get(facts.name("npcs", npc), {}).get(place, ())}
            if worlds:
                found = worlds if found is None else found & worlds
    return found or set()


def asked(step: dict[str, Any], facts: Facts) -> set[str]:
    """Worlds where the quests of the step have something to do at this very position."""
    place = _place(step)
    quests = {(action.get("quest") or {}).get("dofusdb_quest_id") for action in step["actions"]} - {None}
    return {world for quest in quests for spot, world in facts.quest_spots(quest) if spot == place and world and place in facts.places(world)}


def normal(steps: Sequence[dict[str, Any]], facts: Facts) -> list[bool]:
    """Whether the game alone, without the source label, puts each step in the World of the Twelve."""
    worlds: list[str | None] = [UNSURE if step.get("position") else None for step in steps]
    settle(worlds, steps, facts)
    return [world == TWELVE for world in worlds]


def settle(worlds: list[str | None], steps: Sequence[dict[str, Any]], facts: Facts) -> None:
    """Correct the world of each step where the game proves it, then what lies between two proved steps."""
    proved = [False] * len(steps)
    for index, step in enumerate(steps):
        if worlds[index] is None:
            continue
        seen, wanted = met(step, facts), asked(step, facts)
        if len(seen) == 1 and worlds[index] not in seen | wanted and (worlds[index] in (UNSURE, TWELVE) or seen == {TWELVE}):
            worlds[index], proved[index] = next(iter(seen)), True
        elif worlds[index] == UNSURE and len(wanted) == 1 and (wanted == {TWELVE} or not any(map(_crosses, _facts(step)))):
            worlds[index], proved[index] = next(iter(wanted)), True
        elif worlds[index] in seen | wanted:
            proved[index] = True
    _between(worlds, steps, proved, facts)


def _between(worlds: list[str | None], steps: Sequence[dict[str, Any]], proved: Sequence[bool], facts: Facts) -> None:
    """A step stays in the world of the proved steps around it when nothing of the way changes place."""
    sure = [index for index, ok in enumerate(proved) if ok]
    for before, after in zip(sure, sure[1:], strict=False):
        world = worlds[before]
        if not world or worlds[after] != world or any(_crosses(fact, world) for step in steps[before:after] for fact in _facts(step)):
            continue
        for index in range(before + 1, after):
            place = _place(steps[index])
            if place and place in facts.places(world):
                worlds[index] = world
