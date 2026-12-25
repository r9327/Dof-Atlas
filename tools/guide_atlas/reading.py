"""How a guide reads: the defects the owner listed, each one blocks (``check.blocking``)."""
from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

from tools.guide_atlas import layout

LONGEST = 240
_DEFECTS = (
    ("renvoi à une capture", re.compile(r"\bvoir la capture\b|\b(?:comme|chemin) [^,.:]*\bla capture$|\bcapture (?:ci-dessous|ci-dessus|suivante)\b", re.I)),
    ("parenthèse seule", re.compile(r"^\([^()]*\)\.?$")),
    ("mot dit deux fois", re.compile(r"\b(donjon|quête|guide|succès|zaap) \1\b", re.I)),
    ("« sommaire » n'existe plus", re.compile(r"\bsommaires?\b", re.I)),
    ("guide inconnu", re.compile(r"\bun guide à repérer\b", re.I)),
    ("article en double", re.compile(r"\b(le|la|les|du|des) \1\b|\b(?:à|de) (?:[Ll]e|[Ll]es) (?=[A-Z])")),
    ("mot seul", re.compile(r"^(?:Sinon|Ensuite|Puis|Et|Ou)$")),
    ("lieu sans verbe", re.compile(r"^Dans (?:la |le |les |l')[^:,]+$")),
    ("majuscule après la virgule", re.compile(r"\bUne fois [^,«]{3,60}, (?:Aller|Cliquer|Entrer|Parler|Passer|Prendre|Sortir|Utiliser|Vérifier)\b")),
    ("majuscule après « sinon »", re.compile(r"\bSinon, [A-Z][a-zé]+(?:er|re|ir)\b")),
    ("renvoi à rien", re.compile(r"\b(?:œuf|quantité|monstres) ci-dessous\b")),
    ("quantité dite deux fois", re.compile(r"^Vaincre \d+ fois ces monstres")),
    ("ponctuation de trop", re.compile(r"\( | \)| ,|,,|\S  \S")),
    ("nom répété entre parenthèses", re.compile(r"\b([A-ZÀ-Ý][\w'’-]*(?: [\w'’-]+)*)\b[^().]*\(\1\)")),
    ("réponse coupée", re.compile(r"«\s*»|^[^«]*»")),
)
_PLACE = re.compile(r"^(?:L'|La |Le |Les )[A-ZÀ-Ý](?!.*\b(?:doit|doivent|est|sont|a|ont)\b)[^:,.«]*$")
_MOVE = re.compile(r"^\w+(?:er|ir|re)\b")
_STEP = re.compile(r"\bétapes? (\d+)")
_ELSEWHERE = re.compile(r"\bguide\b", re.I)


_ON_THE_WAY = re.compile(r"(?:Aller|Passer|Prendre|Sortir|Monter|Descendre|Entrer|Utiliser la|Arriver)\b")


def unreadable(guide: dict[str, Any]) -> list[str]:
    """What the player would stumble on, step by step, then in the header."""
    problems: list[str] = []
    for step, after in zip(guide["steps"], [*guide["steps"][1:], {}], strict=True):
        problems += [f"étape {step['n']} : {found}" for found in (
            *_empty(step), *_nowhere(step), *_colons(step), *_far(step, len(guide["steps"])), *_backwards(step, after.get("at")))]
        for line in _shown(step):
            problems += [f"étape {step['n']} : {found}" for found in _defects(layout.text(line))]
    top = guide["header"]
    for row in (*top["prerequisites"]["told"], *top["preparation"]["notes"]):
        problems += [f"en-tête : {found}" for found in _defects(layout.text(row))]
    return problems


def _shown(step: dict[str, Any]) -> list[dict[str, Any]]:
    """The lines the player sees: advice still to write is only in the owner's list."""
    return [line for line in step["lines"] if "conseil" not in line.get("r", ())]


def _defects(said: str) -> Iterator[str]:
    for name, pattern in _DEFECTS:
        if pattern.search(said):
            yield f"{name} : {said[:80]!r}"
    if len(said) > LONGEST:
        yield f"ligne de {len(said)} caractères : {said[:80]!r}"


def _empty(step: dict[str, Any]) -> Iterator[str]:
    if not any(layout.text(line).strip() for line in _shown(step)):
        yield "rien de visible"


def _nowhere(step: dict[str, Any]) -> Iterator[str]:
    """A place named alone between two moves: nothing says to go there, to enter or to stay."""
    lines = _shown(step)
    for before, line, after in zip([None, *lines], lines, lines[1:], strict=False):
        if len(line["t"]) == len(line["t"][0]) == 1 and _PLACE.match(layout.text(line)) and _MOVE.match(layout.text(after)) and not (
                before and layout.text(before).endswith(":")):
            yield f"lieu sans verbe : {layout.text(line)[:80]!r}"


def _colons(step: dict[str, Any]) -> Iterator[str]:
    lines = _shown(step)
    if lines and layout.text(lines[-1]).endswith(":"):
        yield f"« : » sans liste : {layout.text(lines[-1])[-80:]!r}"


def _backwards(step: dict[str, Any], goal: list[int] | None) -> Iterator[str]:
    """"Aller en [x,y]", then the way that leads there: the player reads the way first."""
    said = [layout.text(line) for line in _shown(step)]
    starts = [rank for rank, line in enumerate(said) if goal and re.match(rf"(?:Aller|[^:]*, aller) en \[{goal[0]},{goal[1]}\][^:]*$", line)]
    way = said[starts[-1] + 1:] if starts and goal else []
    if goal and any(f"[{goal[0]},{goal[1]}]" in line for line in way):
        return  # a round trip: the way back says it
    if way and all(_ON_THE_WAY.match(line) for line in way) and {line.split(" ")[0] for line in way} - {"Aller"} and any(
            re.match(r"Aller \d", line) for line in way):
        yield f"chemin écrit après son arrivée : {said[starts[-1]]!r}"


def _far(step: dict[str, Any], last: int) -> Iterator[str]:
    """A step number beyond the end of this guide, on a line that names no other guide."""
    for line in _shown(step):
        said = layout.text(line)
        if not _ELSEWHERE.search(said):
            yield from (f"renvoi à l'étape {number}, le guide finit à {last}" for number in _STEP.findall(said) if int(number) > last)


__all__ = ["unreadable"]
