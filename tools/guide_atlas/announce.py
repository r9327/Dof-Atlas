"""What "À faire" must say before starting: how many characters, which jobs and levels, which achievements.

Read from the lines of the guide itself: nothing is deduced from the game, nothing is announced
that no step asks. Kamas are never announced.
"""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterator
from typing import Any

from tools.guide_atlas.layout import text

_WORDS = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8}
_N = r"(\d+|un|deux|trois|quatre|cinq|six|sept|huit)"
_WHO = r"(?:autres )?(?:personnages?|joueurs?|Brâkmariens?|Bontariens?)"
# (pattern, whether the player comes on top of that number)
_TEAM = ((re.compile(rf"\baide d(?:e |'au moins |')(?:\d+ (?:à|ou) )?{_N} {_WHO}\b"), True),
         (re.compile(rf"\baide d'(un) (?!autres?\b)[A-ZÉ]\w+"), True),
         (re.compile(rf"\b{_N} personnages en tout\b"), False),
         (re.compile(rf"\b[Rr]éunir {_N} personnages\b"), False),
         (re.compile(rf"\bIl faut {_N} personnages\b"), False),
         (re.compile(rf"^Être {_N} joueurs\b"), False),
         (re.compile(rf"^(?:\d+\. )?À {_N} joueurs\b"), False),
         (re.compile(rf"\bPlacer {_N} personnages, vous compris\b"), False))
_TWO_GROUPS = re.compile(rf"\bPlacer {_N} personnages\b.*\bet {_N} autres\b")
_BETTER = re.compile(r"\bl'aide d'autres joueurs\b|\bde préférence (?:en groupe|à plusieurs)\b|\ble faire en groupe\b|\bcombat suivant à plusieurs\b")
_NOT_NEEDED = re.compile(r"\bInutile\b|\bDuo\b|\bau plus\b")

_JOBS = ("Alchimiste", "Bijoutier", "Bricoleur", "Bûcheron", "Chasseur", "Cordonnier", "Façonneur", "Forgemage", "Forgeron", "Joaillomage", "Mineur", "Paysan",
         "Pêcheur", "Sculpteur", "Tailleur", "Éleveur")
_JOB = re.compile(rf"\b({'|'.join(_JOBS)})(?: d[e']| au|,)?(?: niveau)? (\d+)\b")
_SEVERAL = re.compile(rf"\bmétiers ((?:(?:{'|'.join(_JOBS)})(?:, | et )?)+) au niveau (\d+)")
_ALL_OF = re.compile(rf"\baide ((?:d'une? (?:{'|'.join(_JOBS)})(?:, | et )?)+) de niveau (\d+)")
_ANY = re.compile(r"\b(?:un métier(?: de récolte)?(?:, au choix,)?(?: jusqu')?(?:au)?|métier) (?:au )?niveau (\d+)\b", re.I)
_SOLD_TOO = re.compile(r"\b(?:se récolte aussi|expérience|servir\w*|Autre moyen)\b", re.I)
_LEVELLING = frozenset({"2248", "2251"})  # the calendar of the Dolmanax, the guide that raises the jobs level after level

_ACHIEVEMENT = (re.compile(r"\bIl faut (?:aussi )?(?:au moins )?(?P<points>[\d ]+ points de succès)"),
                re.compile(r"\bIl faut \d+ succès, (?P<names>« [^»]+ »(?:(?:, | et )« [^»]+ »)*)"),
                re.compile(r"\b(?:[Vv]érifier que vous avez|[Aa]voir) le succès (?P<name>[^,;:]+)$"))
_REPEATED = 4  # steps named on one line


def add(guide: dict[str, Any]) -> None:
    """New lines at the end of "À faire"; what it says already is not said again."""
    needs = guide["header"]["prerequisites"]
    told = [text(row) for row in needs["told"]]
    for line in (*_team(guide["steps"]), *_better(guide["steps"]), *_jobs(guide, told), *_achievements(guide["steps"], [*told, *(row["name"] or "" for row in needs["achievements"])])):
        needs["told"].append({"step": 1, "t": [[line]]})


def _lines(steps: list[dict[str, Any]]) -> Iterator[tuple[int, str]]:
    for step in steps:
        yield from ((step["n"], text(line)) for line in step["lines"] if "conseil" not in line.get("r", ()))


def _count(said: str) -> int:
    return _WORDS.get(said) or int(said)


def team(said: str) -> int:
    """How many characters a line asks for, the player included; 0 when it asks for nobody."""
    if _NOT_NEEDED.search(said):
        return 0
    pair = _TWO_GROUPS.search(said)
    return max([_count(pair[1]) + _count(pair[2]) if pair else 0,
                *(_count(found[1]) + more for pattern, more in _TEAM for found in pattern.finditer(said))])


def _team(steps: list[dict[str, Any]]) -> Iterator[str]:
    asked: dict[int, int] = defaultdict(int)
    for number, said in _lines(steps):
        asked[number] = max(asked[number], team(said))
    most = max(asked.values(), default=0)
    if most > 1:
        yield f"Personnages nécessaires : jusqu'à {most}, vous compris ({_where([number for number, count in asked.items() if count == most])})"
        others = [number for number, count in asked.items() if 1 < count < most]
        if others:
            yield f"À plusieurs aussi : {_where(others)}"


def _better(steps: list[dict[str, Any]]) -> Iterator[str]:
    asked = [number for number, said in _lines(steps) if _BETTER.search(said)]
    if asked:
        yield f"Mieux à plusieurs : {_where(list(dict.fromkeys(asked)))}"


def _where(steps: list[int]) -> str:
    named = ", ".join(map(str, steps[:_REPEATED]))
    return ("étape " if len(steps) == 1 else "étapes ") + named + (f" et {len(steps) - _REPEATED} autres" if len(steps) > _REPEATED else "")


def jobs_of(said: str) -> list[tuple[str, int]]:
    """Jobs a line names with their level."""
    if _SOLD_TOO.search(said):
        return []
    found = [(job, int(level)) for job, level in _JOB.findall(said)]
    for pattern in (_SEVERAL, _ALL_OF):
        found += [(job, int(row[2])) for row in pattern.finditer(said) for job in _JOBS if re.search(rf"\b{job}\b", row[1])]
    return sorted(set(found))


def _jobs(guide: dict[str, Any], told: list[str]) -> Iterator[str]:
    if guide["id"] in _LEVELLING:
        return
    known = {row["name"]: row["level"] or 0 for row in guide["header"]["preparation"]["jobs"]}
    levels: dict[str, tuple[int, int]] = {}
    general = (0, 0)
    for number, said in _lines(guide["steps"]):
        for job, level in jobs_of(said):
            if level > max(known.get(job, 0), levels.get(job, (0, 0))[0]):
                levels[job] = (level, number)
        for found in _ANY.finditer(said):
            if not jobs_of(said):
                general = max(general, (int(found[1]), number))
    for job, (level, number) in sorted(levels.items()):
        if not any(re.search(rf"\b{job}\b.*\b{level}\b", line) for line in told):
            yield f"Métier {job} niveau {level} (étape {number})"
    if general[0] and not any(re.search(rf"\bmétier\b.*\b{general[0]}\b", line, re.I) for line in told):
        yield f"Un métier au niveau {general[0]} (étape {general[1]})"


def _achievements(steps: list[dict[str, Any]], told: list[str]) -> Iterator[str]:
    seen = set()
    for number, said in _lines(steps):
        for found in filter(None, (pattern.search(said) for pattern in _ACHIEVEMENT)):
            wanted = next(value for value in found.groupdict().values() if value).strip()
            if wanted not in seen and not any(wanted in line for line in told):
                seen.add(wanted)
                yield f"{wanted} (étape {number})" if "points" in wanted else f"Succès {wanted} (étape {number})"


__all__ = ["add", "jobs_of", "team"]
