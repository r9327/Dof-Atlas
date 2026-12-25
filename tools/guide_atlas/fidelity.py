"""Gesture by gesture: what Atlas wrote against what the source says. Any gap blocks the guide.

Two independent comparisons, both in order, step by step:

- ``written``: the positions, walks, quantities, replies and game IDs of the
  source facts against those read back from the French lines;
- ``read``: the positions, walks and game IDs of the raw page against those of
  the facts (only where the owner's private copy of the source is present).
"""
from __future__ import annotations

import html
import re
from collections import Counter
from typing import Any

from tools.ganymede_guides import hand
from tools.guide_atlas import catalog, rewrites
from tools.guide_atlas.arrivals import START
from tools.guide_atlas.facts import Facts
from tools.guide_atlas.french import answer
from tools.guide_atlas.lines import Writer
from tools.guide_atlas.words import DIRECTIONS, SILENT

Token = tuple[Any, ...]
_WAYS = {text: way for way, text in DIRECTIONS.items()}
_WRITTEN = re.compile(
    rf"\[(?P<x>-?\d+),(?P<y>-?\d+)\]|\b(?P<maps>\d+) maps? (?P<way>{'|'.join(map(re.escape, sorted(_WAYS, key=len, reverse=True)))})"
    r"|\b(?P<quantity>\d+) × |(?:(?:répondre|(?<=») ou) « (?P<said>[^«»]*) »|^(?:\d+\. )?« (?P<listed>[^«»]*) »(?: \([^()]*\))?$)|guide « (?P<title>[^«»]*) »|étape (?P<step>\d+)"
    r"|(?P<kind>objet|monstre|donjon|quête) n° (?P<id>\d+)", re.I)
_RAW_AT = re.compile(r"\[\s*(?:zaap\s*:\s*)?(-?\d{1,3})\s*,\s*(-?\d{1,3})\s*\]", re.I)
_RAW_WALK = re.compile(r"(?<![\d,])(\d{1,2}) maps? (?:to the )?(?:up|down|left|right|top|bottom|north|south|east|west|back|behind|below|above|lower|upper)", re.I)
_OTHER_CASE = re.compile(r"\b(?:[Ss]inon|[Ss]ans|[Oo]u)\b")
_RAW_TAG = re.compile(r"<(item|monster|quest|dungeon|guide)\b[^>]*?\b(?:dofusdb|dofusdbid|data-id|id)=\"(\d+)\"")
KINDS = {"item": "objet", "monster": "monstre", "dungeon": "donjon", "quest": "quête"}
_KIND = {french: kind for kind, french in KINDS.items()}


def expected(units: list[dict[str, Any]], facts: Facts, guide: int) -> list[Token]:
    """Everything of the source facts that can be read back from a line."""
    out: list[Token] = []
    for unit in units:
        if unit.get("said"):
            continue
        if "hand" in unit and not unit.get("advice"):
            out += _by_hand(unit, facts, guide)
            continue
        for fact in unit.get("path", ()):
            if fact["do"] == "phrase":
                continue
            if fact["do"] == "walk":
                out.append(("walk", fact["maps"], DIRECTIONS[fact["to"]]))
            elif isinstance(fact.get("to"), list):
                out.append(("at", *fact["to"]))
            elif fact["do"] == "say" and answer(facts.text(fact["text"])):
                out.append(("say", answer(facts.text(fact["text"]))))
            named = next((kind for kind in KINDS if kind in fact), "")
            if named:
                if fact.get("quantity") and named in ("item", "monster"):
                    out.append(("x", fact["quantity"]))
                out.append((named, fact[named]))
            elif len(fact.get("quests", ())) == 1:
                out.append(("quest", fact["quests"][0]))
            if "guide" in fact and not named:
                if fact["guide"] != guide and fact["guide"] in catalog.GUIDES:
                    out.append(("guide", catalog.title(fact["guide"])))
                if fact.get("step") and (fact["guide"] == guide or fact["step"] != 1):  # step 1 of another guide is the guide itself
                    out.append(("step", fact["step"]))
            if fact.get("quantity") and not named and fact.get("name"):
                out.append(("x", fact["quantity"]))
            for foe in fact.get("foes", ()):
                out += [("x", foe["quantity"])] if foe.get("quantity") else []
                out += [("monster", foe["monster"])] if "monster" in foe else []
            if fact["do"] == "steps":
                out += [("step", fact[key]) for key in ("first", "last") if key in fact]
    return out


def _by_hand(unit: dict[str, Any], facts: Facts, guide: int) -> list[Token]:
    """What the sentence Atlas wrote says, once sure that it names everything its source names, in order."""
    try:
        said = written([{"t": line.runs} for line in Writer(facts, guide).by_hand(unit)], facts)
    except StopIteration:
        return [("phrase écrite à la main", "nomme trop")]
    left = iter(said)
    lost = [token for token in expected([{**unit, "hand": "", "advice": True}], facts, guide)
            if not (token[0] == "say" and hand.table()[unit["hand"]].startswith("^")) and token not in left]
    return [*said, *[("phrase écrite à la main", *token) for token in lost]]


def written(lines: list[dict[str, Any]], facts: Facts) -> list[Token]:
    out: list[Token] = []
    for line in lines:
        text = ""  # neighbouring plain runs are read together, an entity by its ID
        for run in [*line["t"], ["", "end"]]:
            role = run[1] if len(run) > 1 else ""
            if role in ("", "position", "place"):
                text += run[0]
                continue
            out += _plain(text)
            text = ""
            kind = "monster" if role == "boss" else role
            if kind in KINDS and len(run) == 3:
                out.append((kind, run[2]))
    return out


def _plain(text: str) -> list[Token]:
    out: list[Token] = []
    for match in _WRITTEN.finditer(text):
        group = match.groupdict()
        if group["x"]:
            out.append(("at", int(group["x"]), int(group["y"])))
        elif group["maps"]:
            out.append(("walk", int(group["maps"]), group["way"]))
        elif group["quantity"]:
            out.append(("x", int(group["quantity"])))
        elif group["said"] is not None:
            out.append(("say", group["said"]))
        elif group["listed"] is not None:
            out.append(("say", group["listed"]))
        elif group["title"]:
            out.append(("guide", group["title"]))
        elif group["step"]:
            out.append(("step", int(group["step"])))
        else:
            out.append((_KIND[group["kind"].lower()], int(group["id"])))
    return out


def gaps(step: dict[str, Any], source: dict[str, Any], facts: Facts, guide: int) -> list[str]:
    """Differences between one written step and its source facts."""
    problems = []
    rows: dict[str, list[dict[str, Any]]] = {}
    covered: set[int] = set()
    lines = [line for line in step["lines"] if line["id"] != START]
    for line in lines:
        rows.setdefault(_action(line), []).append(line)
        covered.update(line.get("with", ()))
    if rewrites.of(guide, step.get("n", 0)):
        return rewritten(step, source, facts, guide)
    listed = _answers(source, facts)
    order = [int(_action(line)[1:]) for line in lines if not line["id"].endswith("-out")]
    if order != sorted(order):
        problems.append("lignes dans un autre ordre")
    for action in source["actions"]:
        mine, units = rows.get(f"a{action['n']}", []), action.get("units", [])
        if action["n"] in covered and not mine:
            continue  # read with the line that took it in
        if not mine:
            if any(not _silent(unit) for unit in units):
                problems.append(f"action {action['n']} : oubliée")
            continue
        vague = [unit for unit in units if unit.get("advice") and ("more" in unit or "path" not in unit)]
        hinted = [line for line in mine if "conseil" in line.get("r", ())]
        lost = set(expected(vague, facts, guide)) - set(written(hinted, facts))
        if lost:
            problems.append(f"action {action['n']} : conseil sans {sorted(lost, key=str)[:4]}")
        taken = {number for line in mine for number in line.get("with", ()) if f"a{number}" not in rows}
        more = [unit for other in source["actions"] if other["n"] in taken for unit in other.get("units", [])]
        wanted = expected([unit for unit in [*units, *more] if unit not in vague], facts, guide)
        found = [token for token in written([line for line in mine if line not in hinted], facts) if token in wanted or token not in listed]
        if wanted != found:
            missing, added = Counter(wanted) - Counter(found), Counter(found) - Counter(wanted)
            problems.append(f"action {action['n']} : " + (
                f"il manque {list(missing)[:4]}, en trop {list(added)[:4]}" if missing or added else "ordre différent"))
        if action["n"] not in covered and any("hand" not in unit and ("miss" in unit or "path" not in unit) for unit in units) and not any(line.get("r") for line in mine):
            problems.append(f"action {action['n']} : lue en partie, sans le signaler")
    return problems


def rewritten(step: dict[str, Any], source: dict[str, Any], facts: Facts, guide: int) -> list[str]:
    """A step written again by hand: nothing of the source is lost, no place, number or answer is new."""
    entry = rewrites.of(guide, step["n"]) or {}
    units = [unit for action in source["actions"] for unit in action.get("units", ())]
    told_now = [unit for action in source["actions"] if action["n"] in entry.get("told", ()) for unit in action.get("units", ())]
    vague = [unit for unit in units if unit.get("advice") and ("more" in unit or "path" not in unit) and unit not in told_now]
    wanted = Counter(expected([unit for unit in units if unit not in vague], facts, guide))
    wanted.subtract(Counter({tuple(token): 1 for token in entry.get("out", ())}))
    hinted = [line for line in step["lines"] if "conseil" in line.get("r", ())]
    found = Counter(written([line for line in step["lines"] if line not in hinted and line["id"] != START], facts))
    lost = [token for token in set(wanted) if wanted[token] > 0 and not found[token]]
    told = {token for token in [*wanted, *expected(vague, facts, guide), *(("at", *place) for place in _stood(step)), *(("say", answer) for answer in entry.get("said", ())),
                                *(("at", *fact) if isinstance(fact[0], int) else tuple(fact) for fact in entry.get("proved", ())), *_answers(source, facts)]}
    new = [token for token in found if token not in told and token[0] in ("at", "walk", "say", "x")]
    order = [int(_action(line)[1:]) for line in step["lines"] if line["id"] != START and not line["id"].endswith("-out")]
    return [*([f"réécriture : il manque {lost[:6]}"] if lost else []), *([f"réécriture : en trop {new[:6]}"] if new else []),
            *(["lignes dans un autre ordre"] if order != sorted(order) else [])]


def other_case(step: dict[str, Any], source: dict[str, Any]) -> list[str]:
    """ "Otherwise go to [x,y]" read without its first word is one more trip for everybody."""
    asked = any("otherwise" in unit.get("when", ()) for action in source["actions"] for unit in action.get("units", ()) if not unit.get("advice"))
    said = " ".join(run[0] for line in step["lines"] for run in line["t"])
    return ["« sinon » de la source perdu"] if asked and not _OTHER_CASE.search(said) else []


def _answers(source: dict[str, Any], facts: Facts) -> set[Token]:
    """The answers the source gives as a list, one a line, under "choose the following dialogue lines"."""
    units = [unit for action in source["actions"] for unit in action.get("units", ())]
    path = [fact for unit in units for fact in unit.get("path", ())]
    names = {said for fact in path if fact["do"] == "named" for said in (facts.text(fact["name"]).strip(' «»"'), answer(facts.text(fact["name"])))}
    waits = {"Attendre"} if any(fact["do"] == "wait" for fact in path) else set()
    names |= {said[:1].upper() + said[1:] for said in names if said}
    return {("say", said) for said in names | waits | {hand.table()[unit["hand"]].strip("^~ .") for unit in units if "hand" in unit}}


def _stood(step: dict[str, Any]) -> list[list[int]]:
    return [step["at"]] if step["at"] else []


def _action(line: dict[str, Any]) -> str:
    """"a4" for "a4.1" and "a4-2"."""
    return re.split(r"[.-]", line["id"])[0]


def _silent(unit: dict[str, Any]) -> bool:
    path = unit.get("path", ())
    if unit.get("said"):
        return True  # the fight line names those opponents
    if "hand" in unit and hand.table()[unit["hand"]].lstrip("^") == "-":
        return True
    return bool(path) and path[0]["do"] == "phrase" and path[0]["key"] in SILENT or bool(
        unit.get("advice") and path and path[0]["do"] == "phrase" and path[0]["key"] == "fight_steps")


def misread(markup: str, source: dict[str, Any]) -> list[str]:
    """Positions, walks and tagged game IDs of the raw step that the facts do not hold in the same order."""
    raw = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"<br\s*/?>|</(?:p|div|li|h\d|checkbox)>", "\n", markup)))
    tags = [(kind, int(number)) for kind, number in _RAW_TAG.findall(markup)]
    facts = [fact for action in source["actions"] for unit in action.get("units", ()) for fact in unit.get("path", ())]
    problems = []
    for name, wanted, found in (
        ("positions", [(int(x), int(y)) for x, y in _RAW_AT.findall(raw)],
         [tuple(fact["to"]) for fact in facts if isinstance(fact.get("to"), list)]),
        ("déplacements", [int(count) for count in _RAW_WALK.findall(raw)], [fact["maps"] for fact in facts if fact["do"] == "walk"]),
        ("noms du jeu", tags, [(kind, fact[kind]) for fact in facts for kind in (*KINDS, "guide") if kind in fact and not fact.get("untagged")]),
    ):
        if wanted != found:
            missing, added = Counter(wanted) - Counter(found), Counter(found) - Counter(wanted)
            problems.append(f"{name} de la source : il manque {list(missing)[:4]}, en trop {list(added)[:4]}"
                            if missing or added else f"{name} de la source : ordre différent")
    return problems


def unlinked(markup: str, step: dict[str, Any]) -> list[str]:
    """Another guide named in a step whose source links guides, without that one among them."""
    linked = {catalog.title(int(number)) for kind, number in _RAW_TAG.findall(markup) if kind == "guide" and int(number) in catalog.GUIDES}
    named = {name for kind, name, *_ in written(step["lines"], {}) if kind == "guide"} if linked else set()
    return [f"guide « {name} » : la source renvoie à {sorted(linked)}" for name in sorted(named - linked)]
