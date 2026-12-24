"""One source line -> one French line written by Atlas from its facts.

A run is ``[text]``, ``[text, role]`` or ``[text, role, game ID]``. Anything the
facts do not settle adds a review reason: the reader shows "*" and the owner
decides. Nothing is guessed to fill a gap.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from tools.guide_atlas import catalog
from tools.guide_atlas.facts import Facts
from tools.guide_atlas.words import CONDITIONS, DIRECTIONS, EXITS, PLACES, SIDES, of, times

Run = list[Any]
QUANTITY_TYPES = frozenset({"prepare", "obtain", "deliver", "collect", "craft"})
FOUND_AT = frozenset({"ref", "obtain", "buy", "beat", "click", "craft"})  # "3 × Orge en [1,2]"
# Words left aside in a line that is not a box to tick: under this, they only say what to answer.
FREE_TEXT_LIMIT = 6
SHOWN_BY_IMAGE = frozenset({"click", "enter", "exit", "through", "up", "down", "ride"})


@dataclass
class Clause:
    runs: list[Run]
    code: str = ""
    placed: bool = False  # already followed by where it is found


@dataclass
class Line:
    runs: list[Run] = field(default_factory=list)
    review: list[str] = field(default_factory=list)

    def flag(self, reason: str) -> None:
        if reason not in self.review:
            self.review.append(reason)


def position(xy: list[int]) -> Run:
    return [f"[{xy[0]},{xy[1]}]", "position"]


def entity(facts: Facts, kind: str, number: int, quantity: int | None = None) -> list[Run]:
    table = {"item": "items", "monster": "monsters", "dungeon": "dungeons", "quest": "quests"}[kind]
    name = facts.name(table, number)
    if not name:
        return [[f"{kind} n° {number}"]]
    role = "boss" if kind == "monster" and facts.is_boss(number) else kind
    return [*([[f"{quantity} × "]] if quantity else []), [name, role, number]]


class Writer:
    """Writes the lines of one guide."""

    def __init__(self, facts: Facts, guide: int) -> None:
        self.facts = facts
        self.guide = guide

    def write(self, action: dict[str, Any], solved: dict[str, Any]) -> list[Line]:
        """The line, cut where the source chains a destination and its way: one line per place."""
        line = Line()
        path = [dict(fact) for fact in action.get("path", ())]
        self._quantities(path, solved)
        clauses = self._clauses(path, action, solved, line)
        if not clauses:
            clauses = self._from_type(action, solved, line)
        groups = _by_place(clauses)
        line.runs = _sentence(groups[0])
        notes = [CONDITIONS[key] for key in action.get("when", ())]
        if action.get("room"):
            notes.append(f"salle {action['room']}")
        if notes and line.runs:
            line.runs.append([f" ({', '.join(notes)})"])
        self._review(action, path, line)
        return [line, *(Line(_sentence(group)) for group in groups[1:])]

    def _quantities(self, path: list[dict[str, Any]], solved: dict[str, Any]) -> None:
        """A quantity the guide leaves out may be known from the quest objective."""
        known = {(ref["kind"], ref.get("id")): ref.get("quantity") for ref in solved.get("refs", ())}
        for fact in path:
            for kind in ("item", "monster"):
                if kind in fact and "quantity" not in fact and known.get((kind, fact[kind])):
                    fact["quantity"] = known[kind, fact[kind]]

    # -- clauses -----------------------------------------------------------
    def _clauses(self, path: list[dict[str, Any]], action: dict[str, Any], solved: dict[str, Any],
                 line: Line) -> list[Clause]:
        clauses: list[Clause] = []
        index = 0
        while index < len(path):
            fact = path[index]
            following = path[index + 1] if index + 1 < len(path) else {}
            code = fact["do"]
            if code == "at" and following.get("do") == "zaap" and "to" in following:
                clauses.append(Clause([["aller en "], position(fact["to"]), [" (zaap "],
                                       position(following["to"]), [")"]], code, placed=True))
                index += 2
                continue
            if code == "zaap" and "to" not in fact and "to" in following and following["do"] == "zaap":
                fact = {**fact, "to": following["to"]}
                index += 1
            runs = self._clause(fact, action, solved, line)
            previous = clauses[-1] if clauses else None
            if runs:
                if code == "at" and previous and previous.code in FOUND_AT:
                    previous.runs += [[" ou en " if previous.placed else " en "], position(fact["to"])]
                    previous.placed = True
                elif code == "at" and previous and previous.code == "at" and not previous.placed:
                    if previous.runs[0][0] == "aller en ":
                        previous.runs[0] = ["positions à visiter : "]
                    previous.runs += [[", "], position(fact["to"])]
                elif code in ("ref", "quest") and previous and previous.code not in ("ref", "quest") \
                        and len(runs[0]) == 1 and runs[0][0].split(" ")[0] in ("quête", "avancer") \
                        or code == "ref" and previous and previous.code != "ref" and self._bare(runs):
                    previous.runs += [[" ("], *runs, [")"]]
                elif code == "ref" and previous and previous.code == "ref" and runs[0][0].split(" ")[0] == "vaincre":
                    previous.runs += [[", "], [runs[0][0].removeprefix("vaincre ")], *runs[1:]]
                elif code == "walk" and clauses and clauses[-1].code == "walk":
                    clauses[-1].runs += [[", "], *_drop_verb(runs)]
                else:
                    clauses.append(Clause(runs, code))
            index += 1
        return clauses

    @staticmethod
    def _bare(runs: list[Run]) -> bool:
        """An item or a monster named without any verb."""
        return len(runs[0]) > 1 or runs[0][0].endswith("× ")

    def _clause(self, fact: dict[str, Any], action: dict[str, Any], solved: dict[str, Any],
                line: Line) -> list[Run]:
        code = fact["do"]
        handler = getattr(self, f"_do_{code}", None)
        if handler is not None:
            return handler(fact, action, solved, line)
        return [[_PLAIN[code]]]

    def _do_walk(self, fact, *_):
        maps = fact["maps"]
        return [[f"aller {maps} map{'s' if maps > 1 else ''} {DIRECTIONS[fact['to']]}"]]

    def _do_at(self, fact, *_):
        return [["aller en "], position(fact["to"])]

    def _do_zaap(self, fact, _action, _solved, line):
        runs: list[Run] = [["prendre le zaap"]]
        name = self._place(fact)
        if name:
            runs.append([f" {name}"])
        if "to" in fact:
            runs += [[" "], position(fact["to"])]
        elif not name:
            line.flag("lieu")
        return runs

    def _do_zaapi(self, fact, _action, _solved, line):
        name = self._place(fact)
        if not name and "at" in fact:
            line.flag("lieu")
        return [["prendre le zaapi" + (f" vers {name}" if name else "")]]

    def _do_ride(self, fact, _action, _solved, line):
        name = self._place(fact)
        if not name:
            line.flag("lieu")
        return [[f"prendre {PLACES[fact['by']]}" + (f" vers {name}" if name else "")]]

    def _place(self, fact: dict[str, Any]) -> str:
        for key, table in (("subareas", "subareas"), ("areas", "areas")):
            if fact.get(key):
                return self.facts.common_name(table, fact[key])
        return PLACES.get(fact.get("at") or "", "")

    def _do_enter(self, fact, _action, _solved, line):
        noun = PLACES.get(fact.get("at") or "", "")
        if "at" in fact and not noun:
            line.flag("lieu")
        return [["entrer" + (f" dans {noun}" if noun else "") + _side(fact)]]

    def _do_exit(self, fact, *_):
        noun = PLACES.get(fact.get("at") or "", "")
        way = " " + EXITS[fact["side"]] if fact.get("side") in EXITS else _side(fact)
        return [["sortir" + (f" {of(noun)}" if noun else "") + way]]

    def _do_up(self, fact, *_):
        return [["monter" + self._level(fact)]]

    def _do_down(self, fact, *_):
        return [["descendre" + self._level(fact)]]

    def _level(self, fact: dict[str, Any]) -> str:
        noun = PLACES.get(fact.get("at") or "", "")
        link = " " if fact.get("at") in ("escalier", "echelle") else " par "
        return (f"{link}{noun}" if noun else "") + _side(fact) + times(fact)

    def _do_through(self, fact, _action, _solved, line):
        noun = PLACES.get(fact.get("at") or "", "")
        if not noun:
            line.flag("lieu")
            return []
        return [[f"passer par {noun}{_side(fact)}{times(fact)}"]]

    def _do_click(self, fact, _action, _solved, line):
        noun = PLACES.get(fact.get("at") or "", "")
        if not noun:
            line.flag("objet")
            noun = "l'objet à repérer"
        return [[f"cliquer sur {noun}{_side(fact)}{times(fact)}"]]

    def _do_talk(self, fact, action, solved, line):
        if fact.get("same"):
            return [["continuer à lui parler"]]
        name = self.facts.common_name("npcs", fact.get("npcs", []))
        npc = (solved.get("npc") or {}).get("id")
        if not name and npc:
            name = self.facts.name("npcs", npc)
        if not name:
            line.flag("pnj")
            return [["parler au PNJ à repérer"]]
        number = npc if npc in fact.get("npcs", ()) else fact["npcs"][0] if len(fact.get("npcs", ())) == 1 else None
        return [["parler à "], [name, "npc", number] if number else [name, "npc"]]

    def _do_say(self, fact, *_):
        return [[f"répondre « {self.facts.text(fact['text']).rstrip('.')} »"]]

    def _do_choose(self, _fact, _action, _solved, line):
        line.flag("reponse")
        return [["choisir la bonne réponse"]]

    def _quest(self, fact: dict[str, Any], verb: str, line: Line) -> list[Run]:
        ids = [fact["quest"]] if "quest" in fact else fact.get("quests", [])
        name = self.facts.common_name("quests", ids)
        if not name:
            line.flag("quete")
            return [[f"{verb} la quête à repérer"]]
        return [[f"{verb} la quête "], [name, "quest", ids[0]] if len(ids) == 1 else [name, "quest"]]

    def _do_start_quest(self, fact, _action, _solved, line):
        if "quest" not in fact and "quests" not in fact:
            return self._do_obtain(fact, _action, _solved, line)
        return self._quest(fact, "commencer", line)

    def _do_end_quest(self, fact, _action, _solved, line):
        if "quest" not in fact and "quests" not in fact:
            return self._do_ref(fact, _action, _solved, line)
        return self._quest(fact, "terminer", line)

    def _do_quest(self, fact, _action, _solved, line):
        return self._quest(fact, "avancer", line)

    def _entity(self, fact: dict[str, Any]) -> list[Run]:
        for kind in ("item", "monster", "dungeon", "quest"):
            if kind in fact:
                return entity(self.facts, kind, fact[kind], fact.get("quantity"))
        if "guide" in fact:
            step = f" (étape {fact['step']})" if fact.get("step") else ""
            known = fact["guide"] in catalog.GUIDES
            return [[f"« {catalog.title(fact['guide'])} »{step}" if known else f"à repérer{step}"]]
        return []

    def _with_verb(self, verb: str, fact: dict[str, Any]) -> list[Run]:
        found = self._entity(fact)
        return [[verb + " "], *found] if found else []

    def _do_obtain(self, fact, *_):
        return self._with_verb("vaincre" if "monster" in fact else "obtenir", fact)

    def _do_use_item(self, fact, *_):
        return self._with_verb("utiliser", fact)

    def _do_give(self, fact, *_):
        return self._with_verb("donner", fact)

    def _do_craft(self, fact, *_):
        return self._with_verb("fabriquer", fact)

    def _do_buy(self, fact, *_):
        return self._with_verb("acheter", fact)

    def _do_equip(self, fact, *_):
        return self._with_verb("équiper", fact)

    def _do_beat(self, fact, *_):
        return self._with_verb("faire le donjon" if "dungeon" in fact else "vaincre", fact)

    def _do_ref(self, fact, action, _solved, line):
        if "dungeon" in fact:
            return self._with_verb("faire le donjon" if action["type"] == "dungeon" else "donjon", fact)
        if "guide" in fact:
            if fact["guide"] not in catalog.GUIDES:
                line.flag("guide")
            if fact["guide"] == self.guide and fact.get("step"):
                return [[f"voir l'étape {fact['step']}"]]
            return self._with_verb("suivre le guide" if action["type"] == "follow_guide" else "voir le guide", fact)
        if "quest" in fact:
            return self._with_verb("faire la quête" if action["type"] == "do_quest" else "quête", fact)
        if "monster" in fact:
            return self._with_verb("vaincre", fact) if action["type"] in ("combat", "objective") else self._entity(fact)
        verb = {"deliver": "donner", "craft": "fabriquer", "obtain": "obtenir", "collect": "récolter"}.get(action["type"])
        return self._with_verb(verb, fact) if verb else self._entity(fact)

    # -- lines without any gesture ------------------------------------------
    def _from_type(self, action: dict[str, Any], solved: dict[str, Any], line: Line) -> list[Clause]:
        """The resolved quest facts say what the line is about when its words do not."""
        npc = (solved.get("npc") or {}).get("id")
        quest = (solved.get("quest") or {}).get("id")
        objective = solved.get("objective") or {}
        ids = objective.get("ids") or ([objective["id"]] if objective.get("status") == "resolved" else [])
        told = next((text for number in ids if (text := self.facts.objective_text(number))), "")
        clauses = []
        if npc and self.facts.name("npcs", npc):
            clauses.append(Clause([["parler à "], [self.facts.name("npcs", npc), "npc", npc]], "talk"))
        if action["type"] in ("quest_start", "quest_end") and quest:
            clauses.append(Clause(self._quest({"quest": quest}, "commencer" if action["type"] == "quest_start"
                                              else "terminer", line)))
        elif told:
            clauses.append(Clause([[told.rstrip(".")]]))
        if not clauses:
            line.flag("detail")
            clauses.append(Clause([["action à préciser"]]))
        return clauses

    # -- review -------------------------------------------------------------
    def _review(self, action: dict[str, Any], path: list[dict[str, Any]], line: Line) -> None:
        orders = action["checklist"] or any(fact["do"] != "ref" for fact in path)
        if "more" in action and orders and (action["checklist"] or action["more"] >= FREE_TEXT_LIMIT):
            line.flag("detail")
        if action["type"] in QUANTITY_TYPES and any("item" in fact and "quantity" not in fact for fact in path):
            line.flag("quantite")
        if action.get("image") and (line.review or any(fact["do"] in SHOWN_BY_IMAGE for fact in path)):
            line.flag("capture")


_PLAIN = {"solo_fight": "lancer le combat en solo", "group_fight": "lancer le combat, faisable en groupe",
          "fight": "lancer le combat", "equip_idol": "équiper les idoles avant le combat", "wait": "attendre"}


def _side(fact: dict[str, Any]) -> str:
    return f" {SIDES[fact['side']]}" if fact.get("side") else ""


def _drop_verb(runs: list[Run]) -> list[Run]:
    return [[runs[0][0].removeprefix("aller "), *runs[0][1:]], *runs[1:]]


def _by_place(clauses: list[Clause]) -> list[list[Clause]]:
    groups: list[list[Clause]] = [[]]
    for clause in clauses:
        if clause.code == "at" and groups[-1] or groups[-1] and groups[-1][-1].code == "at":
            groups.append([])
        groups[-1].append(clause)
    return groups


def _sentence(clauses: list[Clause]) -> list[Run]:
    """"Entrer dans la maison, monter l'escalier, puis parler à X pour commencer la quête Y"."""
    runs: list[Run] = []
    for index, clause in enumerate(clauses):
        if index:
            talked = clauses[index - 1].code in ("talk", "say", "click")
            if clause.code in ("start_quest", "end_quest") and talked:
                link = " pour "
            elif index == len(clauses) - 1:
                link = ", puis "
            else:
                link = ", "
            runs.append([link])
        runs += clause.runs
    merged: list[Run] = []
    for run in runs:
        if run == [""]:
            continue
        if len(run) == 1 and merged and len(merged[-1]) == 1:
            merged[-1] = [merged[-1][0] + run[0]]
        else:
            merged.append(list(run))
    if merged:
        merged[0][0] = merged[0][0][:1].upper() + merged[0][0][1:]
    return merged
