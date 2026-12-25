"""Against whom a fight is when the source does not say it: only what the game proves.

Proofs, in order: a quest of the step asks to beat a monster with the name of the
NPC who starts the fight, or named by the chosen answer; a quest sentence or the
answer itself says to fight that NPC; without an answer, the game gives that NPC
one that does ("Attaquer le Koffrefor Esseulé"); the only fight of a quest that asks for one
single fight; a quest sentence that names them all, the NPC spoken to among them ("Battre X et Y"), or a band by its
number and its name ("Vaincre les Trois Crânes": the game has exactly three, made together);
when the step leaves its quest unsaid, a quest of the guide that beats that NPC at that position. Otherwise nothing is written.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from copy import deepcopy
from typing import Any

from tools.guide_atlas.facts import Facts

UNKNOWN = "adversaire inconnu"
UNKNOWN_BOTH = "solo ou groupe et adversaire : inconnus"
UNKNOWN_MODE = "solo ou groupe : inconnu"
FIGHTS = frozenset({"fight", "solo_fight", "group_fight"})
IN_ONE_FIGHT = 6  # quest objective "beat N X in one fight"
BEATEN = frozenset({IN_ONE_FIGHT, 14, 16})
_ATTACK = r"(?:attaquer|combattre|affronter|vaincre|battre|défier|éliminer|terrasser)"
_TARGET = re.compile(rf"\b{_ATTACK} (?:l[ea] |l')?([^.,;!?]+)", re.I)
# "L'attaquer", "Attaquer le tavernier": the answer is given to that NPC; a capital would name someone else.
_TOLD = re.compile(rf"^{_ATTACK} (.+?)\.?$", re.I)
_BAND = re.compile(rf"^{_ATTACK} les (deux|trois|quatre|cinq|six) ([a-zà-ÿ'-]+?)s\.?$", re.I)
_PAIR = re.compile(r" et (?!ses |son |sa |leurs? )", re.I)
_NUMBERS = {"deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6}
_AT_HIM = re.compile(rf"\b(?i:l'{_ATTACK}|l[ea] {_ATTACK}|se défendre|relever (?:le|son) défi)\b|^(?i:{_ATTACK}) (?:l[ea] |l')[a-zà-ÿ-]+[.!]?$")


def complete(steps: list[dict[str, Any]], quests: list[list[int]], facts: Facts) -> list[dict[str, Any]]:
    """The steps with ``foes`` on each fight whose opponents the game gives."""
    steps = deepcopy(steps)
    unknown = [(found, _place(step)) for step, ids in zip(steps, quests, strict=True) for found in _unknown(step, ids)]
    left = []
    for (fact, npcs, said, ids), place in unknown:
        foes = _by_name(fact, npcs, said, ids, facts)
        if foes:
            fact["foes"] = foes
        else:
            left.append((fact, npcs, ids, place))
    _only_fight(steps, quests, left, facts)
    whole = list(dict.fromkeys(quest for ids in quests for quest in ids))
    for (fact, npcs, _, ids), place in unknown:
        if place and not ids and "foes" not in fact and (foes := _in_guide(npcs, place, whole, facts)):
            fact["foes"] = foes
    for step in steps:
        for _, fact in _fights(step):
            _once(fact, facts)
    return steps


def _place(step: dict[str, Any]) -> tuple[int, int] | None:
    where = step.get("position")
    return (where["x"], where["y"]) if where else None


def _fights(step: dict[str, Any]) -> Iterator[tuple[dict[str, Any], dict[str, Any]]]:
    for action in step["actions"]:
        for unit in action.get("units", ()):
            if not unit.get("advice"):
                yield from ((unit, fact) for fact in unit.get("path", ()) if fact["do"] in FIGHTS)


def _unknown(step: dict[str, Any], quests: list[int]) -> Iterator[tuple[dict[str, Any], list[int], list[int], list[int]]]:
    """Each fight without opponents: the NPC spoken to on its line, the answers given, the quests."""
    npcs: list[int] = []
    for action in step["actions"]:
        for unit in action.get("units", ()):
            path = unit.get("path", ())
            talks = [fact for fact in path if fact["do"] == "talk"]
            npcs = talks[-1].get("npcs") or npcs if talks else npcs
            if unit.get("advice") or any("monster" in fact or fact["do"] == "versus" for fact in path):
                continue
            said = [fact["text"] for fact in path if fact["do"] == "say"]
            for fact in path:
                if fact["do"] in FIGHTS and "foes" not in fact:
                    yield fact, npcs if talks else [], said, quests


def _by_name(fact: dict[str, Any], npcs: list[int], said: list[int], quests: list[int], facts: Facts) -> list[dict[str, Any]]:
    names = {facts.name("npcs", npc).casefold() for npc in npcs} - {""}
    answers = " ".join(facts.text(text) for text in said)
    allies = {facts.name("monsters", ally).casefold() for ally in fact.get("allies", ())}
    asked = _asked(quests, facts, BEATEN)
    found = [row for row in asked if (name := facts.name("monsters", row["monster"]).casefold()) not in allies
             and (name in names or re.search(rf"\b{_ATTACK} (?:l[ea]s? |l')?{re.escape(name)}\b", answers, re.I))]
    if found:
        return found[:1]
    sentences = _sentences(quests, facts)
    together = _together(names - allies, sentences, facts)
    if together:
        return together
    # Half of a pair is not the whole fight; "X et ses hommes" still names X.
    told = " ".join(sentence for sentence in sentences if not _PAIR.search(sentence))
    attacked = _attacked(answers, facts)
    if attacked and facts.name("monsters", attacked).casefold() not in allies:
        return [{"monster": attacked}]
    for name in sorted(names - allies):
        fought = re.search(rf"\b{_ATTACK} (?:l[ea]s? |l')?{re.escape(name)}\b", f"{told} {answers}", re.I)
        monsters = facts.monsters_named(name) if fought or _AT_HIM.search(answers) or not said and _fights_back(name, npcs, facts) else []
        if monsters:
            return [{"monster": monsters[0]}]
    return []


def _in_guide(npcs: list[int], place: tuple[int, int], quests: list[int], facts: Facts) -> list[dict[str, Any]]:
    """A step that leaves its quest unsaid: a quest of the guide asks to beat that very NPC at that very position."""
    names = {facts.name("npcs", npc).casefold() for npc in npcs} - {""}
    return next(([foe] for quest in quests for row in (facts.quests.get(quest) or {}).get("objectives", ())
                 if (spot := facts.spot(row)) and spot[0] == place and (foe := next(iter(_beaten([row])), None))
                 and facts.name("monsters", foe["monster"]).casefold() in names), [])


def _sentences(quests: list[int], facts: Facts) -> list[str]:
    return [facts.objective_text(row["id"]) for quest in quests for row in (facts.quests.get(quest) or {}).get("objectives", ())]


def _together(spoken: set[str], sentences: list[str], facts: Facts) -> list[dict[str, Any]]:
    """"Battre X et Y", said of the NPC who starts the fight: X and Y, each a monster of that very name."""
    for match in filter(None, map(_TOLD.match, sentences)):
        named = re.split(r", | et ", match[1])
        monsters = [facts.monsters_named(name) for name in named]
        if len(named) > 1 and all(monsters) and spoken & {name.casefold() for name in named}:
            return [{"monster": found[0]} for found in monsters]
    return []


def _band(quests: list[int], facts: Facts) -> list[dict[str, Any]]:
    """"Vaincre les Trois Crânes": the monsters that bear that last name: that very number, made together (their IDs follow)."""
    for match in filter(None, map(_BAND.match, _sentences(quests, facts))):
        monsters = facts.monsters_of_family(match[2])
        if len(monsters) == _NUMBERS[match[1].casefold()] == monsters[-1] - monsters[0] + 1:
            return [{"monster": monster} for monster in monsters]
    return []


def _fights_back(name: str, npcs: list[int], facts: Facts) -> bool:
    """The game gives this NPC an answer that says to fight them, by name."""
    said = re.compile(rf"{_ATTACK} (?:l[ea]s? |l')?{re.escape(name)}\b", re.I)
    return any(said.match(facts.text(text)) for npc in npcs for text in facts.npc_replies(npc))


def _attacked(answers: str, facts: Facts) -> int:
    """"Attaquer le chafer millénaire": the monster the answer names, whole."""
    for match in _TARGET.finditer(answers):
        words = match.group(1).split()
        for size in range(len(words), 0, -1):
            found = facts.monsters_named(" ".join(words[:size]))
            if found:
                return found[0]
    return 0


def _asked(quests: list[int], facts: Facts, kinds: frozenset[int]) -> list[dict[str, Any]]:
    return _beaten((row for quest in quests for row in (facts.quests.get(quest) or {}).get("objectives", ())), kinds)


def _beaten(rows: Iterable[dict[str, Any]], kinds: frozenset[int] = BEATEN) -> list[dict[str, Any]]:
    return [{"monster": row["monster"], **({"quantity": row["quantity"]} if row["type"] == IN_ONE_FIGHT and row.get("quantity", 1) > 1 else {})}
            for row in rows if row.get("monster") and row["type"] in kinds]


def _only_fight(steps, quests, left, facts) -> None:
    """A quest with one fight to win and, in the whole guide, one fight: they are the same."""
    count: dict[int, int] = defaultdict(int)
    named: dict[int, set[int]] = defaultdict(set)
    for step, ids in zip(steps, quests, strict=True):
        fights = sum(1 for _ in _fights(step))
        beaten = {fact["monster"] for action in step["actions"] for unit in action.get("units", ())
                  for fact in unit.get("path", ()) if "monster" in fact}
        for quest in ids:
            count[quest] += fights
            named[quest] |= beaten
    unnamed = Counter(quest for _, _, ids, _ in left for quest in ids)
    for fact, npcs, ids, place in left:
        asked = [row for quest in ids if count[quest] == 1 for row in _asked([quest], facts, BEATEN)]
        kinds = [row["type"] for quest in ids for row in (facts.quests.get(quest) or {}).get("objectives", ()) if row.get("monster")]
        if len(asked) == 1 and kinds == [IN_ONE_FIGHT] and asked[0]["monster"] not in {*named[ids[0]], *fact.get("allies", ())}:
            if _there(ids, npcs, place, facts):
                fact["foes"] = asked
        elif band := _band([quest for quest in ids if unnamed[quest] == 1], facts):
            fact["foes"] = band


def _there(quests: list[int], npcs: list[int], place: tuple[int, int] | None, facts: Facts) -> bool:
    """Whether the game puts that one fight where the step is, or where it puts the NPC of the line."""
    rows = [row for quest in quests for row in (facts.quests.get(quest) or {}).get("objectives", ())]
    fight = next(row for row in rows if row["type"] == IN_ONE_FIGHT and row.get("monster"))
    spot = facts.spot(fight)
    if spot is None or spot[0] == (0, 0):  # the game does not say where: a dungeon boss is met later, in its dungeon
        return not facts.is_boss(fight["monster"])
    if place and abs(spot[0][0] - place[0]) + abs(spot[0][1] - place[1]) <= 1:
        return True
    return any(row.get("npc") in npcs and facts.spot(row) == spot for row in rows)


def _once(fact: dict[str, Any], facts: Facts) -> None:
    """Two forms of one monster have one name: it is written once."""
    seen: set[str] = set()
    kept = []
    for row in fact.get("foes", ()):
        name = facts.name("monsters", row["monster"]) if set(row) == {"monster"} else ""
        if name and name in seen:
            continue
        seen.add(name)
        kept.append(row)
    if kept:
        fact["foes"] = kept


# --- What a line says of its fight -------------------------------------------------

_STARTED = re.compile(r"(?<!avant de )(?<!celui qui )(?P<how>\bpour lancer (?:le|un)|\blance (?:le|un)|\b[Ll]ancer (?:le|un)|(?<!\w)[Uu]n)(?: second| deuxième| autre)? combat(?P<kind> tactique)?(?P<mode> en solo| de groupe)?(?!\w)")
_BEGINS = re.compile(r"^(?: tactique)?(?: en solo| de groupe)? (?:peut commencer|commence)(?!\w)")
_MODE = re.compile(r"\ben groupe\b|\bà plusieurs\b|\bpersonnages?\b|\bjoueurs\b|\ben solo\b|\bde groupe\b|\bà \d+ au maximum\b|\bà 2 au plus\b", re.I)
_NAMED = re.compile(r"\bcontre\b|: (?:\d|vague |les monstres )|\(\d(?! vagues)| de \d+ monstres|:$", re.I)


def tell_unknown(row: dict[str, Any], after: dict[str, Any] | None) -> None:
    """A fight the line starts without saying against whom, or how many may join: the line says it is unknown."""
    if after and after["t"][0][0].startswith("Vaincre "):
        return  # the next line names them
    text = "".join(run[0] for run in row["t"])
    if any(said in text for said in ("Conseil à écrire", UNKNOWN, UNKNOWN_BOTH, UNKNOWN_MODE)):
        return
    for index, run in enumerate(row["t"]):
        found = _STARTED.search(run[0]) if len(run) == 1 else None
        if found is None:
            continue
        rest = run[0][found.end():] + "".join(mine[0] for mine in row["t"][index + 1:])
        begins = found["how"] not in ("un", "Un") or bool(_BEGINS.match(rest))
        if after and "Conseil à écrire" in after["t"][0][0]:
            rest = rest.rstrip(" :")  # the colon announced advice, not the opponents
        if not begins:
            return
        known = found["mode"] or _MODE.search(rest) or re.search(r"\bseul\b", rest)
        named = _NAMED.search(rest) or any(len(mine) > 1 and mine[1] in ("monster", "boss") for mine in row["t"][index + 1:])
        if named and (known or found["how"].endswith("un") or found["how"] == "Un"):
            return  # "lance un combat" speaks of what may happen, not of the fight of the step
        told = f"{run[0][:found.end()]} ({UNKNOWN_MODE if named else UNKNOWN if known else UNKNOWN_BOTH}){run[0][found.end():]}"
        run[0] = re.sub(r"\) \((?=\d+ vagues\))", ", ", told)
        return
