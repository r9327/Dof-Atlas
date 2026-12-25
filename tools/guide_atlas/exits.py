"""« Sortir » said where the source forgot it: one entered a building, and the next line goes elsewhere outside.

Only when it is certain: the building was entered in so many words, nothing since may have led out of it
(a door that crosses, a ride, a teleportation), and the position to reach is a map outside, not one of the
building's own rooms: maps walked there may already be outside, unless one is upstairs. A cave or a mine has
maps of its own: only a position far from it is outside for sure.
``add`` works on the written lines, so that a step written by hand is read the same way; ``missing`` is the check.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

from app.modules.encyclopedia.services.guide_atlas_worlds import AWAY, PLACE, TWELVE, WORLDS
from tools.guide_atlas import arrivals
from tools.guide_atlas.layout import text

if TYPE_CHECKING:
    from tools.guide_atlas.facts import Facts

Row = dict[str, Any]
Spot = tuple[str, int, int]  # world, x, y
_FAR = 8  # maps: no cave of the guides is that wide
_BUILDING = re.compile(
    r"\b[Ee]ntrer (?:à nouveau )?(?:dans|à) (?:une? |la |le |les |l')(?:[Aa]telier|maison|[Tt]averne|[Tt]our\b|[Tt]emple|[Bb]ibliothèque|[Pp]alais|[Mm]ilice|"
    r"[Aa]vant-poste|tente|dojo|château|cabinet|hôtel|[Hh]ôtel|bâtiment|épicerie|[Aa]uberge|phare|distillerie|cabane|banque|boutique|"
    r"forge\b|musée|prison|caserne|bar\b|café|église|serre|cathédrale|bureau|étable|chapiteau|relais|volière|laboratoire|ferme|hutte|grange)")
_HOLE = re.compile(r"\b(?:[Ee]ntrer dans|[Aa]ller au fond de) (?:une? |la |le |les |l')(?:grotte|mine|[Cc]rypte|égouts|tombeau|ruche|puits|nid|caverne|terrier)")
_ENTERS = re.compile(r"\b[Ee]ntrer\b")
_IF = re.compile(r"^(?:Si |Sinon|Facultatif|Pour )|\((?:facultatif|si )", re.I)
_LED_OUT = re.compile(
    r"\b(?:sort(?:ir|ie|ez)|ressortir|téléport\w*|zaapi?s?|portail|bateau|barque|embarquer|passage|tyrolienne|emmène\w*|donjon|surface|"
    r"quitter|suivre|potion|se rendre|rejoindre|partir|voyager|trappe|fenêtre|sauter|retourner|revenir)\b", re.I)
_WALKS = re.compile(r"\b(?:[Aa]ller \d|\d maps?\b|[Aa]rriver en)")
_DEEPER = re.compile(r"^(?:Monter|Traverser la première salle)")
_GOES = re.compile(r"^(?:Aller en|En|Revenir en|Retourner en)$")


class _Walk:
    """Follows a guide line after line: the building one is in, when it is certain."""

    def __init__(self, facts: Facts) -> None:
        self.facts = facts
        self.at: Spot | None = None
        self.inside: tuple[Spot, bool] | None = None  # where it stands; whether it is a cave
        self.deeper = False  # upstairs, or past the first room: the maps walked are those of the building

    def leaves(self, row: Row, before: Row | None) -> bool:
        """« Sortir » is missing before this line. Then the line is read."""
        said, goal = text(row), self._goal(row)
        out = bool(goal and self.inside and self._outside(goal) and before and not text(before).endswith(":") and not _ENTERS.search(text(before)))
        for run in row["t"]:
            self.at = self._spot(run) or self.at
        if goal or _LED_OUT.search(said) or _ENTERS.search(said):
            self.inside = None
        elif _WALKS.search(said) and not self.deeper:
            self.inside = None
        self.deeper = bool(self.inside) and not said.startswith("Descendre") and (self.deeper or bool(_DEEPER.match(said)))
        if self.at and not _IF.search(said):
            if _BUILDING.search(said):
                self.inside = (self.at, False)
            elif _HOLE.search(said):
                self.inside = (self.at, True)
        return out

    def _goal(self, row: Row) -> Spot | None:
        first, *rest = row["t"]
        return self._spot(rest[0]) if rest and _GOES.match(first[0].strip()) else None

    @staticmethod
    def _spot(run: list[Any]) -> Spot | None:
        place = PLACE.search(run[0]) if len(run) > 1 and run[1] in ("position", AWAY) else None
        world = (run[2] if len(run) > 2 else "") if run[1:2] == [AWAY] else TWELVE
        return (world, int(place[1]), int(place[2])) if place and world else None

    def _outside(self, goal: Spot) -> bool:
        (world, x, y), cave = self.inside or (goal, True)
        away = abs(goal[1] - x) + abs(goal[2] - y)
        known = self.facts.world_maps.get(WORLDS[world].number, frozenset()) if world in WORLDS else frozenset()
        return goal[0] == world and goal[1:] in known and (not cave or away > _FAR)


def _before_choices(lines: list[Row]) -> int:
    """One goes out before "if A, go to the next step; else, to step 148"."""
    end = len(lines)
    while end > 1 and re.match(r"(?:Si|Sinon|Selon|Pour la suite|Pour les quêtes)\b", text(lines[end - 1])):
        end -= 1
    return end if re.search(r"\bétape", " ".join(map(text, lines[end:]))) else len(lines)


def _places(steps: list[dict[str, Any]], facts: Facts) -> Iterator[tuple[list[Row], int, int]]:
    """Each missing « Sortir »: the lines it belongs to, the index it would take, and the line its identifier hangs on."""
    walk = _Walk(facts)
    last: list[Row] = []
    before = None
    for step in steps:
        if step["at"] and step["lines"][0]["id"] != arrivals.START:
            walk.at = (step.get("world") or TWELVE, *step["at"])
        for index, row in enumerate(step["lines"]):
            if "conseil" in row.get("r", ()):
                continue
            if walk.leaves(row, before):
                opens = row["id"] == arrivals.START
                yield (last, _before_choices(last), len(last) - 1) if opens else (step["lines"], index, index)
            before = row
        last = step["lines"]


def add(steps: list[dict[str, Any]], facts: Facts) -> None:
    """Write each missing « Sortir »; its identifier hangs on the line beside it: the others keep theirs."""
    for lines, index, beside in reversed(list(_places(steps, facts))):
        lines.insert(index, {"id": f"{lines[beside]['id']}-out", "t": [["Sortir"]]})


def missing(steps: list[dict[str, Any]], facts: Facts) -> list[str]:
    return [f"« Sortir » manque avant {text(lines[index]) if index < len(lines) else 'la position suivante'!r}" for lines, index, _ in _places(steps, facts)]


__all__ = ["add", "missing"]
