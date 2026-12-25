"""What must be ready before a step leaves the centre: the header says it.

An object to bring goes to "Ressources" (``items``, counted there); the lines the
header cannot count (a seller, an alternative, a condition) are kept as written in
``notes``; what must be done first goes to "À faire" (``needs``). ``strip`` takes
those units out of the steps, ``lost`` checks on its own that the header has them.
"""
from __future__ import annotations

import copy
import itertools
import re
from collections.abc import Callable, Iterable, Iterator
from typing import TYPE_CHECKING, Any

from tools.ganymede_guides import hand

if TYPE_CHECKING:
    from tools.guide_atlas.facts import Facts

Unit = dict[str, Any]
_BRING = re.compile(r"(Préparer|Prévoir|Suite des ressources|Rapporter ces)(?!.*(l'aide|une de|caractéristiques|attitudes)).* :$"
                    r"|Pour les .*, prévoir ces pierres d'âme :$|La quête .* demande de capturer .*Il faut 2 choses :$")
_SOME = re.compile(r"(Si .*prévoir.*|(Préparer|Prévoir) une de ces ressources.*) :$")  # only for some players
_NEEDS = re.compile(r"((Facultatif, )?Prérequis\b.*|Aucun prérequis.*|Il faut (avoir terminé|au moins le niveau|le sort).*|Avoir (terminé (?!au moins)|un métier|le métier .* au niveau).*"
                    r"|Niveau (minimum|conseillé).*|Pour ce guide, il faut.*)$")
_PLAIN = frozenset({"ref", "later", "total", "not_used"})
_WHERE = _PLAIN | {"at", "near", "buy_from", "see", "or", "in_place", "obtain", "drop", "rate", "monsters", "place", "against", "capture", "zaap"}
_LIST = re.compile(r".*\b(un|une) de ces .* :$")  # one of the lines below is enough
_DONE = frozenset({"ref", "have_done", "steps", "or", "done_list"})


def _said(unit: Unit) -> str:
    return hand.table().get(unit.get("hand", ""), "").lstrip("?^")


def _phrase(unit: Unit) -> str:
    path = unit.get("path") or [{}]
    return path[0].get("key", "") if path[0].get("do") == "phrase" else ""


def _optional(unit: Unit) -> bool:
    return "optional" in unit.get("when", ())


def _all_optional(rows: list[tuple[dict[str, Any], Unit]]) -> bool:
    """ "(Optional) Prepare the following resources:": said of the whole list."""
    return _optional(rows[0][1]) and not things(rows[0][1])


def optional_things(step: dict[str, Any]) -> set[int]:
    return {item for kind, rows in sections(step) if kind == "bring" for _, unit in rows if _all_optional(rows) or _optional(unit) for item, _ in things(unit)}


def _codes(unit: Unit) -> set[str]:
    return {fact["do"] for fact in unit.get("path", ())}


def things(unit: Unit) -> list[tuple[int, int | None]]:
    return [(fact["item"], fact.get("quantity")) for fact in unit.get("path", ()) if "item" in fact and fact["do"] in ("ref", "obtain")]


def _title(unit: Unit) -> bool:
    if not unit.get("list"):
        path = unit.get("path", ())
        return _said(unit).endswith(" :") or "hand" not in unit and len(path) == 1 and path[0]["do"] in ("ref", "quest") and "quest" in path[0]
    return "hand" in unit or _codes(unit) <= {"named", "quest", "ref", "phrase", "done_list", "quest_moves"} and not things(unit)


def _opens(unit: Unit) -> str:
    """The section this unit starts, if any."""
    text, key = _said(unit), _phrase(unit)
    if key == "prepare_list" or _BRING.match(text):
        return "bring"
    if _SOME.match(text):
        return "some"
    if key in ("prerequisites", "prerequisites_optional", "level_advised") or _NEEDS.match(text):
        return "needs"
    if "hand" in unit or not _codes(unit):
        return ""
    return "needs" if unit["path"][0]["do"] in ("have_done", "done_list") and _codes(unit) <= _DONE else ""


def _belongs(unit: Unit, section: str) -> bool:
    if "hand" in unit:
        return section != "needs" and ("× {item:" in _said(unit) or bool(things(unit))) and _codes(unit) <= _WHERE | {"end_quest"}
    if section == "needs":
        return _codes(unit) <= _DONE and any(kind in fact for fact in unit["path"] for kind in ("guide", "quest", "achievement")) and not things(unit) and not _back(unit)
    return bool(things(unit)) and _codes(unit) <= _WHERE


def sections(step: dict[str, Any]) -> Iterator[tuple[str, list[tuple[dict[str, Any], Unit]]]]:
    """(section, title and lines) in the order of the step; what nobody read does not end a list."""
    kind, rows = "", []
    for action in step["actions"]:
        for unit in action.get("units", ()):
            if unit.get("advice") or not unit.get("path") and "hand" not in unit:
                continue
            opens = _opens(unit) or ("bring" if not kind and action["type"] == "prepare" and action["checklist"] and things(unit)
                                     else "needs" if step["step"] == 1 and _follows(unit) else "")
            if opens and not (opens == kind == "needs"):
                if rows:
                    yield kind, rows
                kind, rows = opens, [(action, unit)]
            elif kind and (opens or _title(unit) and kind != "needs" or _belongs(unit, kind)):
                rows.append((action, unit))
            else:
                if rows:
                    yield kind, rows
                kind, rows = "", []
    if rows:
        yield kind, rows


def _follows(unit: Unit) -> bool:
    """Another guide named alone on the first page: to follow before this one."""
    path = unit.get("path", ())
    return "hand" not in unit and len(path) == 1 and path[0]["do"] in ("ref", "end_quest") and "guide" in path[0] and not _back(unit)


def _back(unit: Unit) -> bool:
    """ "Step 12", of this guide: where to go on, not something to have done."""
    path = unit.get("path", ())
    return len(path) == 1 and path[0].get("step", 1) != 1


def asked(steps: Iterable[dict[str, Any]], facts: Facts) -> Iterator[tuple[int, int, int | None, int]]:
    """(step, item, quantity, quest or list) of every list to bring: two lists for two quests add up."""
    steps = list(steps)
    here = {(action.get("quest") or {}).get("dofusdb_quest_id") for step in steps for action in step["actions"]}
    for step in steps:
        for kind, rows in sections(step):
            title, optional = 0, _all_optional(rows)
            for _, unit in rows if kind == "bring" else ():
                if optional or _optional(unit):  # said as such in the notes, never counted as needed
                    continue
                if _title(unit) and ((named := _heading(unit, facts, here)) or "in_place" in _codes(unit)):
                    title = named  # none: a quest named as nowhere in the game
                elif not {"or", "in_place"} & _codes(unit):
                    yield from ((step["step"], item, quantity, title) for item, quantity in things(unit))


def _heading(unit: Unit, facts: Facts, here: set[int | None]) -> int:
    """The quest a list is for, by its name: a guide may keep an old name, or one two quests share."""
    fact = next((fact for fact in unit.get("path", ()) if "quest" in fact or fact["do"] == "named"), {})
    if "quest" in fact:
        return int(fact["quest"])
    name = facts.text(fact["name"]) if fact else _said(unit).removesuffix(" :")
    quests = facts.quests_named(name)
    return next((quest for quest in quests if quest in here), quests[0] if quests else -fact["name"] if fact else 0)


def totals(steps: Iterable[dict[str, Any]]) -> dict[int, int]:
    """Item -> what the source itself writes "for the entire guide"."""
    found: dict[int, int] = {}
    for unit in (unit for step in steps for action in step["actions"] for unit in action.get("units", ())):
        item = 0
        for fact in unit.get("path", ()):
            item = fact.get("item", item)
            if fact["do"] == "total" and item and fact.get("count"):
                found[item] = max(found.get(item, 0), int(fact["count"]))
    return found


def strip(steps: list[dict[str, Any]], level: int | None, counted: dict[int, int | None],
          write: Callable[[Unit], list[Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """(steps without those lines, notes of "Ressources", lines of "À faire")."""
    steps = copy.deepcopy(steps)
    notes: list[dict[str, Any]] = []
    needs: list[dict[str, Any]] = []
    for step in steps:
        gone: list[Unit] = []
        for kind, rows in sections(step):
            leaving = [_all_optional(rows) or _optional(unit) or _leaves(unit, kind, counted) for _, unit in rows]
            for index in reversed(range(len(rows))):
                if _title(rows[index][1]):  # a title goes with all that is under it, up to the next title
                    under = list(itertools.takewhile(lambda row: not _title(rows[row][1]), range(index + 1, len(rows)))) or [index + 1]
                    leaving[index] = _phrase(rows[index][1]) == "prerequisites" and index + 1 == len(rows) or all(row < len(rows) and leaving[row] for row in under)
            going = [unit for (_, unit), leaves in zip(rows, leaving, strict=True) if leaves]
            gone += going
            told = needs if kind == "needs" else notes
            told += [{"step": step["step"], "t": _joined([write(unit) for unit in units])} for units in _sentences(kind, going, level)]
        if gone:
            step["ready"] = True
            for action in step["actions"]:
                action["units"] = [unit for unit in action.get("units", ()) if not any(unit is one for one in gone)]
    return steps, notes, needs


def _sentences(kind: str, going: list[Unit], level: int | None) -> Iterator[list[Unit]]:
    """Units to write together: a condition and what it asks, two sides of an "or"."""
    if going and (kind == "some" or _LIST.match(_said(going[0]))):
        yield going
        return
    optional, open_side = False, []
    for unit in going:
        if kind == "needs":
            optional = optional or _phrase(unit) == "prerequisites" and _optional(unit)
            if _phrase(unit) in ("prerequisites", "prerequisites_optional") or _codes(unit) == {"done_list"} or _title(unit) and "hand" in unit:
                continue
            if _phrase(unit) == "level_advised" and unit["path"][0]["n"][-1] == level:
                continue
            yield [{**unit, "when": [*unit.get("when", ()), "optional"]} if optional else unit]
        elif things(unit) and "hand" not in unit and (_optional(unit) or not things(going[0]) and _optional(going[0])):
            yield [{**unit, "when": ["optional"]}]
        elif not _title(unit) and _codes(unit) != {"phrase"} and ("hand" in unit or open_side or _codes(unit) - {"ref", "total"}):
            open_side.append(unit)
            if not unit.get("path") or unit["path"][-1]["do"] != "or":
                yield open_side
                open_side = []
    if open_side:
        yield open_side


def _joined(parts: list[list[Any]]) -> list[Any]:
    runs: list[Any] = []
    for part in parts:
        before = "".join(run[0] for run in runs)
        if runs and part:
            runs.append([" " if before.endswith((" :", " ou")) else ", "])
            part = part if len(part[0]) > 1 else [[part[0][0][:1].lower() + part[0][0][1:]], *part[1:]]
        runs += part
    return [*runs[:-1], [runs[-1][0].removesuffix(" :"), *runs[-1][1:]]] if runs else runs


def _leaves(unit: Unit, kind: str, counted: dict[int, int | None]) -> bool:
    if kind != "bring" or "hand" in unit:
        return True
    return all(item in counted and (counted[item] is None or (quantity or 1) <= counted[item]) for item, quantity in things(unit))


def lost(before: dict[str, Any], after: dict[str, Any], tokens: Callable[[list[Unit]], list[tuple[Any, ...]]],
         told: set[tuple[Any, ...]], text: str, counted: dict[int, int | None], level: int | None) -> list[str]:
    """What left the step without being in the header: checked from the facts, whatever ``strip`` decided."""
    problems = []
    for old, new in zip(before["actions"], after["actions"], strict=True):
        kept = list(new.get("units", ()))
        for unit in old.get("units", ()):
            if kept and unit == kept[0]:
                kept.pop(0)
                continue
            wanted = tokens([unit])
            for index, token in enumerate(wanted):
                if token[0] == "item" and token[1] in counted or token in told or token == ("step", 1):
                    continue
                following = wanted[index + 1] if index + 1 < len(wanted) else ("",)
                if token[0] == "x" and following[0] == "item" and (counted.get(following[1]) or token[1]) >= token[1]:
                    continue
                if _title(unit) and token[0] in ("quest", "item"):
                    continue  # the title of a list
                problems.append(f"action {old['n']} : {token} n'est ni au centre ni dans l'en-tête")
            advised = next((fact["n"][-1] for fact in unit.get("path", ()) if fact.get("key") == "level_advised"), level)
            if advised != level and f"conseillé : {advised}" not in text:
                problems.append(f"action {old['n']} : niveau conseillé {advised} perdu")
        if kept:
            problems.append(f"action {old['n']} : ligne ajoutée ou déplacée")
    return problems
