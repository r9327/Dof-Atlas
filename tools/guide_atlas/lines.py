"""Source units -> the lines Atlas writes: one main gesture per line, in the same order.

"Parler à X, répondre Y pour commencer Z" stays together. Anything the facts do
not settle adds one of the three ``REASONS``: "Modifier" lists it and the owner decides.
"""
from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field
from typing import Any

from tools.ganymede_guides import hand
from tools.guide_atlas import arrivals
from tools.guide_atlas.facts import Facts
from tools.guide_atlas.french import KINDS, French, Run, answer, entity, position
from tools.guide_atlas.words import CONDITIONS, JOBS, PHRASES, SILENT, SKIS, WATCHES

UNREAD = "Action à préciser"
FIGHTS = frozenset({"fight", "solo_fight", "group_fight"})
ANSWERS = frozenset({"say", "choose", "choose_list", "defend", "help", "insist", "say_yes"})
QUESTS = frozenset({"start_quest", "do_quest", "end_quest", "quest_moves", "end_here", "start_list", "start_one", "end_list", "end_one"})
WALKS = frozenset({"walk", "go"})
# Words that complete the gesture before them.
PRECISIONS = frozenset({
    "side", "furthest", "farther", "place", "in_place", "near", "rate", "total", "bag", "follower", "room_no", "steps", "in_order",
    "monsters", "at_positions", "for_monster", "in_group", "later", "not_used", "drop", "like", "until", "from_to", "against",
    "front_ref", "kamas", "see_below", "or", "needless", "only_in", "each_room", "waves", "sidekick", "same_time", "key", "surface",
    "by_visit", "next_step_for", "capture_list", "alignment", "beside_it",
})
HOW = ("à ", "au ", "en ", "sur ", "dans ", "devant", "derrière", "sous ", "avec ", "entre ", "le plus", "(", "près")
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
# A picture helps to find these; "enter the shop" says enough by itself.
SHOWN_BY_IMAGE = frozenset({"click", "through", "stand", "see_below", "path_follow"})
WAYS_IN = frozenset({"enter", "exit", "up", "down"})  # the same, only when the place is not named
# A line made of these alone is a piece of the gesture above it.
PIECES = frozenset({"side", "furthest", "farther", "in_place", "place", "beside_it", "surface"})
TAKES_PIECES = frozenset({"click", "enter", "exit", "through", "up", "down", "stand", "see_below", "path_follow", "walk", "go", "at", "obtain", "use_item"})
LISTED = frozenset({"ref", "have", "prepare", "obtain", "craft", "buy", "give", "beat", "capture", "exchange", "challenge", "facing"})
COUNTED = frozenset({"prepare", "have"})
# Verb of a game objective about an item or a monster (quest_objectives.typeId).
OBJECTIVES = {2: "montrer", 3: "rapporter", 6: "vaincre", 8: "utiliser", 12: "rapporter l'âme de", 14: "vaincre", 16: "vaincre",
              17: "obtenir"}


@dataclass
class Line:
    runs: list[Run] = field(default_factory=list)
    todo: list[str] = field(default_factory=list)
    facts: list[dict[str, Any]] = field(default_factory=list)
    missed: bool = False  # the source says more, and it matters
    lead: bool = False  # ends with ":" and announces a list
    by_hand: bool = False

    @property
    def piece(self) -> bool:
        """"The potion", "in the middle, twice": where or on what, not what to do."""
        return (bool(self.facts) and not self.by_hand and not self.lead and not self.missed and not self.todo
                and all(fact["do"] in PIECES for fact in self.facts))

    def take(self, piece: Line) -> bool:
        """The piece finishes this line when its gesture has a place."""
        if not any(fact["do"] in TAKES_PIECES for fact in self.facts) or self.lead and len(self.facts) > 1 or "conseil" in self.todo:
            return False
        ends = self.runs[-1] == [" :"] or len(self.runs[-1]) == 1 and self.runs[-1][0].endswith(" :")
        first = piece.runs[0] if len(piece.runs[0]) > 1 else [piece.runs[0][0][:1].lower() + piece.runs[0][0][1:]]
        self.runs = tidy([*self.runs, [" " if ends or any(first[0].startswith(word) for word in HOW) else " : "], first, *piece.runs[1:]])
        self.lead = False
        if "capture" in piece.todo:
            self.flag("capture")
        return True

    @property
    def listed(self) -> bool:
        """A thing to have or a monster to beat: the only lines with their own tick."""
        first = next((fact for fact in self.facts if fact["do"] not in PIECES), {})
        return first.get("do") in LISTED and (first.get("item") not in WATCHES or "quantity" in first) and ("item" in first or "monster" in first)

    def flag(self, reason: str) -> None:
        if reason and reason not in self.todo:
            self.todo.append(reason)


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
        self.french.named = frozenset(npc for unit in action.get("units", ()) for fact in unit.get("path", ()) for npc in fact.get("npcs", ()))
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
        if "hand" in unit:
            self.listing = self.listing or bool(unit.get("list"))
            return self.by_hand(unit)
        if path and path[0]["do"] == "phrase":
            if path[0]["key"] == "next_step" and "teleported" in unit.get("when", ()):
                return [Line([["Vous êtes ensuite téléporté"]], [], path)]
            if path[0]["key"] == "next_step" and "otherwise" in unit.get("when", ()):
                return [Line([["Sinon, continuer"]], [], path)]
            lines = [self._phrase(path[0], unit)] if path[0]["key"] not in SILENT else []
        elif path:
            lines = [self._line(group) for group in _groups(path)]
        else:
            lines = self._from_game(solved) or [Line([[UNREAD]], ["info"])]
        if not lines:
            return []
        self._explain(lines, action, solved, unit)
        when = [CONDITIONS[key] for key in unit.get("when", ()) if path or "more" in unit]
        if when:
            lines[0].runs = [[", ".join(when) + (" : " if when[-1] in ("but", "objectif") else ", ")], *lines[0].runs]
        if unit.get("miss"):
            lines[0].flag("info")
            lines[0].missed = True
        if unit.get("list"):
            self.listing = True
            lines[-1].lead = True
            if action["n"] == 1 and arrivals.stays(unit) and not self.french.place(unit["path"][0]).startswith("l'Atelier"):
                lines[-1].runs = [[f"Rester dans {self.french.place(unit['path'][0])}"]]
            else:
                if lines[-1].facts and all(fact["do"] == "in_place" for fact in lines[-1].facts) and "miss" not in unit:
                    lines[-1].todo = []  # the title of the list below
                lines[-1].runs = [*lines[-1].runs, [" :"]]
        for line in lines:
            line.runs = tidy(line.runs)
            if self._alone(line):
                line.lead = False
                line.runs, line.todo = [[UNREAD]], ["info"]
        return lines

    def by_hand(self, unit: dict[str, Any]) -> list[Line]:
        """The line Atlas wrote for this sentence; the game names and positions come from its facts."""
        written, path = hand.table()[unit["hand"]], unit.get("path", [])
        if written.lstrip("^") == "-":
            return []
        line = Line(todo=["info"] if written.startswith("?") else [], facts=path, by_hand=True)
        named = iter([fact for fact in path if any(kind in fact for kind in (*KINDS, "guide", "quests"))])
        places = iter([fact for fact in path if isinstance(fact.get("to"), list)])
        told = iter([fact for fact in path if fact["do"] == "say"])
        foes = [run for fact in path for run in self.french.foes(fact.get("foes", []))]  # last, unless "{foes}" places them
        for part in re.split(r"(\{[^{}]+\})", written.lstrip("?^")):
            if part == "{#}":
                fact = next(named)
                said = self.french.quest(fact)[1:] if "quest" in fact or "quests" in fact else self.french.thing(fact)
                if len(said) > 1 and line.runs and line.runs[-1][0].endswith(said[0][0]):
                    said = said[1:]  # "5 × " is already written
                line.runs += said
            elif part == "{@}" and unit.get("less") and line.runs[-1] == [" "]:
                line.runs.pop()  # the zaap of the position just written
            elif part == "{@}":
                line.runs.append(position(next(places)["to"]))
            elif part == "{s}":
                line.runs.append(["répondre « " + answer(self.facts.text(next(told)["text"])) + " »"])
            elif part == "{foes}":
                line.runs += foes
                foes = []
            elif part.startswith("{"):
                line.runs += self.written_name(*part[1:-1].split(":"))
            elif part:
                line.runs.append([part])
        line.runs = tidy([*line.runs, *foes])
        line.lead = line.runs[-1][0].endswith(" :")
        return [line]

    def written_name(self, kind: str, number: str) -> list[Run]:
        if kind == "npc":
            return [[self.facts.name("npcs", int(number)), "npc", int(number)]]
        if kind == "text":
            return [[answer(self.facts.text(int(number)))]]
        return self.french.thing({"guide": int(number)}) if kind == "guide" else entity(self.facts, kind, int(number))

    def _alone(self, line: Line) -> bool:
        """Words that need a gesture nobody read ("or", "at 5 %"): said as such, a name kept."""
        if not line.facts or any(fact["do"] not in PRECISIONS for fact in line.facts) or line.piece or not line.todo and any(fact["do"] != "or" for fact in line.facts):
            return False
        said = "".join(run[0] for run in line.runs)
        if any(len(run) > 1 for run in line.runs) or any(char.isdigit() for char in said):
            if line.facts[0]["do"] == "near" and len(line.runs) > 1 and line.runs[0] == ["Avec "]:
                line.runs = line.runs[1:]
            line.runs = tidy([["À préciser : "], *line.runs])
            return False
        return True

    @staticmethod
    def _phrase(fact: dict[str, Any], _unit: dict[str, Any]) -> Line:
        numbers = [*fact.get("n", ()), *[1, 1]]
        jobs = " / ".join(JOBS[job] for job in fact.get("jobs", ()))
        return Line([[PHRASES[fact["key"]].format(*numbers, job=jobs)]],
                    ["capture"] if fact["key"] in NEEDS_PICTURE else [], [fact])

    def _line(self, group: list[dict[str, Any]]) -> Line:
        line = Line(facts=group)
        before = ""
        line_before: dict[str, Any] = {}
        for fact in group:
            code = fact["do"]
            runs, reason = self.french.say(fact)
            line.flag(reason)
            if code in COUNTED and fact.get("loose") and all(row["do"] != "follower" for row in group):
                line.flag("info")
            if len(line.runs) == 0 and code == "near" and not reason:
                runs = runs[1:]  # "Some One", "Some One (Tavern) at [1,2]"
            if len(line.runs) == 0 and code == "in_place" and not fact.get("times"):
                runs = [[runs[0][0].removeprefix("(").removesuffix(")") if runs[0][0].startswith("(") else runs[0][0]]]
            if code == "at" and before == "at":
                runs = runs[1:]
            if code == "at" and before and before not in WALKS and before != "at" and (before == "reach" or not fact.get("end")):
                runs = [["en "], runs[1]]
            if line.runs:
                line.runs.append([" : " if fact.get("opens") else _dropped_on(line_before, fact) or _link(before, code)])
                runs = [[f"({runs[0][0]})"]] if code == "see_below" else runs
                if code in WALKS and before in WALKS:
                    runs = [[runs[0][0].removeprefix("aller ")]]
            line.runs += runs
            before = code if code not in PRECISIONS or not before else before
            if code == "or":
                before = "or"
            line_before = fact
        return line

    def _explain(self, lines: list[Line], action: dict[str, Any], solved: dict[str, Any], unit: dict[str, Any]) -> None:
        """An item or a monster named alone: a list announces it, or the quest says what to do of it."""
        for line in lines:
            first = line.facts[0] if line.facts else {}
            if first.get("do") != "ref" or not ("item" in first or "monster" in first):
                continue
            verb = self._game_verb(first, solved)
            if verb and "item" in first and any(fact["do"] == "rate" for fact in line.facts):
                verb = "Obtenir"  # "at 10 % on this monster": shown or brought later, won first
            if not verb and first.get("item") in SKIS and "quantity" not in first:
                verb = "Utiliser une"  # they take one near the frigostian carrier
            if verb:
                line.runs = [[verb + " "], *line.runs]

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
        return [Line([[answer(told)]], ["info"])] if told else []

    # -- advice ---------------------------------------------------------------
    def _advice(self, units: list[dict[str, Any]]) -> list[Line]:
        """What reads whole is written; what follows unread is one line that names what it is about."""
        lines: list[Line] = []
        for unit in units:
            path = unit.get("path", [])
            if unit.get("said") or path and path[0]["do"] == "phrase" and path[0]["key"] in ("tips", "fight_steps"):
                continue
            if "more" in unit or not path:
                about = [fact for fact in path if fact["do"] != "phrase"]
                if lines and "conseil" in lines[-1].todo:
                    lines[-1].facts += about
                else:
                    lines.append(Line(todo=["conseil"], facts=about))
                continue
            line = self._phrase(path[0], unit) if path[0]["do"] == "phrase" else self._line(path)
            when = [CONDITIONS[key] for key in unit.get("when", ())]
            line.runs = tidy([["Conseil : " + "".join(f"{text}, " for text in when)], *line.runs])
            lines.append(line)
        for line in lines:
            if "conseil" in line.todo:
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
            if fact["do"] == "say" or "guide" in fact or any(len(run) > 1 for run in said) or any(char.isdigit() for run in said for char in run[0]):
                runs += [[" : " if not runs else ", "], *said]
        return runs

    # -- pictures ---------------------------------------------------------------
    @staticmethod
    def _pictures(action: dict[str, Any], lines: list[Line]) -> None:
        if not action.get("image"):
            return
        for line in lines:
            if any(fact["do"] in SHOWN_BY_IMAGE or fact["do"] in WAYS_IN and not fact.get("at") and not fact.get("name")
                   and not fact.get("side") for fact in line.facts):
                line.flag("capture")
                return
        if lines and "info" in lines[-1].todo:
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
            or code == "at" and "end" in fact
            or code == "at" and main not in WALKS and main not in ("zaap", "zaapi", "ride")
            or code in ("ref", "quest") and main not in WALKS)
        if joined:
            groups[-1].append(fact)
        else:
            groups.append([fact])
        if code not in PRECISIONS and not (code in ("at", "zaap", "ref", "quest") and joined and not opens):
            main = code
    return groups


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
        if last and is_unread(line) and is_unread(last) or last and line.piece and last.take(line):
            continue
        walks = [fact["do"] in WALKS for fact in line.facts]
        if (last and walks and all(walks) and last.facts and all(fact["do"] in WALKS for fact in last.facts)
                and not line.todo and not last.todo and not line.lead and not last.lead and len(last.facts) < 4
                and line.runs[0][0].startswith("Aller ") and len(line.runs) == 1):
            last.runs = tidy([*last.runs, [", " + line.runs[0][0].removeprefix("Aller ")]])
            last.facts = [*last.facts, *line.facts]
            continue
        out.append(line)
    return out


def _dropped_on(before: dict[str, Any], fact: dict[str, Any]) -> str:
    """"At 20 % on the monsters and 100 % on this one"."""
    monster = fact["do"] == "ref" and "monster" in fact
    if monster and (before.get("do") == "rate" or before.get("do") == "obtain" and "item" in before):
        return " sur "
    return " et " if fact["do"] == "rate" and before.get("do") == "monsters" else ""


def is_unread(line: Line) -> bool:
    return line.runs == [[UNREAD]]


OF_GUIDE = re.compile(r"\b(de|du|à|guide) le guide «")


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
    for run in merged:
        if len(run) == 1:
            run[0] = OF_GUIDE.sub(lambda match: {"guide": "guide «", "à": "au guide «"}.get(match[1], "du guide «"), run[0])
    for run, after in itertools.pairwise(merged):
        if len(run) == 1 and after[0].startswith("Donjon"):  # its name says it already
            run[0] = re.sub(r"\b[Dd]onjon $", "", run[0])
    merged = [run for run in merged if run != [""]]
    if merged and len(merged[0]) == 1:
        merged[0][0] = merged[0][0].lstrip()
        merged[0][0] = merged[0][0][:1].upper() + merged[0][0][1:]
    return merged
