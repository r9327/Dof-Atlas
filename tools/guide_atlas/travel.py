"""Outdoor travel said once: the position to reach, ready for /travel.

The source spells the way ("Take the zaap, 2 maps up, 1 map left"). Outside, in
the World of the Twelve, the position is enough. The way is kept wherever
/travel does not work (a house, a cave, a dungeon, another world) and whenever
the arrival is not certain. This is the only thing Atlas leaves out of the
source; ``lost`` checks, on its own, that nothing else went with it.
"""
from __future__ import annotations

import copy
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from tools.guide_atlas import worlds

if TYPE_CHECKING:
    from tools.guide_atlas.facts import Facts

Fact = dict[str, Any]
Place = tuple[int, int]
WORLD = "Douze"
WAY = frozenset({"walk", "zaap", "zaapi"})
_MOVES = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0), "up-left": (-1, -1), "up-right": (1, -1),
          "down-left": (-1, 1), "down-right": (1, 1), "top": (0, -1), "bottom": (0, 1)}
# After these, a position no longer tells where one stands outside.
_INSIDE = frozenset({"enter", "enter_ref", "room", "through", "up", "down", "ride", "each_room", "next_map", "path_follow", "go", "first_rooms"})
# One room or two: walking whole maps from there means one is already out.
_ROOMS = frozenset({"maison", "taverne", "auberge", "boutique", "banque", "milice", "cabane", "tente", "bibliotheque", "epicerie", "bar",
                    "hotel_de_vente", "hotel_de_ville", "bureau", "eglise", "distillerie", "laboratoire", "forge", "etable", "ferme", "phare"})
_OPEN = frozenset({"bateau", "pont", "arche", "barge", "quai", "champ", "champs", "foret", "campement", "carte", "tyrolienne", "voilier"})
_EDGE = frozenset({"side", "furthest"})  # which edge of the map to cross
_MIN_ZAAP_PROOFS = 3


@dataclass
class _Slot:
    """One fact of the step, and where it is written."""
    action: dict[str, Any]
    unit: dict[str, Any]
    fact: Fact


def _slots(step: dict[str, Any]) -> list[_Slot]:
    return [_Slot(action, unit, fact) for action in step["actions"] for unit in action.get("units", ())
            if not unit.get("advice") for fact in unit.get("path", ())]


def stop_key(fact: Fact, near: Place | None) -> tuple[Any, ...]:
    """A zaap by its place; a zaapi by its place and its city (Bonta north, Brâkmar south)."""
    named = tuple((key, tuple(fact[key]) if isinstance(fact[key], list) else fact[key])
                  for key in ("subareas", "areas", "name", "at") if fact.get(key))
    if not named:
        return ()
    return named if fact["do"] == "zaap" else (*named, "north" if near and near[1] < 0 else "south") if near else ()


def walked(start: Place | None, facts: list[Fact], zaaps: dict[tuple[Any, ...], Place]) -> Place | None:
    """Where these moves lead, or None when one of them is not certain."""
    here = start
    for fact in facts:
        if fact["do"] == "zaap":
            here = tuple(fact["to"]) if fact.get("to") else zaaps.get(stop_key(fact, here))
        elif fact["do"] == "zaapi":
            here = zaaps.get(stop_key(fact, here))
        elif fact["do"] == "walk":
            way = _MOVES.get(fact["to"])
            here = (here[0] + way[0] * fact["maps"], here[1] + way[1] * fact["maps"]) if here and way else None
    return here


def learn_zaaps(guides: Iterator[dict[str, Any]]) -> dict[tuple[Any, ...], Place]:
    """Zaap -> position, where the guides agree: "[x,y]: take this zaap, 2 maps up" gives it back."""
    seen: dict[tuple[Any, ...], Counter[Place]] = {}
    for guide in guides:
        for step in guide["steps"]:
            if (step.get("position") or {}).get("world") != WORLD:
                continue
            slots = _slots(step)
            for index, slot in enumerate(slots):
                if slot.fact["do"] != "at":
                    continue
                way = [row.fact for row in _way(slots, index + 1)]
                last = max((rank for rank, fact in enumerate(way) if fact["do"] in ("zaap", "zaapi")), default=-1)
                shift = walked((0, 0), way[last + 1:], {}) if last >= 0 and "to" not in way[last] else None
                key = stop_key(way[last], slot.fact["to"]) if shift else ()
                if shift and key:
                    to = slot.fact["to"]
                    seen.setdefault(key, Counter())[to[0] - shift[0], to[1] - shift[1]] += 1
    found = {}
    for key, places in seen.items():
        place, proofs = places.most_common(1)[0]
        if proofs >= _MIN_ZAAP_PROOFS and proofs * 2 > sum(places.values()):
            found[key] = place
    return found


def _way(slots: list[_Slot], start: int) -> list[_Slot]:
    """The moves that follow, up to the first other gesture."""
    out: list[_Slot] = []
    for slot in slots[start:]:
        code = slot.fact["do"]
        if code in WAY or code == "exit" or code in _EDGE and out and out[-1].fact["do"] == "walk" and out[-1].unit is slot.unit:
            out.append(slot)
        else:
            break
    return out


def simplify(steps: list[dict[str, Any]], facts: Facts) -> list[dict[str, Any]]:
    """The same steps, each certain outdoor way replaced by its arrival."""
    steps = copy.deepcopy(steps)
    known = worlds.of_steps(steps, facts)
    inside, last = "", None
    for index, step in enumerate(steps):
        place = step.get("position")
        if not place or known[index] != WORLD:
            inside, last = "deep", None
            continue
        follow = steps[index + 1].get("position") if index + 1 < len(steps) else None
        after = (follow["x"], follow["y"]) if follow and known[index + 1] == WORLD else None
        if last not in (None, (place["x"], place["y"])):
            inside = ""  # one travelled since
        reader = _Step(step, facts, inside, after)
        inside, last = reader.run(), reader.here
    return steps


class _Step:
    def __init__(self, step: dict[str, Any], facts: Facts, inside: str, after: Place | None) -> None:
        self.slots = _slots(step)
        # "": outside; "room": a house; "deep": a cave, a dungeon, stairs, or unknown.
        self.step, self.facts, self.inside, self.after = step, facts, inside, after
        self.starts_out = inside != "deep"  # the step starts at a written position, and nothing went in since
        self.here: Place | None = (step["position"]["x"], step["position"]["y"])

    def run(self) -> str:
        index = 0
        while index < len(self.slots):
            index = self._read(index)
        for action in self.step["actions"]:
            if "units" in action:
                action["units"] = [unit for unit in action["units"] if not unit.pop("gone", False)]
        return self.inside

    def _read(self, index: int) -> int:
        slot = self.slots[index]
        code = slot.fact["do"]
        written = tuple(slot.fact["to"]) if code == "at" else None
        way = _way(self.slots, index + (1 if written else 0))
        stop = index + (1 if written else 0) + len(way)
        if not any(row.fact["do"] in WAY for row in way):
            if code == "exit" or written and any(row.fact["do"] == "exit" for row in way):
                self.inside = ""
            if written:
                if not any(row.fact["do"] in WAY for row in self.slots[stop:]):
                    self._exit_first(slot, way)
                self.here = written
            elif code in _INSIDE:
                self._goes_in(slot.fact)
            return max(stop, index + 1)
        if self._only_a_zaap(slot if written else None, way, stop):
            for row in way:
                self._drop(row)
            self.inside, self.here = "" if written else self.inside, written
            return stop
        moves = [row.fact for row in way]
        arrival = walked(self.here, moves, self.facts.zaaps)
        goal = self._goal(written, arrival, stop)
        leaves = any(fact["do"] in ("exit", "zaap") for fact in moves)
        open_air = leaves or not self.inside or self.inside == "room" and written is not None and (
            written == arrival or self.starts_out)
        if goal and open_air and self._clear(slot, way):
            self._replace(slot if written else None, way, goal)
        self.inside = "" if open_air else self.inside
        self.here = goal  # "[x,y]:" whose moves lead elsewhere: the rest of its list is not certain either
        return stop

    def _only_a_zaap(self, heading: _Slot | None, way: list[_Slot], stop: int) -> bool:
        """The zaap on the way to a written position: "[x,y] (zaap: [a,b])" or "take the zaap, go to [x,y]"."""
        if any(row.fact["do"] != "zaap" for row in way) or not self._clear(way[0], way):
            return False
        if heading:
            return len(way) == 1 and way[0].action is heading.action and "to" in way[0].fact and tuple(heading.fact["to"]) in self.facts.outside
        if self.inside:
            return False
        ahead = next((slot for slot in self.slots[stop:] if slot.fact["do"] not in ("go_place", "in_place")), None)
        return bool(ahead and ahead.action is way[-1].action and ahead.fact["do"] == "at" and tuple(ahead.fact["to"]) in self.facts.outside)

    def _goes_in(self, fact: Fact) -> None:
        place = str(fact.get("at") or "")
        self.starts_out = False
        if fact["do"] == "enter" and (place in _ROOMS or place.startswith("atelier")):
            self.inside = self.inside or "room"
            return
        # A boat or a bridge leads to another place, but in the open.
        # Through a passage, one may be out or in: only a way that ends exactly where it is written counts.
        unsure = "room" if fact["do"] in ("through", "go", "next_map", "path_follow") and self.inside != "deep" else "deep"
        self.inside = "" if fact["do"] == "ride" or place in _OPEN else unsure
        if fact["do"] != "enter":
            self.here = None

    def _goal(self, written: Place | None, arrival: Place | None, stop: int) -> Place | None:
        """The arrival when it is certain: an outdoor map of the game, and nothing says otherwise."""
        ahead = next((slot.fact for slot in self.slots[stop:] if slot.fact["do"] in {"at", "exit", *WAY, *_INSIDE}), None)
        confirmed = tuple(ahead["to"]) if ahead and ahead["do"] == "at" else self.after if ahead is None else None
        if written:
            return written if written in self.facts.outside and written in (arrival, confirmed) else None
        if arrival not in self.facts.outside or ahead is None and self.after not in (None, arrival):
            return None
        return arrival

    @staticmethod
    def _clear(heading: _Slot, way: list[_Slot]) -> bool:
        """Nothing important stays unread in the lines that would go."""
        return not any(slot.unit.get("miss") or slot.unit.get("hand") or slot.unit.get("when") and slot.fact["do"] in WAY for slot in (heading, *way))

    def _replace(self, heading: _Slot | None, way: list[_Slot], goal: Place) -> None:
        moves = [slot for slot in way if slot.fact["do"] != "exit"]
        # From inside, /travel does not start: the zaap stays the way out.
        kept_zaap = self.inside and way[0].fact["do"] == "zaap"
        moves = moves[1:] if kept_zaap else moves
        arrival: Fact = {"do": "at", "to": list(goal)}
        if not moves:
            self._drop(heading)
            way[-1].unit["path"].append(arrival)
            return
        target = moves[0]
        place = next(rank for rank, fact in enumerate(target.unit["path"]) if fact is target.fact)
        target.unit["path"][place] = arrival
        target.unit.pop("more", None)
        for slot in moves[1:]:
            self._drop(slot)
        if heading:
            if heading.unit.get("when") and way[0].unit is not heading.unit:
                way[0].unit["when"] = [*heading.unit["when"], *way[0].unit.get("when", ())]
            self._drop(heading)
            image = heading.action.get("image")
            if image and not heading.action["units"][0].get("path") and "image" not in target.action:
                target.action["image"] = image

    @staticmethod
    def _drop(slot: _Slot | None) -> None:
        if slot is None:
            return
        slot.unit["path"] = [fact for fact in slot.unit["path"] if fact is not slot.fact]
        if not slot.unit["path"]:
            slot.unit["gone"] = True

    @staticmethod
    def _exit_first(heading: _Slot, way: list[_Slot]) -> None:
        """"Go to [x,y]: exit": one leaves the house before travelling."""
        if not way or way[-1].unit is heading.unit or len(heading.unit["path"]) > 1 or heading.unit.get("miss") or heading.unit.get("hand") or way[-1].unit.get("hand"):
            return
        way[-1].unit["path"].append(heading.fact)
        heading.unit["gone"] = True


def lost(step: dict[str, Any], simple: dict[str, Any], facts: Facts, world: str | None = WORLD) -> list[str]:
    """What the simplified step no longer says, or says wrongly, besides an outdoor way."""
    before, after = [slot.fact for slot in _slots(step)], [slot.fact for slot in _slots(simple)]
    if before == after:
        return []
    if world != WORLD:
        return ["déplacement retiré hors du Monde des Douze"]
    problems = []
    gestures = [[fact for fact in rows if fact["do"] not in {*WAY, *_EDGE, "at"}] for rows in (before, after)]
    if gestures[0] != gestures[1]:
        problems.append("une action autre qu'un déplacement a changé")
    said = {tuple(fact["to"]) for fact in after if fact["do"] == "at"}
    problems += [f"position [{x},{y}] perdue" for x, y in dict.fromkeys(tuple(fact["to"]) for fact in before if fact["do"] == "at") if (x, y) not in said]
    known = {tuple(fact["to"]) for fact in before if fact["do"] == "at"}
    reached = _reached(step, before, facts)
    problems += [f"position [{x},{y}] ajoutée" for x, y in said - known if (x, y) not in reached or (x, y) not in facts.outside]
    if len(before) - len(after) > sum(fact["do"] in {*WAY, *_EDGE, "at"} for fact in before):
        problems.append("trop d'actions retirées")
    return problems


def _reached(step: dict[str, Any], before: list[Fact], facts: Facts) -> set[Place]:
    """Every place the written moves of the source lead to; "[x,y]:" may announce the arrival of the moves below it."""
    here: Place | None = (step["position"]["x"], step["position"]["y"])
    told: Place | None = None
    found = set()
    for fact in before:
        if fact["do"] == "at":
            told = tuple(fact["to"])
            continue
        if fact["do"] not in WAY:
            here, told = told or here, None
        here = walked(here, [fact], facts.zaaps)
        found |= {here} if here else set()
    return found
