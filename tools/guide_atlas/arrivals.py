"""Every position said once, where one goes there: no zaap to take, no line that repeats where one stands.

Runs after ``travel``, step after step. A zaap gives way to the position it leads
to. "[x,y]: go out, 2 maps left" becomes "go out, 2 maps left up to [x,y]". A step
that starts somewhere the guide has not just led to opens with a line of its own
(``START``). ``unsaid`` checks the written guide on its own.
"""
from __future__ import annotations

import itertools
import re
from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING, Any

from app.modules.encyclopedia.services.guide_atlas_worlds import PLACE, TWELVE
from tools.ganymede_guides import hand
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
        goal, near = None, here
        for slot in chain:
            known = slot.fact.get("to") or facts.zaaps.get(stop_key(slot.fact, near))
            goal = (known[0], known[1]) if known else None if stop_key(slot.fact, (0, 0)) else goal
            near = goal or near
        worlds = [key for key in facts.worlds_of(chain[-1].fact) or facts.worlds_at(goal)] if goal else []
        world = {"world": worlds[0]} if len(worlds) == 1 else {}
        head = slots[first - 1] if first and _at(slots[first - 1].fact) else None
        told = ahead[:1] == ["at"] or ahead in (["exit", "at"], ["go_place", "at"]) or bool(head and ahead[:1] and ahead[0] not in _ON_THE_WAY)
        if told or not ahead and (head or after):
            crosses = any(slot.fact["do"] in {"ride", "through"} for slot in slots[index:])
            next_place = next((slot for slot in slots[index:index + 2] if _at(slot.fact)), None) if ahead[:1] in (["at"], ["exit"]) else None
            _name_world(next_place or (None if crosses else head), world, facts)
            for slot in chain:
                slot.drop()
            continue
        last = chain[-1]
        named = {key: last.fact[key] for key in ("subareas", "areas", "name", "at") if last.fact.get(key)}
        if goal:
            last.replace({"do": "at", "to": list(goal), "stop": True, **world})
        elif named:
            last.replace({"do": "reach", **named})
        elif not ahead:
            continue
        else:
            last.drop()
        here = goal
        for slot in chain[:-1]:
            slot.drop()


def _name_world(slot: Slot | None, world: dict[str, str], facts: Facts) -> None:
    """The zaap that is no longer written told in which world the position is."""
    if slot and world and _at(slot.fact) and world["world"] in facts.worlds_at(_at(slot.fact)):
        slot.replace({**slot.fact, **world})


def arrival_last(slots: list[Slot], here: Place | None, after: Place | None) -> None:
    """"[x,y]: go out, 2 maps left": the way first, then where it ends."""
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
    return last and after == goal and shift != (0, 0)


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
            starts = not same and not opens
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
        if place and here != place and place not in read[:1]:
            problems.append(f"étape {step['n']} : position [{place[0]},{place[1]}] jamais dite")
        here = read[-1] if read else place or here
    return problems


__all__ = ["START", "Said", "arrival_last", "place_of", "quiet_quests", "straight", "unsaid", "without_stops"]
