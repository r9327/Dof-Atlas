"""Every position said once, where one goes there: no zaap to take, no line that repeats where one stands.

Runs after ``travel``, step after step. A zaap gives way to the position it leads
to. "[x,y]: go out, 2 maps left" becomes "go out, 2 maps left up to [x,y]". A step
that starts somewhere the guide has not just led to opens with a line of its own
(``START``). ``unsaid`` checks the written guide on its own.
"""
from __future__ import annotations

import itertools
import re
from collections.abc import Iterable, Mapping, Sequence
from typing import TYPE_CHECKING, Any

from app.modules.encyclopedia.services.guide_atlas_worlds import PLACE, TWELVE
from tools.ganymede_guides import hand
from tools.guide_atlas.words import SKIS, WATCHES
from tools.guide_atlas.zaaps import STEPS, STOPS, stop_key

if TYPE_CHECKING:
    from tools.guide_atlas.facts import Facts
    from tools.guide_atlas.travel import Slot

Fact = dict[str, Any]
Place = tuple[int, int]
START = "at"  # ID of the line "Aller en [x,y]" that opens a step
_AWAY = frozenset({"ride", "go", "next_map", "path_follow", "go_place", "reach"})  # one stands elsewhere after these, nobody knows where
_EDGE = frozenset({"side", "furthest"})
_ON_THE_WAY = STOPS | _AWAY | _EDGE | {"walk", "exit", "through", "up", "down", "enter", "enter_ref"}
_DOORS = frozenset({"named", "in_place", "surface"})  # a door, a stair, a passage: on the way only when nothing else follows
_THERE = frozenset({"front_ref", "group_fight", "solo_fight", "phrase", "run_guide"})  # said of the position itself
_GESTURES = frozenset({"say", "talk", "click", "ref", "place", "near", "stand"})  # what opens the way
_TELLS = frozenset({"quest", "quest_moves"})  # neither starts nor ends a quest


def place_of(step: dict[str, Any]) -> Place | None:
    place = step.get("position")
    return (place["x"], place["y"]) if place else None


def _at(fact: Fact) -> Place | None:
    return (fact["to"][0], fact["to"][1]) if fact["do"] == "at" else None


def _shift(facts: Iterable[Fact]) -> Place | None:
    """How far these facts walk; None when one of them leads nobody knows where."""
    x = y = 0
    for fact in facts:
        way = STEPS.get(str(fact.get("to"))) if fact["do"] == "walk" else (0, 0)
        if fact["do"] in _AWAY | STOPS or way is None:
            return None
        x, y = x + way[0] * fact.get("maps", 1), y + way[1] * fact.get("maps", 1)
    return x, y


def _is_stop(slot: Slot, facts: Facts) -> bool:
    """A zaap to take; a sentence written by hand for it alone gives way too."""
    if slot.fact["do"] not in STOPS:
        return False
    written = hand.table().get(slot.unit.get("hand", ""), "")
    if written.startswith("Prendre le zaap"):
        del slot.unit["hand"]
        names = {int(number) for number in re.findall(r"\{text:(\d+)\}", written)}
        zones = [zone for zone, row in facts.tables["subareas"].items() if row.get("nameId") in names]
        if zones:
            slot.replace({"do": slot.fact["do"], "subareas": zones})
    elif "{@} {@}" in written and "to" in slot.fact:  # "go to [x,y] (zaap: [a,b])"
        slot.unit["less"] = True
        slot.drop()
    return "hand" not in slot.unit


def without_stops(slots: list[Slot], here: Place | None, after: Place | None, facts: Facts) -> None:
    """Each run of zaaps and zaapis: dropped when the arrival is written, else its own position."""
    index = 0
    while index < len(slots):
        if not _is_stop(slots[index], facts):
            here = _at(slots[index].fact) or here
            index += 1
            continue
        first = index
        while index < len(slots) and _is_stop(slots[index], facts):
            index += 1
        chain, ahead = slots[first:index], [slot.fact["do"] for slot in slots[index:index + 2]]
        taken = _taken_later(slots, index, facts) if ahead[:1] == ["exit"] and "to" in chain[-1].fact else None
        if taken:
            _later(chain, taken)
            continue
        goal, near, base = None, here, None
        for slot in chain:
            known = slot.fact.get("to") or facts.zaaps.get(stop_key(slot.fact, near))
            goal = (known[0], known[1]) if known else None if stop_key(slot.fact, (0, 0)) else goal
            near = goal or near
            base = (slot, goal) if goal and slot is not chain[-1] else base
        worlds = [key for key in facts.worlds_of(chain[-1].fact) or facts.worlds_at(goal)] if goal else []
        world = {"world": worlds[0]} if len(worlds) == 1 else {}
        head = slots[first - 1] if first and _at(slots[first - 1].fact) else None
        turned = way_after([slot for slot in slots if any(fact is slot.fact for fact in slot.unit["path"])], after)  # its position goes to the end of the way: the zaap is where that way starts
        first_leg = bool(turned and (goal or base) and turned[0].fact is (head.fact if head else None) and _one_leg(slots[index:]))
        beside = head and ahead[:1] and ahead[0] not in _ON_THE_WAY and not first_leg and not facts.boards(slots[index].fact)
        told = ahead[:1] == ["at"] or ahead in (["exit", "at"], ["go_place", "at"]) or bool(beside)
        if told or not ahead and (head or after):
            if turned and not ahead and first and slots[first - 1].fact["do"] == "walk" and goal != after:
                _then_there(*turned[:2], chain[-1])
            crosses = any(slot.fact["do"] in {"ride", "through"} for slot in slots[index:])
            next_place = next((slot for slot in slots[index:index + 2] if _at(slot.fact)), None) if ahead[:1] in (["at"], ["exit"]) else None
            _name_world(next_place or (None if crosses else head), world, facts)
            for slot in chain:
                slot.drop()
            continue
        last = chain[-1]
        named = {key: last.fact[key] for key in ("subareas", "areas", "name", "at") if last.fact.get(key)}
        if goal:
            last.replace({"do": "at", "to": list(goal), "stop": True, **world, **({"first_leg": True} if first_leg and ahead[0] not in _ON_THE_WAY else {})})
        elif named:
            last.replace({"do": "reach", **named, **({"first_leg": True} if first_leg and ahead[0] not in _ON_THE_WAY else {})})
        elif not ahead:
            continue
        else:
            last.drop()
        here = goal
        kept = base[0] if base and not goal and last.fact["do"] == "reach" else None  # a zaap, then a zaapi whose stop is only named
        if kept and base:
            kept.replace({"do": "at", "to": list(base[1]), "stop": True, "first_leg": True})
        for slot in chain[:-1]:
            if slot is not kept:
                slot.drop()


def _then_there(heading: Slot, about: list[Slot], last: Slot) -> None:
    """One walks, then takes the zaap: the position, and the zone said of it, come last, on their own line."""
    zones = [slot for slot in about if is_zone(slot.fact)]
    for slot in zones:
        slot.drop()
    goal = {**heading.fact, "stop": True}
    heading.move_after(last, goal, alone=True)
    holder = next(unit for unit in last.action["units"] if any(fact is goal for fact in unit.get("path", ())))
    holder["path"] += [slot.fact for slot in zones]


def _one_leg(way: list[Slot]) -> bool:
    """From the zaap to the end of the way, no other position, no other zaap, no way out but that of the inn it stands in."""
    return not any(slot.fact["do"] in STOPS or _at(slot.fact) or slot.fact["do"] == "exit" and slot.fact.get("name") != _INN for slot in way)


def _taken_later(slots: list[Slot], index: int, facts: Facts) -> Slot | None:
    """"[x,y] (zaap: [a,b]): out, 4 maps right, a portal, the zaap": the zaap is taken where the way names it."""
    way = list(itertools.takewhile(lambda slot: slot.fact["do"] in (_ON_THE_WAY | _DOORS) - STOPS, slots[index:]))
    end = index + len(way)
    return slots[end] if end < len(slots) and slots[end].fact["do"] == "zaap" and _is_stop(slots[end], facts) else None


def _later(chain: list[Slot], taken: Slot) -> None:
    """"[x,y] (zaap: [a,b])", then "go out", then "the zaap": one goes out before taking it."""
    taken.replace({**taken.fact, "to": chain[-1].fact["to"]})
    for slot in chain:
        slot.drop()


def _name_world(slot: Slot | None, world: dict[str, str], facts: Facts) -> None:
    """The zaap that is no longer written told in which world the position is."""
    if slot and world and _at(slot.fact) and world["world"] in facts.worlds_at(_at(slot.fact)):
        slot.replace({**slot.fact, **world})


def arrival_last(slots: list[Slot], here: Place | None, after: Place | None) -> None:
    """"[x,y]: go out, 2 maps left": the way first, then where it ends."""
    if _through_doors(slots, after):
        return
    for index, heading in enumerate(slots):
        goal = _at(heading.fact)
        if goal is None or heading.fact.get("stop") or heading.stuck:
            here = goal or here
            continue
        way = []
        for slot in slots[index + 1:]:
            if slot.fact["do"] not in _ON_THE_WAY and not slot.fact.get("stop"):
                break
            way.append(slot)
        moves = [rank for rank, slot in enumerate(way) if slot.fact["do"] in _AWAY | {"walk"} or slot.fact.get("stop")]
        out = way[0] if way and way[0].fact["do"] == "exit" and not way[0].unit.get("hand") else None
        target = way[moves[-1]] if moves and _leads(goal, here, [slot.fact for slot in way], len(way) == len(slots) - index - 1, after) else None
        if target and not target.unit.get("hand"):
            while moves[-1] + 1 < len(way) and way[moves[-1] + 1].fact["do"] in _EDGE:  # "2 maps left, bottom edge"
                moves[-1] += 1
            heading.move_after(way[moves[-1]], {**heading.fact, "end": True})
        elif out and not moves:
            heading.move_after(out, heading.fact, alone=True)
        elif out:
            continue
        here = goal


def is_zone(fact: Fact) -> bool:
    """"[x,y] (Srambad)": where a position is, not a place to go to."""
    return fact["do"] == "in_place" and "at" not in fact


_INN = 848546  # "Taverne du Pandazaap": the zaap of Pandala stands inside
_INN_AT = (20, -29)


def is_inn(last: Fact, fact: Fact) -> bool:
    """The inn a zaap stands in: one goes out of it only when one took that zaap."""
    return last["do"] == "zaap" and fact["do"] == "exit" and fact.get("name") == _INN


_INDOORS = frozenset({"enter", "enter_ref", "room", "through", "up", "down"})


def name_the_inn(steps: list[dict[str, Any]], facts: Facts) -> list[dict[str, Any]]:
    """"Zaap of Pandala, go out": one goes out of the inn it stands in, unless the step left one in another place."""
    for step in steps:
        inside, last = False, None
        for fact in (fact for action in step["actions"] for unit in action.get("units", ()) for fact in unit.get("path", ())):
            if fact["do"] == "exit":
                if last and not inside and "name" not in fact and last["do"] == "zaap" and facts.zaaps.get(stop_key(last, None)) == _INN_AT:
                    fact["name"] = _INN
                inside = False
            inside, last = inside or fact["do"] in _INDOORS, fact
    return steps


def past_the_inn(slots: list[Slot]) -> None:
    """"Out of the inn, [x,y]" once the zaap is no longer written: the position is enough."""
    for last, slot, after in zip([None, *slots], slots, slots[1:], strict=False):
        if slot.fact["do"] == "exit" and slot.fact.get("name") == _INN and after.fact["do"] == "at" and not (last and last.fact["do"] in ("at", "zaap")):
            slot.drop()


def _rank(slot: Slot) -> int:
    return next(rank for rank, unit in enumerate(slot.action["units"]) if unit is slot.unit)


def _tips(slots: list[Slot]) -> int:
    return next((rank for rank, slot in enumerate(slots) if slot.unit.get("advice") or slot.fact.get("key") == "tips"), len(slots))


_LEADS_ON = frozenset({"through", "up", "down", "ride"})
_CROSSED = frozenset({"passage", "foret", "tunnel"})  # one enters it to come out on another map


def is_door(slot: Slot) -> bool:
    """Stairs, a ladder, a passage, a boat: one stands elsewhere once it is taken."""
    fact = slot.fact
    return fact["do"] in _LEADS_ON | _EDGE or fact["do"] == "enter" and fact.get("at") in _CROSSED or fact["do"] in ("named", "in_place") and not is_zone(fact)


def door_of_the_zaap(slots: list[Slot]) -> bool:
    """"[x,y] (zaap beside it), by the passage": the passage is taken from there, it does not lead there."""
    slots = slots[:_tips(slots)]
    found = next((rank for rank in range(len(slots) - 1, -1, -1) if _at(slots[rank].fact)), len(slots))
    rest = slots[found + 1:]
    left = list(itertools.dropwhile(lambda slot: slot.fact["do"] in STOPS, rest))
    return len(left) < len(rest) and bool(left) and all(is_door(slot) for slot in left)


def past_doors(slots: list[Slot], here: Place | None, skis: bool = False) -> None:
    """"[x,y]: up the stairs", said on another map: the stairs lead there, or come before the zaap that does."""
    slots = slots[:_tips(slots)]
    found = next((rank for rank in range(len(slots) - 1, -1, -1) if _at(slots[rank].fact)), None)
    if found is None or slots[found].stuck or slots[found].unit.get("when"):
        return
    heading, rest = slots[found], slots[found + 1:]
    here = next((place for slot in reversed(slots[:found]) if (place := _at(slot.fact))), here)
    sides = {id(slot) for slot, beside in itertools.pairwise(rest) if slot.fact["do"] == "exit" and beside.fact["do"] == "side"}  # "out on the left"
    doors = list(itertools.takewhile(lambda slot: is_door(slot) or id(slot) in sides or skis and slot.fact.get("item") in SKIS, rest))
    after = [slot.fact["do"] for slot in rest[len(doors):]]
    if not any(slot.fact["do"] not in _EDGE for slot in doors) or here in (None, _at(heading.fact)):
        return
    if after and (after[0] not in STOPS or {*after} - STOPS - _EDGE - {"walk"}):
        return
    heading.move_after(doors[-1], heading.fact if after else {**heading.fact, "arrive": True}, alone=True)


def way_after(slots: list[Slot], after: Place | None) -> tuple[Slot, list[Slot], list[Slot]] | None:
    """"[x,y] (zone), a fight starts there: door, 2 maps up": the position of the next step, what is said of it, its way."""
    slots = slots[:_tips(slots)]
    found = next((rank for rank in range(len(slots) - 1, -1, -1) if _at(slots[rank].fact) == after and not slots[rank].fact.keys() & {"stop", "end"}), None) if after else None
    if found is None or slots[found].stuck:
        return None
    heading, rest = slots[found], slots[found + 1:]
    about = list(itertools.takewhile(lambda slot: is_zone(slot.fact) or slot.fact["do"] == "surface" and slot.unit is heading.unit or slot.fact["do"] in _THERE or slot.fact["do"] == "ref" and "dungeon" in slot.fact, rest))
    way = rest[len(about):]
    codes = [slot.fact["do"] for slot in way]
    watch = codes and way[-1].fact.get("item") in WATCHES
    moved = codes and ({"walk", "at", "ride"} & {*codes} or codes[0] == "exit" or watch or codes[-1] == "say")
    ends = codes and (codes[-1] not in _GESTURES | {"at"} or watch or codes[-1] == "say" and {"ride", "through"} & {*codes})
    if not moved or not ends or any("miss" in slot.unit for slot in way):
        return None
    known = _ON_THE_WAY | _DOORS | _GESTURES | {"at"}
    if any(code not in known and not slot.fact.get("stop") for code, slot in zip(codes, way, strict=True)):
        return None
    return (heading, about, way) if about or {*codes} - {"walk"} - _EDGE else None


def _through_doors(slots: list[Slot], after: Place | None) -> bool:
    """The way to the next step is read before its position, whatever door it passes."""
    found = way_after(slots, after)
    if not found:
        return False
    heading, about, way = found
    last, goal = way[-1], heading.fact
    beside = [slot for slot in about if slot.unit is heading.unit]
    apart = list({id(slot.unit): slot for slot in about if slot.unit is not heading.unit}.values())
    for slot in beside:
        slot.drop()
    walking = next((slot.fact["do"] for slot in reversed(way) if slot.fact["do"] not in _EDGE), "") == "walk"
    if last.fact["do"] == "exit":
        heading.move_after(last, goal, alone=True)
    elif walking and not last.unit.get("hand"):
        heading.move_after(last, {**goal, "end": True})
    else:
        heading.move_after(last, {**goal, "arrive": True}, alone=True)
    holder, rank = next((unit, rank) for unit in last.action["units"][_rank(last):] for rank, fact in enumerate(unit.get("path", ())) if fact.get("to") == goal["to"])
    holder["path"][rank + 1:rank + 1] = [slot.fact for slot in beside]
    units = last.action["units"]
    place = next(number for number, unit in enumerate(units) if unit is holder) + 1
    for slot in apart:
        units.insert(place, {key: value for key, value in slot.unit.items()})
        slot.unit["path"], slot.unit["gone"] = [], True
        place += 1
    return True


def rotated(slots: list[Slot], after: Place | None) -> list[Fact]:
    """The facts in the order ``_through_doors`` gives them."""
    slots = [slot for slot in slots if slot.fact["do"] not in ("zaap", "zaapi")]  # gone when the way is turned
    found = way_after(slots, after)
    if not found:
        return [slot.fact for slot in slots]
    heading, about, way = found
    before = slots[:next(rank for rank, slot in enumerate(slots) if slot.fact is heading.fact)]
    return [slot.fact for slot in (*before, *way, heading, *about, *slots[_tips(slots):])]


def straight(slots: list[Slot], after: Place | None, facts: Facts) -> None:
    """From a zaap of the World of the Twelve, whole maps to a known place: that place is enough."""
    for index, stop in enumerate(slots):
        if not stop.fact.get("stop") or stop.fact.get("world") != TWELVE:
            continue
        way = list(itertools.takewhile(lambda slot: slot.fact["do"] in _EDGE | {"walk"}, slots[index + 1:]))
        end = slots[index + 1 + len(way)] if index + 1 + len(way) < len(slots) else None
        goal = _at(end.fact) if end and end.fact.get("end") else after if end is None else None
        start, shift = _at(stop.fact), _shift(slot.fact for slot in way)
        if not way or not goal or not start or not shift or (start[0] + shift[0], start[1] + shift[1]) != goal or goal not in facts.outside:
            continue
        if any(slot.stuck or slot.unit.get("when") for slot in way):
            continue
        for slot in (*way, *([end] if end else [])):
            slot.drop()
        stop.replace({"do": "at", "to": list(goal), "world": TWELVE})


def one_goal(slots: list[Slot]) -> None:
    """"[x,y] (zaap: [a,b])" whose way is not certain: the zaap is only a hint on how to reach [x,y]."""
    for heading, stop in zip(slots, slots[1:], strict=False):
        if _at(heading.fact) and not heading.fact.get("stop") and stop.fact.get("stop") and stop.unit is heading.unit:
            stop.drop()


def _leads(goal: Place, here: Place | None, way: list[Fact], last: bool, after: Place | None) -> bool:
    """The way written under a position ends there: it adds up, or the next step starts there after real moves."""
    stops = [rank for rank, fact in enumerate(way) if fact.get("stop")]
    start = _at(way[stops[-1]]) if stops else here
    shift = _shift(way[stops[-1] + 1:] if stops else way)
    if start and shift and start != goal and (start[0] + shift[0], start[1] + shift[1]) == goal:
        return True
    return last and after == goal and (shift != (0, 0) or start not in (None, goal))


def stays(unit: Mapping[str, Any]) -> bool:
    """"Still in the Voyagers' Outpost:" opens a step: the player is there already, nobody goes anywhere."""
    path = unit.get("path") or []
    return bool(unit.get("list")) and "miss" not in unit and len(path) == 1 and path[0]["do"] == "in_place" and "name" in path[0]


def quiet_quests(slots: list[Slot], quests: Sequence[int]) -> None:
    """The quest under way is in the top bar: a line only says which one starts or ends."""
    if len(set(quests)) != 1:
        return  # with several quests, the name tells which one the next lines are for
    for slot in slots:
        if slot.fact["do"] in _TELLS and slot.fact.get("quest") == quests[0] and not slot.stuck and "guide" not in slot.fact:
            slot.drop()


_WHOLE = frozenset({"run_guide", "complete", "end_quest"})  # another guide, a dungeon: one comes back from anywhere


class Said:
    """Follows the reader through the guide: where they stand, and whether the guide said it."""

    def __init__(self) -> None:
        self.here: Place | None = None
        self.before: tuple[Place | None, str | None] = (None, None)
        self.told = True
        self.read: Place | None = None
        self.moved = False  # a position was read since the last step started
        self.last: Slot | None = None

    def step(self, place: Place | None, world: str | None, slots: list[Slot]) -> bool:
        """Drop what repeats where one stands; True when the step must open with its position."""
        starts = False
        if place is not None:
            same = self.told and self.here == place and (self.moved or world == self.before[1])
            same = same or not self.moved and self.before == (place, world)
            if not same and self.here == place and self.last and self.last.fact["do"] in {"walk", *_EDGE} and not self.last.stuck:
                self.last.add({"do": "at", "to": list(place), "end": True})
                same = True
            opens = bool(slots) and _at(slots[0].fact) == place
            starts = not same and not opens and not (slots and stays(slots[0].unit))
            self.here = self.read = place
            self.told, self.moved, self.before = True, False, (place, world)
            if opens and not same:
                self.moved, slots = True, slots[1:]
        else:
            self._elsewhere()
        self._follow(slots, only=len(slots) == 1)
        return starts

    def _elsewhere(self) -> None:
        self.here, self.told = None, False

    def _follow(self, slots: list[Slot], only: bool) -> None:
        for slot in slots:
            goal, code = _at(slot.fact), slot.fact["do"]
            if goal:
                if goal == self.here and self.told and not only and not slot.stuck and slot.fact.get("world", self.before[1]) == self.before[1]:
                    slot.drop()
                self.here = self.read = goal
                self.told = self.moved = True
            elif code == "walk" and self.here:
                shift = _shift([slot.fact])
                self.here = (self.here[0] + shift[0], self.here[1] + shift[1]) if shift else None
                self.told = self.here is not None and self.here == self.read
            elif code in _AWAY | STOPS or code in _WHOLE:
                self._elsewhere()
        self.last = slots[-1] if slots else None


def unsaid(steps: Sequence[dict[str, Any]]) -> list[str]:
    """Steps whose position the player never reads: neither on arrival nor in the step."""
    problems = []
    here: Place | None = None
    for step in steps:
        place = tuple(step["at"]) if step["at"] else None
        read = [(int(x), int(y)) for line in step["lines"] if not line["t"][0][0].startswith("Conseil")
                for run in line["t"] for x, y in PLACE.findall(run[0])]
        stayed = any("".join(run[0] for run in line["t"]).startswith("Rester dans ") for line in step["lines"][:1])
        if place and here != place and place not in read[:1] and not stayed:
            problems.append(f"étape {step['n']} : position [{place[0]},{place[1]}] jamais dite")
        here = read[-1] if read else place or here
    return problems


__all__ = ["START", "Said", "arrival_last", "is_zone", "place_of", "quiet_quests", "rotated", "stays", "straight", "unsaid", "without_stops"]
