"""The world of a step, proved by the game: whom one meets there, and what the quest asks there.

The source writes most dimensions as "World of the Twelve". The game knows on
which exact map each NPC of a quest stands and each objective is done: when the
step meets that NPC at its own position, before any way into another place, the
step is in the world of that map. The game wins over the source label.
"""
from __future__ import annotations

from collections.abc import Iterator, Sequence
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from app.modules.encyclopedia.services.guide_atlas_worlds import TWELVE, UNSURE
from tools.guide_atlas.zaaps import STEPS, stop_key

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
    if place is None:
        return set()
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


def slips(step: dict[str, Any], facts: Facts) -> list[str]:
    """NPCs the step meets where it starts, that the game only knows one typing slip away: a lost sign, a wrong digit."""
    place = _place(step)
    found: list[str] = []
    if place is None:
        return found
    said = {tuple(fact["to"]) for fact in _facts(step) if fact["do"] == "at"}
    for fact in _facts(step):
        if fact["do"] in FAR | {"walk", "zaapi", "at", "exit"} and not _stays(fact, place):
            break
        for name in (facts.name("npcs", npc) for npc in fact.get("npcs", ()) if fact["do"] == "talk"):
            spots = facts.npc_spots.get(name, set())
            near = any(abs(x - place[0]) + abs(y - place[1]) <= 1 for x, y in spots)
            found += [f"{name} : écrit en [{place[0]},{place[1]}], le jeu le place en [{x},{y}]" for x, y in sorted(spots - said)
                      if not near and _slip(place, (x, y))]
    return found


def _slip(one: tuple[int, int], other: tuple[int, int]) -> bool:
    """[-16,-17] and [-16,17], or [-72,-70] and [-72,-40]: one number changed, by its sign or by one digit."""
    changed = [(a, b) for a, b in zip(one, other, strict=True) if a != b]
    if len(changed) != 1:
        return False
    old, new = changed[0]
    digits, others = str(abs(old)), str(abs(new))
    return old == -new or old * new > 0 and len(digits) == len(others) > 1 and sum(a != b for a, b in zip(digits, others, strict=True)) == 1


def asked(step: dict[str, Any], facts: Facts) -> set[str]:
    """Worlds where the quests of the step have something to do at this very position."""
    place = _place(step)
    quests: set[int] = {quest for action in step["actions"] if (quest := (action.get("quest") or {}).get("dofusdb_quest_id"))}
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
        if "settled" in step["position"]:
            worlds[index], proved[index] = step["position"]["settled"], bool(step["position"]["settled"])
            continue
        seen, wanted = met(step, facts), asked(step, facts)
        if len(seen) == 1 and worlds[index] not in seen | wanted and (worlds[index] in (UNSURE, TWELVE) or seen == {TWELVE}):
            worlds[index], proved[index] = next(iter(seen)), True
        elif worlds[index] == UNSURE and len(wanted) == 1 and (wanted == {TWELVE} or not any(map(_crosses, _facts(step)))):
            worlds[index], proved[index] = next(iter(wanted)), True
        elif worlds[index] in seen | wanted:
            proved[index] = True
    for _ in range(2):  # what the way proves forwards may prove an earlier step backwards, and the other way round
        _follow(worlds, steps, proved, facts)
    _between(worlds, steps, proved, facts)


def _shifted(start: tuple[int, int] | None, way: list[dict[str, Any]]) -> tuple[int, int] | None:
    walks = [fact for fact in way if fact["do"] == "walk"]
    if start is None or any(fact["to"] not in STEPS for fact in walks):
        return None
    return (start[0] + sum(STEPS[fact["to"]][0] * fact["maps"] for fact in walks),
            start[1] + sum(STEPS[fact["to"]][1] * fact["maps"] for fact in walks))


def _way(step: dict[str, Any], place: tuple[int, int], facts: Facts) -> str | None:
    """How the step reaches the next place, map by map: world of the zaap taken, "" on foot, None when it does not add up."""
    path = [fact for fact in _facts(step) if fact["do"] in ("walk", "zaap", "zaapi") or fact["do"] in MOVES and fact["do"] != "at" or _crosses(fact)]
    stops = [rank for rank, fact in enumerate(path) if fact["do"] == "zaap"]
    way = path[stops[-1]:] if stops else path
    out = max((rank for rank, fact in enumerate(way) if fact["do"] == "exit"), default=0)
    if any(fact["do"] in MOVES - {"zaap", "zaapi", "walk", "exit"} for fact in way[out:]):
        return None  # went in somewhere, and never came out
    if any(fact["do"] == "zaapi" for fact in way) and not any(_crosses(fact) for fact in way[1 if stops else 0:]):
        return TWELVE  # only the cities of the World of the Twelve have zaapis
    if any(_crosses(fact) for fact in way[1 if stops else 0:]) or not any(fact["do"] == "walk" for fact in way):
        return None
    landings = [tuple(path[rank]["to"]) if path[rank].get("to") else facts.zaaps.get(stop_key(path[rank], place)) for rank in stops]
    start = next(filter(None, reversed(landings)), None) if stops else _place(step)
    named = {world for rank in stops for world in facts.worlds_of(path[rank])}
    if _shifted(start, way) != place or stops and len(named) != 1:
        return None
    return named.pop() if stops else ""


def _follow(worlds: list[str | None], steps: Sequence[dict[str, Any]], proved: list[bool], facts: Facts) -> None:
    """Whole maps walked from a proved step, or from a zaap, end in the same world: the count of maps adds up."""
    ways = [_way(step, place, facts) if (place := _place(after)) else None for step, after in pairwise(steps)]
    links = [(index, index + 1, way) for index, way in enumerate(ways)]
    for before, after, way in (*links, *((after, before, way) for before, after, way in reversed(links) if way == "")):
        world = way or worlds[before]
        place = _place(steps[after])
        if way is None or proved[after] or not (way or proved[before]) or not world or place not in facts.places(world):
            continue
        worlds[after], proved[after] = world, True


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
