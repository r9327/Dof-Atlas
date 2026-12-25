"""Outdoor travel said once: the position to reach, ready for /travel.

The source spells the way ("Take the zaap, 2 maps up, 1 map left"). Outside, in
the World of the Twelve, the position is enough. The way is kept wherever
/travel does not work (a house, a cave, a dungeon, another world) and whenever
the arrival is not certain. This is the only thing Atlas leaves out of the
source; ``lost`` checks, on its own, that nothing else went with it.
"""
from __future__ import annotations

import copy
import itertools
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from tools.guide_atlas import arrivals, routes, worlds
from tools.guide_atlas.zaaps import STEPS, stop_key

if TYPE_CHECKING:
    from tools.guide_atlas.facts import Facts

Fact = dict[str, Any]
Place = tuple[int, int]
WORLD = "Douze"
WAY = frozenset({"walk", "zaap", "zaapi"})
# After these, a position no longer tells where one stands outside.
_INSIDE = frozenset({"enter", "enter_ref", "room", "through", "up", "down", "ride", "each_room", "next_map", "path_follow", "go", "first_rooms"})
# One room or two: walking whole maps from there means one is already out.
_ROOMS = frozenset({"maison", "taverne", "auberge", "boutique", "banque", "milice", "cabane", "tente", "bibliotheque", "epicerie", "bar",
                    "hotel_de_vente", "hotel_de_ville", "bureau", "eglise", "distillerie", "laboratoire", "forge", "etable", "ferme", "phare"})
_OPEN = frozenset({"bateau", "pont", "arche", "barge", "quai", "champ", "champs", "foret", "campement", "carte", "tyrolienne", "voilier"})
_EDGE = frozenset({"side", "furthest"})  # which edge of the map to cross
_MIN_ZAAP_PROOFS = 3


_STAIRS = frozenset({733383, 545571})  # "Monter les marches", "Descendre l'escalier"
_ENTERED = re.compile(r"Entrer dans (?:la |le |les |l'|une? )(grotte|mine|crypte|caverne|souterrain|terrier|tunnel|égouts)\b", re.I)


@dataclass
class Slot:
    """One fact of the step, and where it is written."""
    action: dict[str, Any]
    unit: dict[str, Any]
    fact: Fact
    following: list[dict[str, Any]] = field(default_factory=list)  # the actions after its own

    @property
    def stuck(self) -> bool:
        """The sentence around it was written by hand or read in part: it stays as it is."""
        alone = len(self.unit["path"]) == 1
        return bool(self.unit.get("hand") or self.unit.get("miss") or alone and "more" in self.unit)

    def _rank(self) -> int:
        return next(rank for rank, fact in enumerate(self.unit["path"]) if fact is self.fact)

    def drop(self) -> None:
        del self.unit["path"][self._rank()]
        if self.unit["path"]:
            return
        self.unit["gone"] = True
        units = self.action["units"]
        rest = [unit for unit in units[next(rank for rank, unit in enumerate(units) if unit is self.unit) + 1:] if not unit.get("gone") and not unit.get("advice")]
        when = self.unit.get("when", ())
        if not rest and "otherwise" in when:  # "otherwise go to [x,y]:" opens the way below, written one action a line
            when = ["otherwise"]
            rest = [unit for action in self.following for unit in action.get("units", ()) if unit.get("path") and not unit.get("gone") and not unit.get("advice")]
        if when and rest:
            rest[0]["when"] = [*when, *rest[0].get("when", ())]

    def replace(self, fact: Fact) -> None:
        self.unit["path"][self._rank()] = fact
        self.fact = fact

    def add(self, fact: Fact) -> None:
        self.unit["path"].insert(self._rank() + 1, fact)

    def move_after(self, slot: Slot, fact: Fact, alone: bool = False) -> None:
        """This fact goes behind another one, on the same line or on its own."""
        path, rank, units = slot.unit["path"], slot._rank() + 1, slot.action["units"]
        self.drop()
        if not alone:
            path.insert(rank, fact)
            return
        rest = path[rank:]
        del path[rank:]
        place = next(number for number, unit in enumerate(units) if unit is slot.unit) + 1
        units[place:place] = [{"path": [fact]}, *([{"path": rest}] if rest else [])]


def slots_of(step: dict[str, Any]) -> list[Slot]:
    return [Slot(action, unit, fact, step["actions"][rank + 1:]) for rank, action in enumerate(step["actions"]) for unit in action.get("units", ())
            if not unit.get("advice") for fact in unit.get("path", ())]


def walked(start: Place | None, facts: list[Fact], zaaps: dict[tuple[Any, ...], Place]) -> Place | None:
    """Where these moves lead, or None when one of them is not certain."""
    here = start
    for fact in facts:
        if fact["do"] == "zaap":
            here = tuple(fact["to"]) if fact.get("to") else zaaps.get(stop_key(fact, here))
        elif fact["do"] == "zaapi":
            here = zaaps.get(stop_key(fact, here))
        elif fact["do"] == "walk":
            way = STEPS.get(fact["to"])
            here = (here[0] + way[0] * fact["maps"], here[1] + way[1] * fact["maps"]) if here and way else None
    return here


def learn_zaaps(guides: Iterator[dict[str, Any]]) -> dict[tuple[Any, ...], Place]:
    """Zaap -> position, where the guides agree: "[x,y]: take this zaap, 2 maps up" gives it back."""
    seen: dict[tuple[Any, ...], Counter[Place]] = {}
    for guide in guides:
        for step in guide["steps"]:
            if (step.get("position") or {}).get("world") != WORLD:
                continue
            slots = slots_of(step)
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


def _way(slots: list[Slot], start: int) -> list[Slot]:
    """The moves that follow, up to the first other gesture."""
    out: list[Slot] = []
    for slot in slots[start:]:
        code = slot.fact["do"]
        if code in WAY or code == "exit" or code in _EDGE and out and out[-1].fact["do"] == "walk" and out[-1].unit is slot.unit:
            out.append(slot)
        else:
            break
    return out


def simplify(steps: list[dict[str, Any]], facts: Facts, quests: list[list[int]] | None = None) -> list[dict[str, Any]]:
    """The same steps, each certain outdoor way replaced by its arrival, each position said once.

    ``start`` marks a step that must open with its own position.
    """
    steps = copy.deepcopy(steps)
    known = worlds.of_steps(steps, facts)
    inside, last, climbed = "", None, None
    from_zaap: set[int] = set()
    for index, step in enumerate(steps):
        place = step.get("position")
        arrivals.past_doors(slots_of(step), arrivals.place_of(step))
        if arrivals.door_of_the_zaap(slots_of(step)):
            from_zaap.add(index)
        if not place or known[index] != WORLD:
            inside, last = "deep", None
            continue
        follow = steps[index + 1].get("position") if index + 1 < len(steps) else None
        after = (follow["x"], follow["y"]) if follow and known[index + 1] == WORLD else None
        if last not in (None, (place["x"], place["y"])) or climbed not in (None, (place["x"], place["y"])):
            inside = ""  # one travelled since
        reader = _Step(step, facts, inside, after)
        inside, last = reader.run(), reader.here
        climbed = (place["x"], place["y"]) if reader.climbed else None
    said = arrivals.Said()
    for index, step in enumerate(steps):
        here, after = arrivals.place_of(step), arrivals.place_of(steps[index + 1]) if index + 1 < len(steps) else None
        arrivals.quiet_quests(slots_of(step), quests[index] if quests else ())
        if index + 1 < len(steps) and known[index + 1] == WORLD and after in facts.outside and known[index] in (WORLD, "", None):  # /travel does not leave a dimension
            routes.shorten(slots_of(step), after)
        if index not in from_zaap:  # the zaap itself is no longer written by now
            arrivals.past_doors(slots_of(step), here, skis=True)
        arrivals.without_stops(slots_of(step), here, after, facts)
        arrivals.arrival_last(slots_of(step), here, after)
        arrivals.straight(slots_of(step), after, facts)
        arrivals.one_goal(slots_of(step))
        arrivals.past_the_inn(slots_of(step))
        if said.step(here, known[index], slots_of(step)):
            step["start"] = True
    for step in steps:
        _sweep(step)
    return steps


def _sweep(step: dict[str, Any]) -> None:
    """Take out what is no longer said; its picture goes to the next line of the step."""
    image = None
    for action in step["actions"]:
        if "units" not in action:
            continue
        left = [unit for unit in action["units"] if not unit.pop("gone", False)]
        if len(left) != len(action["units"]) and not left and action.get("image"):
            image = action["image"]
        action["units"] = left
        if image and left and "image" not in action:
            action["image"], image = image, None


class _Step:
    def __init__(self, step: dict[str, Any], facts: Facts, inside: str, after: Place | None) -> None:
        self.slots = slots_of(step)
        # "": outside; "room": a house; "deep": a cave, a dungeon, stairs, or unknown.
        self.step, self.facts, self.inside, self.after = step, facts, inside, after
        self.named = False  # just went in, in the game's own words
        self.climbed = False  # inside only because of stairs: the next position written is outdoors again
        self.starts_out = inside != "deep"  # the step starts at a written position, and nothing went in since
        self.here: Place | None = (step["position"]["x"], step["position"]["y"])

    def run(self) -> str:
        index = 0
        while index < len(self.slots):
            index = self._read(index)
        _sweep(self.step)
        return self.inside

    def _read(self, index: int) -> int:
        slot = self.slots[index]
        code = slot.fact["do"]
        written = tuple(slot.fact["to"]) if code == "at" else None
        way = _way(self.slots, index + (1 if written else 0))
        stop = index + (1 if written else 0) + len(way)
        if not any(row.fact["do"] in WAY for row in way):
            if written and self.named and self.slots[stop:stop + 1] and self.slots[stop].fact["do"] == "talk":
                slot.fact["arrive"] = True  # "Entrer dans la grotte", then who waits there: one is taken there, not to walk there
            self.named = False
            if code == "exit" or written and any(row.fact["do"] == "exit" for row in way):
                self.inside = ""
            if written:  # "[5,2] in this dimension: the way there": nobody stands there yet
                self.here = self.here if self.slots[stop:stop + 1] and arrivals.is_zone(self.slots[stop].fact) else written
                if self.slots[stop:stop + 1] and self.slots[stop].fact.get("name") in _STAIRS:
                    self.here = None  # the stairs are on the way there
            elif code in _INSIDE:
                self._goes_in(slot.fact)
            elif code == "named" and (entered := _ENTERED.match(self.facts.text(slot.fact["name"]))):
                self._goes_in({"do": "enter", "at": entered[1].casefold()})  # the game's own words: "Entrer dans la grotte."
                self.named = True
            elif code == "named" and slot.fact["name"] in _STAIRS and not self.inside:
                self.climbed = True
                self._goes_in({"do": "up"})  # upstairs or downstairs: maybe in a house nobody said one is in
            return max(stop, index + 1)
        if self._only_a_zaap(slot if written else None, way, stop):
            for row in way:
                self._drop(row)
            self.inside, self.here = "" if written else self.inside, written
            return stop
        moves = [row.fact for row in way]
        arrival = walked(self.here, moves, self.facts.zaaps)
        goal = self._goal(written, arrival, stop)
        leaves = any(fact["do"] in ("exit", "zaap", *(["zaapi"] if self.climbed else ())) for fact in moves)
        open_air = leaves or not self.inside or self.inside == "room" and written is not None and (
            written == arrival or self.starts_out)
        codes = [fact["do"] for fact in moves]
        start = list(itertools.takewhile(lambda code: code in ("walk", "exit"), codes))
        ends = [rank for rank, code in enumerate(start) if code == "exit" and "walk" in start[:rank]]
        if self.inside and not written and codes[len(start):] and "exit" not in start:
            ends = [len(start)]  # the zaap that takes one out
        way = way[max(ends, default=0):]  # what is walked before going out stays: it is walked inside
        if goal and open_air and self._clear(slot, way):
            self._replace(slot if written else None, way, goal)
        self.inside = "" if open_air else self.inside
        self.here = goal  # "[x,y]:" whose moves lead elsewhere: the rest of its list is not certain either
        return stop

    def _only_a_zaap(self, heading: Slot | None, way: list[Slot], stop: int) -> bool:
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
        if written and self.slots[stop:stop + 1] and self._boat(self.slots[stop].fact):
            return None  # the way so far leads to the boat
        if written and arrival != written and self._doors(stop):
            return None  # "[27,-88]: 1 map right, up the stairs": the stairs end there, they do not start there
        if written:
            return written if written in self.facts.outside and written in (arrival, confirmed) else None
        if arrival not in self.facts.outside or ahead is None and self.after not in (None, arrival):
            return None
        return arrival

    def _doors(self, stop: int) -> bool:
        """The step ends by walking to stairs, a passage, a portal."""
        return self.slots[stop - 1].fact["do"] == "walk" and stop < len(self.slots) and all(map(arrivals.is_door, self.slots[stop:]))

    def _boat(self, fact: Fact) -> bool:
        return fact["do"] == "ride" or self.facts.boards(fact)

    @staticmethod
    def _clear(heading: Slot, way: list[Slot]) -> bool:
        """Nothing important stays unread in the lines that would go."""
        return not any(slot.unit.get("miss") or slot.unit.get("hand") or slot.unit.get("when") and slot.fact["do"] in WAY for slot in (heading, *way))

    def _replace(self, heading: Slot | None, way: list[Slot], goal: Place) -> None:
        moves = [slot for slot in way if slot.fact["do"] != "exit"]
        # From inside, /travel does not start: the zaap stays the way out.
        kept_zaap = self.inside and way[0].fact["do"] == "zaap"
        moves = moves[1:] if kept_zaap else moves
        arrival: Fact = {"do": "at", "to": list(goal)}
        if not moves:
            if heading:
                self._drop(heading)
                path = way[-1].unit["path"]
                path.insert(next(rank for rank, fact in enumerate(path) if fact is way[-1].fact) + 1, arrival)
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
    def _drop(slot: Slot | None) -> None:
        if slot is None:
            return
        slot.unit["path"] = [fact for fact in slot.unit["path"] if fact is not slot.fact]
        if not slot.unit["path"]:
            slot.unit["gone"] = True


def lost(step: dict[str, Any], simple: dict[str, Any], facts: Facts, world: str | None = WORLD,
         told: frozenset[Place] = frozenset(), quests: tuple[int, ...] = (), after: Place | None = None) -> list[str]:
    """What the simplified step no longer says, or says wrongly, besides an outdoor way.

    ``told``: where the reader knows they stand; ``quests``: those the top bar names;
    ``after``: where the next step starts.
    """
    before, kept = [slot.fact for slot in slots_of(step)], [slot.fact for slot in slots_of(simple)]
    if before == kept:
        return []
    problems: list[str] = []
    ways = {*WAY, *_EDGE, "at", "reach"} if world == WORLD else {"zaap", "zaapi", "at", "reach"}
    named = [fact for fact in before if fact["do"] in ("quest", "quest_moves") and fact.get("quest") in quests]
    freed = [id(fact) for rank, fact in enumerate(before) if fact["do"] == "walk" and _from_zaap(before[:rank])]
    freed += [id(fact) for last, fact in pairwise(before) if arrivals.is_inn(last, fact)]
    road = routes.road(slots_of(step), after)
    passed = {tuple(slot.fact["to"]) for slot in road[1] if slot.fact["do"] == "at"} if road else set()
    out = next((slot for slot in road[1] if slot.fact["do"] == "exit"), None) if road else None
    freed += [id(slot.fact) for slot in road[1] if slot is not out] if road else []
    told_now = [fact for fact in kept if fact["do"] not in ways and fact not in named]
    orders = [[fact for fact in facts_in if fact["do"] not in ways and fact not in named]
              for facts_in in (before, arrivals.rotated(slots_of(step), after))]
    gaps = [_gap(told_now, order, freed) for order in orders]
    problems += [] if "" in gaps else [gaps[0]]
    said = {tuple(fact["to"]) for fact in kept if fact["do"] == "at"}
    known = dict.fromkeys(tuple(fact["to"]) for fact in before if fact["do"] == "at")
    problems += [f"position [{x},{y}] perdue" for x, y in known if (x, y) not in said | told | passed]
    reached = _reached(step, before, facts)
    if any(fact["do"] in ("zaap", "zaapi") and not stop_key(fact, (0, 0)) and "to" not in fact for fact in before):
        reached |= {*facts.zaaps.values()}  # named in a sentence written by hand
    problems += [f"position [{x},{y}] ajoutée" for x, y in said - {*known} if (x, y) not in reached or (x, y) != after and not facts.worlds_at((x, y))]
    stops = {stop_key(fact, (0, 0)) for fact in before if fact["do"] in ("zaap", "zaapi")}
    problems += ["lieu ajouté" for fact in kept if fact["do"] == "reach" and not stops & {stop_key({**fact, "do": way}, (0, 0)) for way in ("zaap", "zaapi")}]
    if len(before) - len(kept) > sum(fact["do"] in ways or fact in named or id(fact) in freed for fact in before):
        problems.append("trop d'actions retirées")
    return problems


def _gap(kept: list[Fact], order: list[Fact], freed: list[int]) -> str:
    """What stands between the written facts and this order of the source: only a freed way may be missing."""
    left = iter(order)
    for fact in kept:
        if any(id(row) not in freed for row in itertools.takewhile(lambda row, fact=fact: row != fact, left)):
            return "une action autre qu'un déplacement a changé"
    if any(id(row) not in freed for row in left) or len(kept) > len(order):
        return "une action autre qu'un déplacement a disparu"
    return ""


def _from_zaap(before: list[Fact]) -> bool:
    """Whole maps walked straight from a zaap: outdoors, whatever the world of the step."""
    last = next((fact for fact in reversed(before) if fact["do"] not in ("walk", *_EDGE)), None)
    return bool(last) and last["do"] in ("zaap", "zaapi")


def _reached(step: dict[str, Any], before: list[Fact], facts: Facts) -> set[Place]:
    """Every place the written moves of the source lead to; "[x,y]:" may announce the arrival of the moves below it."""
    here = arrivals.place_of(step)
    told: Place | None = None
    found = set()
    for fact, following in zip(before, [*before[1:], None], strict=True):
        if fact["do"] == "at":
            told = told if following and arrivals.is_zone(following) else tuple(fact["to"])
            continue
        if fact["do"] not in WAY:
            here, told = told or here, None
        here = walked(here, [fact], facts.zaaps)
        found |= {here} if here else set()
    return found
