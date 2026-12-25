"""The worlds of the game a guide position can be in, and where ``/travel`` may be copied.

One single table: the step header, the lines, the copied position and whatever
offers a next position all read it. The same coordinates exist in several
worlds, so a position without a sure world is never offered.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.modules.encyclopedia.services.guide_source_rich_blocks import PLACE_ROLE

TWELVE = "Douze"
UNSURE = ""
AWAY = PLACE_ROLE
PLACE = re.compile(r"\[(-?\d+),\s*(-?\d+)\]")


@dataclass(frozen=True)
class World:
    name: str
    number: int  # its map in the game
    travel: bool = False  # True once the owner has seen ``/travel`` work there
    zones: tuple[tuple[str, frozenset[tuple[int, int]]], ...] = ()  # parts of the map that have a name of their own


WORLDS = {
    "Douze": World("Monde des Douze", 1, travel=True),
    "Incarnam": World("Incarnam", 2),
    "Egouts Astrub": World("Égouts d'Astrub", 3),
    "Minotoror": World("Labyrinthe du Minotoror", 4),
    "Dragon Cochon": World("Labyrinthe du Dragon Cochon", 5),
    "Maitre Corbac": World("Bibliothèque du Maître Corbac", 6),
    "Givrefoux": World("Cavernes des Givrefoux", 7),
    "Canaux Mephitiques": World("Canaux méphitiques", 8),
    "Egouts Brakmar": World("Entrailles de Brâkmar", 9),
    "Canopee": World("Village de la Canopée", 10),
    "Harebourg": World("Château de Harebourg", 12),
    "Enutrosor": World("Enutrosor", 13),
    "Srambad": World("Srambad", 14),
    "Xelorium": World("Xélorium", 15),
    "Ecaflipus": World("Ecaflipus", 16),
    "Abysses": World("Profondeurs de Sufokia", 17),
    "Pyramide": World("Pyramide Maudite", 18),
    "Songes": World("Songes Infinis", 19, zones=(
        ("Arche de Vili", frozenset({(15, -20)})),
        ("Futur imprévu", frozenset({(-29, -44), (-28, -44), (-22, -24), (-16, -44), (-16, -43), (-15, -43), (-14, -54),
                                     (-13, -54), (-13, -53), (-2, -56), (-1, -56), (7, 23), (10, 19)})))),
    "Epave": World("Épaves Silencieuses", 20),
    "Pwak": World("Île de Pwâk", 21),
    "Crocuzko": World("Crocuzko", 22),
    "Guerre": World("Blessures de Guerre", 24),
    "Corruption": World("Royaume Corrompu", 25),
    "Misere": World("Désert de Misère", 26),
    "Servitude": World("Galère de Servitude", 27),
    "Wukin et Wukang": World("Wukin et Wukang", 28),
    "Ecaflip City": World("Ecaflip City", 29),
    "Cauchemar": World("Cauchemar des Ravageurs", 30),
    "Ereboria": World("Galeries d'Ereboria", 31),
    "Fungus": World("Caverne des Fungus", 32),
    "Salles Sufokia": World("Salles de Sufokia", 33),
    "Osavora": World("Osavora", 34),
    "Dimension Obscure": World("Dimension Obscure", 35),
    "Dragoeufs": World("Sanctuaire des Dragoeufs", 36),
    "Gigalodon": World("Gouffre du Gigalodon", 37),
    "Brigandins": World("Village des Brigandins", 38),
    "Draconiros": World("Domaine de Draconiros", 39),
    "Jardins": World("Sanctuaire des Jardins éternels", 40),
    "Temple Celeste": World("Temple Céleste", 41),
}


def label(x: int, y: int, world: str) -> str:
    """"[2,2] · Srambad": the World of the Twelve and an unsure one carry no name."""
    if world in (TWELVE, UNSURE):
        return f"[{x},{y}]"
    name = next((zone for zone, places in WORLDS[world].zones if (x, y) in places), WORLDS[world].name)
    return f"[{x},{y}] · {name}"


def can_travel(world: str) -> bool:
    return world in WORLDS and WORLDS[world].travel


def position_runs(run: list[Any]) -> list[dict[str, Any]]:
    """A written position for the reader: only the role ``position`` can be copied."""
    text, world = run[0], run[2] if run[1] == AWAY else TWELVE
    at = PLACE.match(text)
    if at is None or not can_travel(world):
        return [{"text": text, "role": AWAY}]
    left = text[at.end():]
    return [{"text": at.group(), "role": "position"}, *([{"text": left, "role": "plain"}] if left else [])]


def free_text(text: str, role: str = "plain") -> list[dict[str, Any]]:
    """Words whose positions have no known world: shown, never offered."""
    runs, cursor = [], 0
    for at in PLACE.finditer(text):
        runs += [{"text": text[cursor:at.start()], "role": role}, {"text": at.group(), "role": AWAY}]
        cursor = at.end()
    return [run for run in (*runs, {"text": text[cursor:], "role": role}) if run["text"]]


__all__ = ["AWAY", "PLACE", "TWELVE", "UNSURE", "WORLDS", "World", "can_travel", "free_text", "label", "position_runs"]
