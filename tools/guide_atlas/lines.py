"""Source units -> the lines Atlas writes: one main gesture per line, in the same order.

"Parler à X, répondre Y pour commencer Z" stays together. Anything the facts do
not settle adds a review reason: the reader shows "*" and the owner decides.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Any

from tools.guide_atlas.facts import Facts
from tools.guide_atlas.french import French, Run, answer, position
from tools.guide_atlas.words import CONDITIONS, JOBS, PHRASES, SILENT

UNREAD = "Action à préciser"
FIGHTS = frozenset({"fight", "solo_fight", "group_fight"})
ANSWERS = frozenset({"say", "choose", "choose_list", "defend", "help", "insist", "say_yes"})
QUESTS = frozenset({"start_quest", "do_quest", "end_quest", "quest_moves", "end_here", "start_list", "end_list"})
WALKS = frozenset({"walk", "go"})
# Words that complete the gesture before them.
PRECISIONS = frozenset({
    "side", "furthest", "farther", "place", "in_place", "near", "rate", "total", "bag", "follower", "room_no", "steps", "in_order",
    "monsters", "at_positions", "for_monster", "in_group", "later", "not_used", "drop", "like", "until", "from_to", "against",
    "front_ref", "kamas", "see_below", "or", "needless", "only_in", "each_room", "waves", "sidekick", "same_time", "key", "surface",
    "by_visit", "next_step_for", "capture_list", "alignment", "beside_it",
})
# What may stay on the line of the gesture before it, and the word between them.
FOLLOWS: dict[str, dict[str, str]] = {
    "talk": {**dict.fromkeys(ANSWERS, ", "), **dict.fromkeys(QUESTS | FIGHTS, " pour "), "quest_opens": " : ",
             "obtain": " pour ", "range": " pour ", "give_kamas": ", ", "give_all": ", ", "go_place": " pour ", "give": " pour ", "buy": " pour "},
    "click": {**dict.fromkeys(QUESTS | FIGHTS, " pour "), "obtain": " pour ", "quest_opens": " : "},
    "use_item": {**dict.fromkeys(QUESTS | FIGHTS, " pour "), "quest_opens": " : "},
}
FOLLOWS.update({code: FOLLOWS["talk"] for code in ANSWERS})
FOLLOWS["obtain"] = dict.fromkeys(QUESTS, " pour ")
NEEDS_PICTURE = frozenset({"path_below", "place_below"})
SHOWN_BY_IMAGE = frozenset({"click", "enter", "exit", "through", "up", "down", "ride", "stand", "see_below"})
COUNTED = frozenset({"prepare", "have", "obtain", "give", "buy", "craft"})
# Verb of a game objective about an item or a monster (quest_objectives.typeId).
OBJECTIVES = {2: "montrer", 3: "rapporter", 6: "vaincre", 8: "utiliser", 12: "rapporter l'âme de", 14: "vaincre", 16: "vaincre",
              17: "obtenir"}


@dataclass
class Line:
    runs: list[Run] = field(default_factory=list)
    review: list[str] = field(default_factory=list)
    facts: list[dict[str, Any]] = field(default_factory=list)
    lead: bool = False  # ends with ":" and announces a list

    def flag(self, reason: str) -> None:
        if reason and reason not in self.review:
            self.review.append(reason)


class Writer:
    """Writes the lines of one guide; ``listing`` remembers that a list was announced in the step."""

    def __init__(self, facts: Facts, guide: int) -> None:
        self.facts = facts
        self.french = French(facts, guide)
        self.listing = False

    def new_step(self) -> None:
        self.listing = False

    def write(self, action: dict[str, Any], solved: dict[str, Any]) -> list[Line]:
        self.french.npc = (solved.get("npc") or {}).get("id")
        lines: list[Line] = []
        advice: list[dict[str, Any]] = []
        for unit in action.get("units", ()):
            if unit.get("advice"):
                advice.append(unit)
                continue
            lines += self._advice(advice)
            advice = []
            lines += self._order(unit, action, solved)
        lines += self._advice(advice)
        self._pictures(action, lines)
        return _joined(lines)

    # -- orders ---------------------------------------------------------------
    def _order(self, unit: dict[str, Any], action: dict[str, Any], solved: dict[str, Any]) -> list[Line]:
        path = unit.get("path", [])
        if path and path[0]["do"] == "phrase":
            lines = [self._phrase(path[0], unit)] if path[0]["key"] not in SILENT else []
        elif path:
            lines = [self._line(part) for group in _groups(path) for part in _replies(group)]
        else:
            lines = self._from_game(solved) or [Line([[UNREAD]], ["detail"])]
        if not lines:
            return []
        self._explain(lines, action, solved, unit)
        when = [CONDITIONS[key] for key in unit.get("when", ()) if path or "more" in unit]
        if when:
            lines[0].runs = [[", ".join(when) + (" : " if when[-1] in ("but", "objectif") else ", ")], *lines[0].runs]
        if "more" in unit:
            lines[0].flag("detail")
        if unit.get("list"):
            self.listing = True
            if lines[-1].facts and all(fact["do"] == "in_place" for fact in lines[-1].facts) and "more" not in unit:
                lines[-1].review = []  # the title of the list below
            lines[-1].lead = True
            lines[-1].runs = [*lines[-1].runs, [" :"]]
        for line in lines:
            line.runs = tidy(line.runs)
        return lines

    @staticmethod
    def _phrase(fact: dict[str, Any], _unit: dict[str, Any]) -> Line:
        numbers = [*fact.get("n", ()), *[1, 1]]
        jobs = " / ".join(JOBS[job] for job in fact.get("jobs", ()))
        return Line([[PHRASES[fact["key"]].format(*numbers, job=jobs)]],
                    ["capture"] if fact["key"] in NEEDS_PICTURE else [], [fact])

    def _line(self, group: list[dict[str, Any]]) -> Line:
        line = Line(facts=group)
        before = ""
        for fact in group:
            code = fact["do"]
            runs, reason = self.french.say(fact)
            line.flag(reason)
            if code in COUNTED and "item" in fact and "quantity" not in fact:
                line.flag("quantite")
            if len(line.runs) == 0 and code == "near" and len(group) > 1 and not reason:
                runs = runs[1:]  # "Some One (Tavern) at [1,2]"
            if len(line.runs) == 0 and code == "in_place" and not fact.get("times"):
                runs = [[runs[0][0].strip("()")]]
            if code == "at" and before == "at":
                runs = [position(fact["to"])]
            if code == "at" and before and before not in WALKS and before != "at":
                runs = [["en "], position(fact["to"])]
            if line.runs:
                line.runs.append([_link(before, code)])
                if code in WALKS and before in WALKS:
                    runs = [[runs[0][0].removeprefix("aller ")]]
            line.runs += runs
            before = code if code not in PRECISIONS or not before else before
            if code == "or":
                before = "or"
        if all(fact["do"] in PRECISIONS and fact["do"] not in ("steps", "like") for fact in group):
            line.flag("detail")  # says where or how, not what
        return line

    def _explain(self, lines: list[Line], action: dict[str, Any], solved: dict[str, Any], unit: dict[str, Any]) -> None:
        """An item or a monster named alone: a list announces it, or the quest says what to do of it."""
        for line in lines:
            first = line.facts[0] if line.facts else {}
            if first.get("do") != "ref" or not ("item" in first or "monster" in first):
                continue
            verb = self._game_verb(first, solved)
            if verb:
                line.runs = [[verb + " "], *line.runs]
            elif not self.listing and "goal" not in unit.get("when", ()) and "objective" not in unit.get("when", ()):
                line.flag("role")
            if "item" in first and "quantity" not in first and action["type"] in ("prepare", "deliver", "collect"):
                line.flag("quantite")

    def _game_verb(self, fact: dict[str, Any], solved: dict[str, Any]) -> str:
        quest = (solved.get("quest") or {}).get("id")
        kind = "item" if "item" in fact else "monster"
        verbs = {OBJECTIVES.get(row.get("type"), "") for row in (self.facts.quests.get(quest) or {}).get("objectives", ())
                 if row.get(kind) == fact[kind]} if quest else set()
        return verbs.pop() if len(verbs) == 1 else ""

    def _from_game(self, solved: dict[str, Any]) -> list[Line]:
        """The game's own sentence of the objective, when the line's words are not read."""
        objective = solved.get("objective") or {}
        if objective.get("status") != "resolved":
            return []
        told = self.facts.objective_text(objective["id"]) if objective.get("id") else ""
        return [Line([[answer(told)]], ["detail"])] if told else []

    # -- advice ---------------------------------------------------------------
    def _advice(self, units: list[dict[str, Any]]) -> list[Line]:
        """What reads whole is written; what follows unread is one line that names what it is about."""
        lines: list[Line] = []
        for unit in units:
            path = unit.get("path", [])
            if path and path[0]["do"] == "phrase" and path[0]["key"] in ("tips", "fight_steps"):
                continue
            if "more" in unit or not path:
                about = [fact for fact in path if fact["do"] != "phrase"]
                if lines and "conseil" in lines[-1].review:
                    lines[-1].facts += about
                else:
                    lines.append(Line(review=["conseil"], facts=about))
                continue
            line = self._phrase(path[0], unit) if path[0]["do"] == "phrase" else self._line(path)
            when = [CONDITIONS[key] for key in unit.get("when", ())]
            line.runs = tidy([["Conseil : " + "".join(f"{text}, " for text in when)], *line.runs])
            lines.append(line)
        for line in lines:
            if "conseil" in line.review:
                line.runs = tidy([["Conseil à écrire"], *self._about(line.facts)])
        return lines

    def _about(self, facts: list[dict[str, Any]]) -> list[Run]:
        """Every position, number and game name the advice holds, so none is lost."""
        runs: list[Run] = []
        seen = []
        for fact in facts:
            said, _ = self.french.say(fact) if fact["do"] != "at" else ([position(fact["to"])], "")
            if said in seen:
                continue
            seen.append(said)
            if fact["do"] == "say" or any(len(run) > 1 for run in said) or any(char.isdigit() for run in said for char in run[0]):
                runs += [[" : " if not runs else ", "], *said]
        return runs

    # -- pictures ---------------------------------------------------------------
    @staticmethod
    def _pictures(action: dict[str, Any], lines: list[Line]) -> None:
        if not action.get("image"):
            return
        for line in lines:
            if any(fact["do"] in SHOWN_BY_IMAGE for fact in line.facts):
                line.flag("capture")
                return
        if lines and lines[-1].review:
            lines[-1].flag("capture")


def _groups(path: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Facts that share a line: a gesture, its precisions, and what directly answers it."""
    groups: list[list[dict[str, Any]]] = []
    main = ""
    for fact in path:
        code = fact["do"]
        opens = groups and all(row["do"] in PRECISIONS for row in groups[-1])
        joined = groups and (
            code in PRECISIONS and not (code == "near" and any(row["do"] == "at" for row in groups[-1])) or opens or groups[-1][-1]["do"] == "or"
            or code in FOLLOWS.get(main, {}) or code in WALKS and main in WALKS
            or code == "zaap" and main == "at" and "to" in fact
            or code == "at" and main not in WALKS and main not in ("zaap", "zaapi", "ride")
            or code in ("ref", "quest") and main not in WALKS)
        if joined:
            groups[-1].append(fact)
        else:
            groups.append([fact])
        if code not in PRECISIONS and not (code in ("at", "zaap", "ref", "quest") and joined and not opens):
            main = code
    return groups


def _replies(group: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """A long dialogue: the NPC and the first answer together, then two answers a line."""
    said = [index for index, fact in enumerate(group) if fact["do"] in ANSWERS]
    if len(said) < 3:
        return [group]
    cuts = [0, *said[1::2], len(group)]
    return [group[start:stop] for start, stop in itertools.pairwise(cuts)]


def _link(before: str, code: str) -> str:
    if before in WALKS and code == "side":
        return ", "
    if not before:
        return " "
    if before == "or" or code in PRECISIONS or code == "at" and before != "at":
        return " "
    if code == "zaap" and before == "at":
        return ", "
    return FOLLOWS.get(before, {}).get(code, ", ")


def _joined(lines: list[Line]) -> list[Line]:
    """Walks that follow one another share a line; several unread gestures are said once."""
    out: list[Line] = []
    for line in lines:
        last = out[-1] if out else None
        if last and is_unread(line) and is_unread(last):
            continue
        walks = [fact["do"] in WALKS for fact in line.facts]
        if (last and walks and all(walks) and last.facts and all(fact["do"] in WALKS for fact in last.facts)
                and not line.review and not last.review and not line.lead and not last.lead and len(last.facts) < 4
                and line.runs[0][0].startswith("Aller ") and len(line.runs) == 1):
            last.runs = tidy([*last.runs, [", " + line.runs[0][0].removeprefix("Aller ")]])
            last.facts = [*last.facts, *line.facts]
            continue
        out.append(line)
    return out


def is_unread(line: Line) -> bool:
    return line.runs == [[UNREAD]]


def tidy(runs: list[Run]) -> list[Run]:
    """Neighbouring plain runs merged, first letter capital."""
    merged: list[Run] = []
    for run in runs:
        if run == [""]:
            continue
        if len(run) == 1 and merged and len(merged[-1]) == 1:
            merged[-1] = [merged[-1][0] + run[0]]
        else:
            merged.append(list(run))
    if merged and len(merged[0]) == 1:
        merged[0][0] = merged[0][0].lstrip()
        merged[0][0] = merged[0][0][:1].upper() + merged[0][0][1:]
    return merged
