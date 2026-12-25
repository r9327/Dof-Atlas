"""Lines that only a picture of the source explained: "Se placer au bon endroit", "Suivre le chemin".

``SOLVED`` says where and how when another step of the guides, or the game, gives it; its reason is beside it.
Everything else says honestly what is not known, and its photo comes first in "Photos à faire" (``first``).
Nothing is guessed: a cell nobody described stays "case exacte inconnue".
"""
from __future__ import annotations

import re
from typing import Any

from tools.guide_atlas.layout import _absorb

Row = dict[str, Any]
FIRST = "first"

# "guide.step/line" -> the line, and whether a photo is still needed.
SOLVED: dict[str, tuple[str, bool]] = {
    # Steps 120 of Domakuro and the same NPC: "sur le tapis".
    "2212.29/a1.5": ("6. Se placer sur le tapis", True),
    "2272.4/a1.5": ("Se placer sur le tapis", True),
    # Step 19: "comme avant, sur une case à côté de Lumière dorée".
    "2214.16/a1.4": ("Se placer sur une case à côté de « Lumière dorée »", False),
    "2214.17/a1": ("Se placer sur une case à côté de « Lumière dorée »", False),
    "2214.18/a1": ("Se placer sur une case à côté de « Lumière dorée »", False),
    "2214.19/a1": ("Se placer sur une case à côté de « Lumière dorée »", False),
    # The game puts Tarche and Rei Nisuc in two rooms of the building of Amayiro (same position, no map of their own).
    "2249.3/a1.2": ("Rejoindre Tarche, dans une autre salle du même bâtiment (chemin exact inconnu)", True),
    "2249.103/a2.1": ("Rejoindre Rei Nisuc, dans une autre salle du même bâtiment (chemin exact inconnu)", True),
    "2249.161/a2.1": ("Rejoindre Rei Nisuc, dans une autre salle du même bâtiment (chemin exact inconnu)", True),
    "2249.334/a1": ("Entrer dans le bâtiment d'Amayiro et rejoindre la salle de Rei Nisuc (chemin exact inconnu)", True),
    # The lever and the button are the goal of that way.
    "2249.740/a1.2": ("Avancer jusqu'au levier (chemin exact inconnu)", True),
    "2263.659/a1.2": ("Avancer jusqu'au bouton (chemin exact inconnu)", True),
    # Steps 356 of Bonta and 293 of Brâkmar: that cell opens the secret passage.
    "2249.353/a1.2": ("Cliquer sur la case qui ouvre le passage secret (case exacte inconnue)", True),
    "2263.291/a1.2": ("Cliquer sur la case qui ouvre le passage secret (case exacte inconnue)", True),
    # Frigost : compléments, step 19, same map and same ladder: a slab to click.
    "2229.53/a1": ("Cliquer sur la dalle qui donne accès à l'échelle (dalle exacte inconnue)", True),
    "2230.43/a1": ("Cliquer sur la dalle qui donne accès à l'échelle (dalle exacte inconnue)", True),
    "3794.19/a1": ("Cliquer sur la dalle qui donne accès à l'échelle (dalle exacte inconnue)", True),
    # Step 381: "sur les cercles violets"; Brâkmar 393, same room: the others on the violet slabs, you on the red one.
    "2249.380/a1.4": ("Se placer pour atteindre la porte (case exacte inconnue)", True),
    # The way is written just below.
    "2203.119/a1": ("", False),
    "2263.299/a12": ("", False),
}
_CELL = re.compile(r"^(?P<before>(?:\d+\. )?(?:[^«»]*?, )?)(?P<verb>[Ss]e placer|[Aa]ller)(?: ensuite)?(?P<who>, (?:vous|avec)[^,]*,)? "
                   r"(?:au bon endroit|ainsi(?P<slabs> sur les dalles)?|comme sur la (?:seconde )?photo|sur les dalles(?: comme sur la photo)?|sur la (?:case|dalle)(?: indiquée)?)$")
_TEAM = re.compile(r"^(?P<before>.*\b)(?P<verb>[Pp]lacer|les placer)(?P<who> .*?)? ainsi$")
_CLICK = re.compile(r"^(?P<before>(?:\d+\. )?)Cliquer sur (?:la (?P<what>case|dalle)|(?P<all>les éléments))$")
_ORDER = re.compile(r"^(?P<before>(?:\d+\. )?)Cliquer sur (?P<what>la plante|les plantes|les fleurs) dans l'ordre$")
_CELLS, _CELL_UNKNOWN = "(cases exactes inconnues)", "(case exacte inconnue)"


def clear(guide: str, step: dict[str, Any], rows: list[Row]) -> list[Row]:
    """The lines of one step, each vague one solved or said unknown."""
    out: list[Row] = []
    for row in rows:
        if "conseil" in row.get("r", ()):
            out.append(row)
            continue
        solved = SOLVED.get(f"{guide}.{step['n']}/{row['id']}")
        last = row["t"][-1][0] if len(row["t"][-1]) == 1 else ""  # "En [x,y], se placer sur la dalle": the position stays
        said, photo = solved if solved else (_unknown(last), True)
        if solved and not said:
            _hand_over(row, rows, out)
            continue
        out.append(_with(row, said, photo) if said else row)
    return out


def _unknown(said: str) -> str:
    """The honest wording, or "" when the line is clear."""
    if found := _CELL.match(said):
        several = bool(found["slabs"]) or "dalles" in said or re.search(r"\b(?:\d+ (?:joueurs|personnages))\b", found["before"])
        place = "sur les bonnes dalles" if "dalles" in said else "sur les bonnes cases" if several else "sur la bonne dalle" if "dalle" in said else "sur la bonne case"
        return f"{found['before']}{'Se placer' if found['verb'][0] in 'SA' else 'se placer'}{found['who'] or ''} {place} {_CELLS if several else _CELL_UNKNOWN}"
    if found := _TEAM.match(said):
        return f"{found['before']}{found['verb']}{found['who'] or ''} sur les bonnes cases {_CELLS}"
    if found := _CLICK.match(said):
        if found["all"]:
            return f"{found['before']}Cliquer sur les bons éléments du décor (lesquels : inconnu)"
        return f"{found['before']}Cliquer sur la bonne {found['what']} ({found['what']} exacte inconnue)"
    if said.endswith(", au bon endroit"):
        return said.removesuffix(", au bon endroit") + " (endroit exact inconnu)"
    if found := _ORDER.match(said):
        return f"{found['before']}Cliquer sur {'les plantes' if found['what'] == 'la plante' else found['what']} dans le bon ordre (ordre inconnu)"
    return ""


def _with(row: Row, said: str, photo: bool) -> Row:
    row = {**row, "t": [*row["t"][:-1], [said]]}
    reasons = [reason for reason in row.get("r", ()) if reason != "capture"] + (["capture"] if photo else [])
    row.pop("r", None)
    if reasons:
        row["r"] = reasons
    if photo:
        row[FIRST] = 1
    return row


def _hand_over(row: Row, rows: list[Row], out: list[Row]) -> None:
    """A line that says nothing more than the next one: its picture goes there."""
    index = next(rank for rank, one in enumerate(rows) if one is row)
    _absorb(rows[index + 1] if index + 1 < len(rows) else out[-1], row)


__all__ = ["FIRST", "SOLVED", "clear"]
