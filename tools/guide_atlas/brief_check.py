"""Proof that ``brief`` only took out what the player reads elsewhere.

Read from the two written guides, line by line, without the rules of ``brief``:
every answer, amount, object, monster, fight, NPC and step number of the whole guide
is still there, in the same order, and each word that went has its reason.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

from app.modules.encyclopedia.services.guide_atlas_worlds import TWELVE
from tools.guide_atlas import opponents, unclear, worlds
from tools.guide_atlas.facts import Facts
from tools.guide_atlas.fidelity import written
from tools.guide_atlas.layout import text

Token = tuple[Any, ...]
WAY = frozenset({"walk", "at"})
_FIGHT = re.compile(r"\bcombats?\b", re.I)
_NOT_KNOWN = re.compile("|".join(map(re.escape, (opponents.UNKNOWN, opponents.UNKNOWN_BOTH, opponents.UNKNOWN_MODE))))
_ENDS = re.compile(r"\bterminer(?: la quête| les quêtes)? $|^(?:\d+\. )?Quêtes? terminées? : $")
_NOISE = re.compile(r"\(ce PNJ\)|\(photo à ajouter\)|adversaire inconnu|solo ou groupe : inconnu|^(?:\d+\. )?Vérifier que vous avez\b|\bparler (?:enfin |ensuite )?à nouveau\b|\bles marches\b", re.I)


_NUMBER = re.compile(r"^\d+\. ")  # one number for a whole way: the next ones follow
_WORD = re.compile(r"[a-zà-ÿœæ]{3,}|\d+")
_WAY_LINE = re.compile(r"^(?:Aller|Arriver|Sortir|Monter|Descendre|Prendre|Passer par|Traverser|Entrer|Rejoindre)\b[^«:;]*$")
_LEAVES = re.compile(r"\([^()]*(?:adversaire inconnu|solo ou groupe : inconnu|solo ou groupe et adversaire : inconnus)|[Vv]érifier que vous avez|[Pp]arler (?:enfin |ensuite )?(?:à|de) nouveau|(?:les|la) quêtes? [^:]*$"
                     r"|\bpour terminer\b.*$|\bterminer la quête\b|Quêtes? terminées? :|(?:peut|peuvent) commencer(?: contre)?|\b[Uu]n combat(?: en solo| de groupe)?(?: contre)?\b|les marches|les escaliers|\(ce PNJ\)|\(photo à ajouter\)|\b[Cc]lés?\b")
_FREE = frozenset({"pour", "quête", "quêtes"})


def lost(whole: dict[str, Any], short: dict[str, Any], facts: Facts) -> list[str]:
    """What the short guide no longer says, or says without its whole guide."""
    problems = []
    if [step["id"] for step in whole["steps"]] != [step["id"] for step in short["steps"]]:
        return ["étapes ou ordre différents du guide complet"]
    same = {key for key in whole if key not in ("steps", "counts", "header", "fingerprint")}
    problems += [f"{key} : différent du guide complet" for key in sorted(same) if whole[key] != short.get(key)]
    for before, after in zip(whole["steps"], short["steps"], strict=True):
        problems += [f"étape {before['n']} : {found}" for found in _step(before, after, facts, whole["id"])]
    return problems


def _shown(step: dict[str, Any]) -> list[dict[str, Any]]:
    return [line for line in step["lines"] if "conseil" not in line.get("r", ())]


def _step(before: dict[str, Any], after: dict[str, Any], facts: Facts, guide: str) -> list[str]:
    problems = [f"{key} : changé" for key in ("at", "quests", "world") if before.get(key) != after.get(key)]
    ids = [line["id"] for line in before["lines"]]
    kept = [line["id"] for line in after["lines"]]
    if [name for name in ids if name in set(kept)] != [name for name in kept if name != "a0" or name in ids] or set(kept) - {*ids, "a0"}:
        problems.append("lignes dans un autre ordre ou inconnues")
    problems += ["conseil perdu"] if _advice(before) != _advice(after) else []
    old, new = _shown(before), _shown(after)
    problems += _in_order([token for token in written(old, facts) if token[0] not in WAY], [token for token in written(new, facts) if token[0] not in WAY], _ended(old))
    names, left = _names(old), _names(new)
    gone = names - left - Counter({("quest", quest): count for quest, count in _ended(old).items()})
    problems += [f"nom perdu : {sorted(map(str, gone))[:4]}"] if gone else []
    problems += [f"nom ajouté : {sorted(map(str, left - names))[:4]}"] if left - names else []
    problems += _words(old, new, {key.partition("/")[2] for key in unclear.SOLVED if key.startswith(f"{guide}.{before['n']}/")})
    problems += _fights(old, new)
    problems += _trips(before, after, facts)
    problems += [f"mot de trop : {text(line)[:80]!r}" for line in new if _NOISE.search(" ".join(run[0] for run in line["t"] if len(run) == 1 and "«" not in run[0]))]
    return problems


def _advice(step: dict[str, Any]) -> list[str]:
    return [line["id"] for line in step["lines"] if "conseil" in line.get("r", ())]


def _ended(lines: list[dict[str, Any]]) -> Counter[int]:
    """Quests a line only ends: the top bar names the one under way."""
    found: Counter[int] = Counter()
    for line in lines:
        ends = False
        for run in line["t"]:
            if len(run) == 1:
                ends = bool(_ENDS.search(run[0])) or ends and run[0] in (", ", " et ")
            elif ends and run[1] == "quest":
                found[run[2]] += 1
    return found


def _in_order(old: list[Token], new: list[Token], ended: Counter[int]) -> list[str]:
    left = iter(new)
    head = next(left, None)
    gone = Counter(ended)
    missing = []
    for token in old:
        if token == head:
            head = next(left, None)
        elif token[0] == "quest" and gone[token[1]] > 0:
            gone[token[1]] -= 1
        else:
            missing.append(token)
    found = [f"perdu : {missing[:4]}"] if missing else []
    return found + ([f"ajouté ou déplacé : {head}"] if head is not None else [])


def _names(lines: list[dict[str, Any]]) -> Counter[Token]:
    return Counter((run[1], run[2]) for line in lines for run in line["t"] if len(run) == 3 and run[1] != worlds.AWAY)


def _words(old: list[dict[str, Any]], new: list[dict[str, Any]], solved: set[str]) -> list[str]:
    """Words written by Atlas, outside the ways: each is still there, or is one of those the owner no longer wants."""
    kept = set(_WORD.findall(" ".join(map(text, new)).casefold()))
    honest = {line["id"] for line in new if "inconnu" in text(line)} | solved
    gone = {word for line in old if line["id"] not in honest and not _WAY_LINE.match(text(line)) for run in line["t"] if len(run) == 1 for word in _WORD.findall(_LEAVES.sub(" ", _NUMBER.sub("", run[0])).casefold())} - kept - _FREE
    return [f"mots perdus : {sorted(gone)[:6]}"] if gone else []


def _fights(old: list[dict[str, Any]], new: list[dict[str, Any]]) -> list[str]:
    count = [sum(len(_FIGHT.findall(run[0])) for line in lines for run in line["t"] if len(run) == 1) for lines in (old, new)]
    unknown = {line["id"] for line in old if _NOT_KNOWN.search(text(line))}
    listed = sum("info" in line.get("r", ()) for line in new)
    return (["combat perdu"] if count[0] != count[1] else []) + (["adversaire inconnu absent des infos à compléter"] if unknown and not listed else [])


def _trips(before: dict[str, Any], after: dict[str, Any], facts: Facts) -> list[str]:
    """A position may leave only for the next one of the World of the Twelve; maps walked only for a position that is copied."""
    old, new = _places(before), _places(after)
    problems = []
    rest = iter(old)
    for place in new:
        if place not in rest:
            return [f"position ajoutée ou déplacée : {place[0]}"]
    goes = {place for place, _ in _goals(after)}
    dropped = [place for place in (Counter(old) - Counter(new)) if place[1] != TWELVE or not goes or not _only_a_start(before, place[0])]
    problems += [f"position perdue : {dropped[0][0]}"] if dropped else []
    walks = [sum(token[1] for token in written(_shown(step), facts) if token[0] == "walk") for step in (before, after)]
    said = {place for place, _ in _goals(before)}
    fresh = [place for place, _ in _goals(after) if place not in said or walks[0] != walks[1]]
    if walks[1] > walks[0] or walks[1] < walks[0] and not any(place in facts.outside for place in fresh):
        problems.append("chemin perdu sans position d'arrivée")
    return problems


def _only_a_start(step: dict[str, Any], place: tuple[int, int]) -> bool:
    """The whole guide goes there, then walks on at once: a door, a passage, maps. A place followed by another one is one to pass by."""
    lines = _shown(step)
    found = False
    for line, after in zip(lines, [*lines[1:], None], strict=True):
        if any(spot == place for spot, _ in worlds.positions(line["t"])):
            found = True
            if after is None or not _WAY_LINE.match(text(after)) or text(after).startswith("Aller en ["):
                return False
    return found


def _places(step: dict[str, Any]) -> list[tuple[tuple[int, int], str]]:
    return [place for line in _shown(step) for place in worlds.positions(line["t"])]


def _goals(step: dict[str, Any]) -> list[tuple[tuple[int, int], str]]:
    """"Aller en [x,y]", alone on its line."""
    return [place for line in _shown(step) if line["t"][0] == ["Aller en "] and len(line["t"]) == 2 for place in worlds.positions(line["t"]) if place[1] == TWELVE]


__all__ = ["lost"]
