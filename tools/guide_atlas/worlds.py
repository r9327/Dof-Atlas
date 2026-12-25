"""The world of every position a guide writes.

The same coordinates exist in the World of the Twelve and in a dimension, so a
position never tells its world by itself. Two things do: what the source names
(the world of the step, or a zone written next to the position) and the path
followed (a portal taken, the step it leads to). The game settles whether that
world has such a map. Whatever stays unsure is written without a world: the
reader then offers no ``/travel`` copy.
"""
from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from typing import TYPE_CHECKING, Any

from app.modules.encyclopedia.services.guide_atlas_worlds import AWAY, PLACE as _AT, TWELVE, UNSURE, WORLDS, label
from tools.guide_atlas import witness
from tools.guide_atlas.zaaps import STEPS, STOPS, stop_key

if TYPE_CHECKING:
    from tools.guide_atlas.facts import Facts

Place = tuple[int, int]
ROOM_FAR = 5
LISTED = 3  # positions of one line
# After these words one may stand in another world.
CROSSING = re.compile(r"portail|téléport|anomalie|voyager dans le temps|transporteur|bateau|dimension", re.I)
_LEAVING = re.compile(CROSSING.pattern + r"|\bzaap|sortir|quitter", re.I)
_NAMES = {name.casefold(): key for key, world in WORLDS.items() if key != TWELVE
          for name in (world.name, *(zone for zone, _ in world.zones))}
_NAME = re.compile(r"(?<!\w)(" + "|".join(map(re.escape, sorted(_NAMES, key=len, reverse=True))) + r")(?!\w)", re.I)


def among(place: Place, facts: Facts) -> set[str]:
    """Worlds that have a map there."""
    return {key for key, world in WORLDS.items() if place in facts.world_maps.get(world.number, ())}


def _beside(place: Place, world: str, facts: Facts) -> bool:
    """A room has no map of its own, but the world it is in has one close by."""
    maps = facts.world_maps.get(WORLDS[world].number, ()) if world in WORLDS else ()
    return not maps or any(abs(x - place[0]) <= ROOM_FAR and abs(y - place[1]) <= ROOM_FAR for x, y in maps)


def named(text: str, facts: Facts) -> set[str]:
    """Dimensions a line names: by their name anywhere, by one of their zones between brackets."""
    zones = {facts.zones.get(name.casefold(), TWELVE) for name in re.findall(r"\(([^()]+)\)", text)}
    return {_NAMES[name.casefold()] for name in _NAME.findall(text)} | zones - {TWELVE}


def of_steps(steps: Sequence[dict[str, Any]], facts: Facts) -> list[str | None]:
    """World of each source step position; None without a position."""
    found: list[str | None] = []
    inside, before = UNSURE, None  # a dimension entered while the source still says "Twelve", and the step before
    for step in steps:
        where = step.get("position")
        if where is None:
            found.append(None)
            before = step
            continue
        if "settled" in where:
            world, inside, before = where["settled"], UNSURE, step
            found.append(world)
            continue
        place, said, here = (where["x"], where["y"]), where["world"], among((where["x"], where["y"]), facts)
        zone, way = _arrival(before, place, facts)
        walked = way == "walk" and len(found) > 0 and bool(found[-1])
        if said != TWELVE and said in here:
            world, inside = said, UNSURE
        elif zone in here or way == "zaap" and TWELVE in here:
            world = zone if zone in here else TWELVE
            inside = world if world != TWELVE else UNSURE
        elif said != TWELVE and not here and _beside(place, said, facts):
            world, inside = said, UNSURE  # a room of that dimension
        elif TWELVE not in here or said != TWELVE:
            world = next(iter(here)) if len(here) == 1 else inside if walked and inside in here else UNSURE
            inside = world if world not in (TWELVE, UNSURE) else inside if inside in here else UNSURE
        elif inside in here:
            world = inside if walked else UNSURE
        else:
            world, inside = TWELVE, UNSURE
        found.append(world)
        before = step
    _doubt_before(found, steps, facts)
    _doubt_mislabelled(found, steps, facts)
    witness.settle(found, steps, facts)
    return found


def _doubt_mislabelled(found: list[str | None], steps: Sequence[dict[str, Any]], facts: Facts) -> None:
    """Where the source once said "Twelve" for a dimension, a map that also exists there needs a proof."""
    mistaken = {world for world, step in zip(found, steps, strict=True) if world and world != TWELVE and step["position"]["world"] == TWELVE and "settled" not in step["position"]}
    for index, step in enumerate(steps):
        where = step.get("position")
        if where is None or found[index] != TWELVE or not mistaken & among((where["x"], where["y"]), facts):
            continue
        zone, way = _arrival(steps[index - 1] if index else None, (where["x"], where["y"]), facts)
        if zone != TWELVE and way != "zaap" and not (way == "walk" and found[index - 1] == TWELVE):
            found[index] = UNSURE


def _doubt_before(found: list[str | None], steps: Sequence[dict[str, Any]], facts: Facts) -> None:
    """The steps that lead to a place the source did not name, without a word on the way in."""
    entered = UNSURE
    for index in range(len(steps) - 1, -1, -1):
        where = steps[index].get("position")
        if where is None:
            continue
        if where["world"] != TWELVE:
            entered = UNSURE
        elif found[index] not in (TWELVE, UNSURE):
            entered = found[index] or UNSURE
        elif entered and entered in among((where["x"], where["y"]), facts):
            found[index] = UNSURE
        else:
            entered = UNSURE
        before = steps[index - 1] if index else None
        zone, way = _arrival(before, (where["x"], where["y"]), facts)
        if zone or way == "zaap":
            entered = UNSURE  # the way in is written: one was elsewhere before


def _arrival(step: dict[str, Any] | None, place: Place, facts: Facts) -> tuple[str, str]:
    """World the previous step names for this place, and how it goes there: "walk", "zaap" (of the Twelve) or ""."""
    path = [(unit, fact) for action in (step or {}).get("actions", ()) for unit in action.get("units", ()) if not unit.get("advice")
            for fact in unit.get("path", ())]
    last = max((rank for rank, (_, fact) in enumerate(path) if fact["do"] == "at" and tuple(fact["to"]) == place), default=-1)
    if last < 0:
        return UNSURE, ""
    stood = (step or {}).get("position")
    place_before = (stood["x"], stood["y"]) if stood else None
    zones = {world for unit, fact in path if unit is path[last][0] for world in facts.worlds_of(fact)}
    way = [fact for _, fact in path[last + 1:]] or [fact for _, fact in path[:last]]
    ferried = next((facts.worlds_of(fact) for fact in reversed(way) if fact["do"] != "walk"), set()) if any(fact["do"] == "ride" for fact in way) else set()
    zones = zones or ferried  # "the ferryman to that zone, 2 maps up"
    rides = [fact for fact in way if fact["do"] in ("zaap", "ride", "exit", "enter", "enter_ref", "through") or "teleported" in str(fact.get("at"))]
    far = 0 if place_before is None else abs(place[0] - place_before[0]) + abs(place[1] - place_before[1])
    rides += [] if sum(fact["maps"] for fact in way if fact["do"] == "walk") >= far else way[:1]  # further than it walks
    zaap = bool(rides) and rides[-1]["do"] == "zaap" and facts.worlds_of(rides[-1]) == {TWELVE}
    return zones.pop() if len(zones) == 1 else UNSURE, "zaap" if zaap else "" if rides or not way else "walk"


def place(steps: list[dict[str, Any]], source: Sequence[dict[str, Any]], facts: Facts) -> None:
    """Give each written step and each written position its world."""
    worlds = of_steps(source, facts)
    for index, step in enumerate(steps):
        world = worlds[index]
        if world not in (None, TWELVE):
            step["world"] = world
        ahead = (tuple(steps[index + 1]["at"]), worlds[index + 1]) if index + 1 < len(steps) and steps[index + 1]["at"] else None
        reader = _Reader(world, tuple(step["at"]) if step["at"] else None, ahead, facts)
        for row in (*step["lines"], *step["tips"]):
            if row["id"] == "at" and "world" in step:
                row["t"][1] = [label(*step["at"], world or UNSURE), AWAY, world]
            else:
                reader.read(row["t"])
        _prove(step, source[index], ahead, facts)


_OUT = re.compile(r"(?:quitter|sortir de) la dimension\b(?! [A-ZÉ])", re.I)


def _prove(step: dict[str, Any], origin: dict[str, Any], ahead: tuple[Any, str | None] | None, facts: Facts) -> None:
    """A position still without a world takes the one the game proves; where the step itself is unsure, so is its position."""
    doubtful = {tuple(step["at"])} if step["at"] and step.get("world") == UNSURE else set()
    doubtful |= {ahead[0]} if ahead and ahead[1] == UNSURE else set()
    for line, place_, run in _unsure(step):
        if place_ not in doubtful and (world := proof(step, line, place_, origin, facts)):
            text = f"[{place_[0]},{place_[1]}]"
            run[:] = [text, "position"] if world == TWELVE else [label(*place_, world), AWAY, world]
    for line in (*step["lines"], *step["tips"]):
        _name_once([run for run in line["t"] if len(run) > 2 and run[1] == AWAY])


def _name_once(runs: list[list[Any]]) -> None:
    """A list of positions of one dimension names it at its end only."""
    if len(runs) >= LISTED and len({run[2] for run in runs}) == 1:
        for run in runs[:-1]:
            run[0] = run[0].split(" · ")[0]


def _unsure(step: dict[str, Any]) -> Iterator[tuple[int, Place, list[Any]]]:
    for number, line in enumerate((*step["lines"], *step["tips"])):
        for run in line["t"]:
            if len(run) > 2 and run[1] == AWAY and run[2] == UNSURE:
                x, y = map(int, _AT.search(run[0]).groups())  # type: ignore[union-attr]
                yield number, (x, y), run


def proof(step: dict[str, Any], number: int, place: Place, origin: dict[str, Any], facts: Facts) -> str:
    """The only world a fact of the game leaves for a position: the NPC met there, the zaap taken, a goal of the
    quest, the zone the step names, the way out of a dimension, or the only map of that position. "" without one."""
    here = among(place, facts)
    rows = [*step["lines"], *step["tips"]]
    met = _whom(rows[number:], place)
    quests = {spot[1] for quest in step["quests"] for spot in facts.quest_spots(quest) if spot[0] == place}
    text = "\n".join("".join(run[0] for run in row["t"]) for row in rows)
    before = text[:len("\n".join("".join(run[0] for run in row["t"]) for row in rows[:number]))]
    for found in ({world for name in met for world in facts.npc_worlds.get(name, {}).get(place, ())},
                  {TWELVE} if place in _normal_zaaps([origin], facts) else set(),
                  quests, {world for world, zone in facts.zones_at(place) if re.search(rf"(?<!\w){re.escape(zone)}(?!\w)", text)},
                  {TWELVE} if _OUT.search(before) else set(), here if len(here) == 1 else set()):
        if found & here:
            return next(iter(found & here)) if len(found & here) == 1 else UNSURE
    return UNSURE


def _whom(rows: Sequence[dict[str, Any]], place: Place) -> set[str]:
    """NPCs the line names, or the next ones before any other place."""
    for rank, row in enumerate(rows):
        spots = {spot for spot, _ in positions(row["t"])}
        if rank and (spots - {place} or MOVED.search("".join(run[0] for run in row["t"]))):
            return set()
        if names := {run[0] for run in row["t"] if len(run) > 1 and run[1] == "npc"}:
            return names
    return set()


MOVED = re.compile(r"^(?:Aller|Entrer|Sortir|Monter|Descendre|Passer|Prendre|Arriver|Traverser|Terminer)\b|téléport", re.I)


class _Reader:
    """Follows one step, line after line."""

    def __init__(self, world: str | None, here: Place | None, ahead: tuple[Any, str | None] | None, facts: Facts) -> None:
        self.world, self.here, self.ahead, self.facts = world, here, ahead, facts
        self.moved = False  # something read since the start may have changed the world

    def read(self, line: list[list[Any]]) -> None:
        text = "".join(run[0] for run in line)
        zones = named(text, self.facts)
        done, beside = "", set()
        for run in line:
            if len(run) > 1 and run[1] == "position":
                x, y = map(int, _AT.search(run[0]).groups())  # type: ignore[union-attr]
                self.moved |= bool((CROSSING if self.world == TWELVE else _LEAVING).search(done))
                told = run.pop() if len(run) > 2 else ""  # by the zaap that went there
                self.moved |= bool(told)
                world = told or self._of((x, y), zones)
                world = UNSURE if not told and world == TWELVE and beside & among((x, y), self.facts) else world
                if world != TWELVE:
                    beside.add(world)
                    run[:] = [label(x, y, UNSURE if world in zones else world), AWAY, world]
            done += run[0]
        self.moved |= bool((CROSSING if self.world == TWELVE else _LEAVING).search(done))

    def _of(self, place: Place, zones: set[str]) -> str:
        here = among(place, self.facts)
        if zones:
            return next(iter(zones & here)) if len(zones & here) == 1 else UNSURE
        if self.ahead and place == self.ahead[0] and (place != self.here or self.ahead[1] == self.world):
            return self.ahead[1] or UNSURE
        if here == {TWELVE}:
            return TWELVE
        if self.world and not self.moved and self.world in here:
            return self.world
        return UNSURE


def positions(line: list[list[Any]]) -> Iterator[tuple[Place, str]]:
    """The positions of a written line, each with its world."""
    for run in line:
        if len(run) > 1 and run[1] in ("position", AWAY):
            x, y = map(int, _AT.search(run[0]).groups())  # type: ignore[union-attr]
            yield (x, y), TWELVE if run[1] == "position" else run[2]


def misplaced(steps: Sequence[dict[str, Any]], source: Sequence[dict[str, Any]], facts: Facts) -> list[str]:
    """Copies that could lead to the wrong world, checked against the source labels and the game, not against the writer."""
    problems = []
    normal = witness.normal(source, facts)
    for index, (step, origin) in enumerate(zip(steps, source, strict=False)):
        where = f"étape {step['n']}"
        said = [(row.get("position") or {}) for row in source[index:index + 2]]
        by_zaap = {place_ for place_ in _said_positions(source[max(index - 1, 0):index + 1]) if any(_told_normal(row, place_, facts) for row in source[max(index - 1, 0):index + 1])}
        by_zaap |= _normal_zaaps(source[max(index - 1, 0):index + 1], facts)
        by_zaap |= {(row["position"]["x"], row["position"]["y"]) for row, ok in zip(source[index:index + 2], normal[index:index + 2], strict=True) if ok}
        seen = witness.met(origin, facts)
        if step["at"] and "world" not in step and seen and TWELVE not in seen | witness.asked(origin, facts):
            problems.append(f"{where} : le jeu place ce PNJ en {', '.join(WORLDS[key].name for key in sorted(seen))}, pas au Monde des Douze")
        if step["at"] and "world" not in step and tuple(step["at"]) not in by_zaap:
            problems += [f"{where} : {why}" for why in _wrong(tuple(step["at"]), said[:1], "", facts)]
        if step["at"] and step.get("world") and origin["position"]["world"] == TWELVE and among(tuple(step["at"]), facts) == {TWELVE}:
            problems.append(f"{where} : position du monde normal donnée ailleurs")
        before = ""
        for number, line in enumerate((*step["lines"], *step["tips"])):
            text = "".join(run[0] for run in line["t"])
            for place_, world in positions(line["t"]):
                if world == TWELVE:
                    problems += [] if place_ in facts.outside and (place_ in by_zaap or proof(step, number, place_, origin, facts) == TWELVE) else [f"{where} : {why}" for why in _wrong(place_, said, before + text[:text.find(f"[{place_[0]},")], facts)]
                    if among(place_, facts) & named(text, facts):
                        problems.append(f"{where} : [{place_[0]},{place_[1]}] copiée alors que la ligne nomme une dimension")
                elif world and place_ not in facts.world_maps.get(WORLDS[world].number, ()) and all(row.get("world") != world for row in said):
                    problems.append(f"{where} : [{place_[0]},{place_[1]}] n'existe pas en {WORLDS[world].name}")
            before += text + "\n"
    return problems


def _told_normal(step: dict[str, Any], place: Place, facts: Facts) -> bool:
    """The source itself goes there by a zaap, or names a zone of the World of the Twelve."""
    zone, way = _arrival(step, place, facts)
    return zone == TWELVE or way == "zaap"


def _normal_zaaps(steps: Sequence[dict[str, Any]], facts: Facts) -> set[Place]:
    """Zaaps the source takes in the World of the Twelve, and where it walks from them."""
    found: set[Place] = set()
    here: Place | None = None
    for fact in (fact for step in steps for action in step["actions"] for unit in action.get("units", ()) for fact in unit.get("path", ())):
        if fact["do"] in STOPS:
            named_ = facts.worlds_of(fact)  # "zaap of Bonta": its sewers have none, and only cities have zaapis
            here = facts.zaaps.get(stop_key(fact, here)) if TWELVE in named_ or fact["do"] == "zaapi" and not named_ else None
        elif fact["do"] == "walk" and here and fact["to"] in STEPS:
            here = here[0] + STEPS[fact["to"]][0] * fact["maps"], here[1] + STEPS[fact["to"]][1] * fact["maps"]
        elif fact["do"] != "at":
            here = None
        found |= {here} if here else set()
    return found


def _said_positions(steps: Sequence[dict[str, Any]]) -> set[Place]:
    return {tuple(fact["to"]) for step in steps for action in step["actions"] for unit in action.get("units", ())
            for fact in unit.get("path", ()) if fact["do"] == "at"}


def _wrong(place: Place, said: list[dict[str, Any]], before: str, facts: Facts) -> list[str]:
    """Why ``/travel`` to this place is not safe."""
    text = f"[{place[0]},{place[1]}]"
    if place not in facts.outside:
        return [f"{text} copiée alors que le monde normal n'a pas cette carte"]
    if among(place, facts) == {TWELVE}:
        return []
    if any((row.get("x"), row.get("y")) == place and row.get("world") == TWELVE for row in said):
        return []
    stands = said[0] if said else {}
    if (stands.get("world") == TWELVE or stands and among((stands["x"], stands["y"]), facts) == {TWELVE}) and not CROSSING.search(before):
        return []
    return [f"{text} copiée alors qu'elle existe aussi dans une dimension"]
