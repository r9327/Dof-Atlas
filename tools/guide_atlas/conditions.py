"""What the game asks before each quest, against what the guide did or said before it.

Each start condition of a quest is met by an earlier step, said by the header,
or found missing: the header then says it. A quest the guide starts before one
the game asks first blocks the guide. A code the repository cannot read is kept
as unknown, never guessed.
"""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from tools.guide_atlas.facts import Facts

MET, SAID, CHOICE, UNKNOWN, UNSAID, TOO_EARLY = range(6)
Place = tuple[int, int]  # step, line
Atom = dict[str, Any]
_NEVER: Place = (10**6, 0)
_BEGINS = re.compile(r"(?<!à )commenc(?:er|ée?|é) ?(?:la quête|:)?[^.]{0,30}$", re.I)
_ENDS = re.compile(r"termin(?:er|ée?|é) ?(?:la quête|:)?[^.]{0,30}$", re.I)
INNER_TYPES = frozenset({31, 203})  # item_types.id: states and unseen objects
_LISTS = frozenset({"prepare", "mention", "do_quest", "follow_guide"})  # names a quest, does nothing for it


@dataclass
class Story:
    """When a guide begins and ends each quest, and what it names, in the order it is read."""

    begun: dict[int, Place] = field(default_factory=dict)
    ended: dict[int, list[Place]] = field(default_factory=lambda: defaultdict(list))
    seen: dict[int, list[Place]] = field(default_factory=lambda: defaultdict(list))
    named: dict[tuple[str, int], Place] = field(default_factory=dict)

    def starts(self, quest: int) -> Place:
        """The line that begins it; a quest never said to begin starts with its first gesture."""
        return self.begun.get(quest) or (self.seen.get(quest) or [_NEVER])[0]

    def done_before(self, quest: int, place: Place) -> bool:
        """Its end, or for a quest whose end is not told, its last step."""
        ends = self.ended.get(quest) or self.seen.get(quest, ())[-1:]
        return any(end <= place for end in ends)


def story(steps: list[dict[str, Any]], solved: list[dict[str, Any]]) -> Story:
    told = Story()
    for step, facts in zip(steps, solved, strict=True):
        rows = {int(found[1]): rank for rank, line in reversed([*enumerate(step["lines"])]) if (found := re.match(r"a(\d+)", line["id"]))}
        for action in facts["actions"]:
            quest = action.get("quest") or {}
            if quest.get("status") == "resolved" and action["type"] not in _LISTS:
                place = (step["n"], max((rank for number, rank in rows.items() if number <= action["n"]), default=0))
                told.seen[quest["id"]].append(place)
                if action["type"] == "quest_end":
                    told.ended[quest["id"]].append(place)
        for rank, line in enumerate(step["lines"]):
            before = ""
            for run in line["t"]:
                if len(run) == 3:
                    told.named.setdefault((run[1], run[2]), (step["n"], rank))
                    if run[1] == "quest" and _BEGINS.search(before):
                        told.begun.setdefault(run[2], (step["n"], rank))
                    elif run[1] == "quest" and _ENDS.search(before) and "avoir terminé" not in before.casefold():
                        told.ended[run[2]].append((step["n"], rank))
                before += run[0]
    return told


class Conditions:
    """The start conditions of every quest of one guide."""

    def __init__(self, guide_header: dict[str, Any], steps: list[dict[str, Any]], solved: list[dict[str, Any]], facts: Facts) -> None:
        self.facts, self.story = facts, story(steps, solved)
        needs, bring = guide_header["prerequisites"], guide_header["preparation"]
        self.needs = needs
        self.told = {(run[1], run[2]) for row in (*needs["told"], *bring["notes"]) for run in row["t"] if len(run) == 3}
        self.told |= {("quest", row["id"]) for row in needs["quests"]}
        self.told |= {("quest", quest) for row in needs["one_of"] for quest in row["quests"]}
        self.told |= {("item", row["id"]) for row in bring["items"]}
        self.succeeded = {row["id"] for row in needs["achievements"]}

    def of(self, quest: int) -> tuple[Place, list[tuple[int, Atom]]]:
        """Where the guide begins the quest, and the conditions of its easiest way in, with their state."""
        place = self.story.starts(quest)
        ways = [[(self._state(atom, quest, place), atom) for atom in branch]
                for branch in self.facts.quests[quest]["requires"].get("any_of", ())]
        if not ways:
            return place, [(UNKNOWN, {"kind": "unmapped", "value": self.facts.quests[quest]["requires"].get("raw", "")})]
        return place, min(ways, key=lambda way: (max((state for state, _ in way), default=MET), sum(state for state, _ in way)))

    def _state(self, atom: Atom, quest: int, place: Place) -> int:
        reader = getattr(self, f"_{atom['kind']}", None)
        return reader(atom, quest, place) if reader else UNKNOWN

    def _level(self, atom: Atom, _quest: int, _place: Place) -> int:
        asked = atom["value"] + (atom["op"] == ">")
        shown = max([(self.needs["level"] or {}).get("value", 0), *(row.get("level", 0) for row in self.needs["told"])])
        return SAID if atom["op"] == "<" or shown >= asked else UNSAID

    def _quest_done(self, atom: Atom, _quest: int, place: Place) -> int:
        other = atom["id"]
        if atom["op"] == "!=":
            return CHOICE if self.story.done_before(other, place) else MET
        if ("quest", other) in self.told:
            return SAID
        if self.story.done_before(other, place):
            return MET
        if self.story.starts(other) != _NEVER:
            return TOO_EARLY
        return SAID if self.story.named.get(("quest", other), _NEVER) <= place else UNSAID

    def _quest_active(self, atom: Atom, _quest: int, place: Place) -> int:
        if atom["op"] == "!=":
            return MET
        return self._under_way(atom["id"], place)

    def _quest_objective(self, atom: Atom, _quest: int, place: Place) -> int:
        owner = (self.facts.objectives.get(atom["id"]) or {}).get("quest")
        return self._under_way(owner, place) if owner else UNKNOWN

    def _under_way(self, other: int, place: Place) -> int:
        if self.story.starts(other) <= place:
            return MET
        if ("quest", other) in self.told or self.story.named.get(("quest", other), _NEVER) <= place:
            return SAID
        return TOO_EARLY if self.story.starts(other) != _NEVER else UNSAID

    def _item(self, atom: Atom, _quest: int, place: Place) -> int:
        key = ("item", atom["id"])
        if atom["op"] == "!=" or self.story.named.get(key, _NEVER) <= place:
            return MET
        if key in self.told:
            return SAID
        return UNKNOWN if self._given(atom["id"]) else UNSAID

    def _given(self, item: int) -> bool:
        """An object of a quest, or a state written as an object: the game gives it, no one brings it."""
        return self.facts.is_quest_item(item) or self.facts.item_type(item) in INNER_TYPES

    def _achievement(self, atom: Atom, _quest: int, _place: Place) -> int:
        return SAID if atom["op"] == "!=" or atom["id"] in self.succeeded else UNSAID

    def _alignment(self, atom: Atom, _quest: int, _place: Place) -> int:
        shown = {row["side"]: row["rank"] or 0 for row in self.needs["alignments"]}
        said = atom["value"] in shown if atom.get("code") == "Ps" else max(shown.values(), default=0) >= int(atom["value"])
        return SAID if atom["op"] == "!=" or atom["value"] == 0 or said else UNSAID

    def _job(self, atom: Atom, _quest: int, _place: Place) -> int:
        return SAID if ("job", str(atom["value"])) in {("job", row.get("job")) for row in self.needs["told"]} else UNSAID

    def _map(self, atom: Atom, quest: int, _place: Place) -> int:
        """The map the quest starts on is where its first line sends you."""
        return MET if any(start["map"] == atom["id"] for start in self.facts.quests[quest].get("start", ())) else UNKNOWN

    def rows(self) -> Iterator[tuple[int, Place, int, Atom]]:
        for quest in sorted({*self.story.seen, *self.story.begun}):
            if quest in self.facts.quests:
                place, way = self.of(quest)
                for state, atom in way:
                    yield quest, place, state, atom


def announce(guide_header: dict[str, Any], steps: list[dict[str, Any]], solved: list[dict[str, Any]], facts: Facts) -> None:
    """Write in the header each condition of the game nothing says yet."""
    needs = guide_header["prerequisites"]
    done: dict[int, list[int]] = defaultdict(list)
    active: dict[int, tuple[Place, int]] = {}
    items: dict[int, tuple[Place, list[int]]] = {}
    levels: dict[int, tuple[Place, int]] = {}
    jobs: dict[str, tuple[Place, list[int]]] = {}
    for quest, place, state, atom in Conditions(guide_header, steps, solved, facts).rows():
        if state != UNSAID:
            continue
        if atom["kind"] == "quest_done":
            done[atom["id"]].append(quest)
        elif atom["kind"] in ("quest_active", "quest_objective"):
            owner = atom["id"] if atom["kind"] == "quest_active" else facts.objectives[atom["id"]]["quest"]
            active.setdefault(owner, (place, quest))
        elif atom["kind"] == "item":
            if not any(atom["id"] in listed for _, listed in items.values()):
                items.setdefault(quest, (place, []))[1].append(atom["id"])
        elif atom["kind"] == "level":
            levels[quest] = (place, atom["value"] + (atom["op"] == ">"))
        elif atom["kind"] == "job":
            jobs.setdefault(str(atom["value"]), (place, []))[1].append(quest)
    needs["quests"] += [{"id": quest, "name": facts.name("quests", quest) or None, "for": sorted(users)} for quest, users in done.items()]
    needs["quests"].sort(key=lambda row: row["id"])
    needs["told"] += [{"step": place[0], "t": [["Avoir déjà commencé la quête "], _link(facts, owner), [", pour "], _link(facts, quest)]}
                      for owner, (place, quest) in active.items()]
    for quest, (place, wanted) in items.items():
        named = [part for item in wanted for part in ([", "], [facts.name("items", item), "item", item])][1:]
        needs["told"].append({"step": place[0], "t": [["Avoir "], *named, [", pour commencer "], _link(facts, quest)]})
    needs["told"] += [{"step": place[0], "level": level, "t": [[f"Niveau {level}, pour commencer "], _link(facts, quest)]}
                      for quest, (place, level) in levels.items()]
    for asked, (place, users) in jobs.items():
        number, above = asked.split(",")
        name = f"Métier {facts.name('jobs', int(number))}" if number.isdigit() else "Un métier, au choix,"
        links = [part for user in users for part in ([", "], _link(facts, user))][1:]
        needs["told"].append({"step": place[0], "job": asked, "t": [[f"{name} niveau {int(above) + 1}, pour "], *links]})


def _link(facts: Facts, quest: int) -> list[Any]:
    return [facts.name("quests", quest), "quest", quest]


def problems(guide: dict[str, Any], solved: list[dict[str, Any]], facts: Facts) -> list[str]:
    """A quest begun before the one the game asks first, or a condition nothing says."""
    found = []
    for quest, place, state, atom in Conditions(guide["header"], guide["steps"], solved, facts).rows():
        if state in (UNSAID, TOO_EARLY):
            why = "commencée avant" if state == TOO_EARLY else "condition non annoncée :"
            found.append(f"étape {place[0]} : quête {quest} {why} {atom['kind']} {atom.get('id', atom.get('value'))}")
    return found
