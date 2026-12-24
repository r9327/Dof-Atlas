"""Where a zaap or a zaapi stands: what the guides say, confirmed by the maps of the game."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from tools.guide_atlas.facts import Facts

Fact = dict[str, Any]
Place = tuple[int, int]
Key = tuple[Any, ...]
STOPS = frozenset({"zaap", "zaapi"})
STEPS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0), "up-left": (-1, -1), "up-right": (1, -1),
         "down-left": (-1, 1), "down-right": (1, 1), "top": (0, -1), "bottom": (0, 1)}
_MIN_PROOFS = 3


def stop_key(fact: Fact, near: Place | None) -> Key:
    """A zaap by its place; a zaapi by its place and its city (Bonta north, Brâkmar south)."""
    named = tuple((key, tuple(fact[key]) if isinstance(fact[key], list) else fact[key])
                  for key in ("subareas", "areas", "name", "at") if fact.get(key))
    if not named:
        return ()
    return named if fact["do"] == "zaap" else (*named, "north" if near and near[1] < 0 else "south") if near else ()


def written_beside(paths: Iterable[list[Fact]]) -> tuple[dict[Key, Counter[Place]], set[Place]]:
    """"[x,y] (zaap: [a,b])" then "take the zaap: Bonta": Bonta's zaap is at [a,b]. And every zaap position written."""
    beside: dict[Key, Counter[Place]] = defaultdict(Counter)
    every: set[Place] = set()
    for path in paths:
        for fact, after in zip(path, [*path[1:], None], strict=False):
            if fact["do"] != "zaap" or not fact.get("to"):
                continue
            place = (fact["to"][0], fact["to"][1])
            every.add(place)
            if after and after["do"] == "zaap" and not after.get("to") and stop_key(after, None):
                beside[stop_key(after, None)][place] += 1
    return beside, every


def places(beside: dict[Key, Counter[Place]], every: set[Place], learned: dict[Key, Place], facts: Facts) -> dict[Key, Place]:
    """The position of each named stop, only when two sources agree or the game leaves a single choice."""
    zones: dict[int, set[Place]] = defaultdict(set)
    for row in facts.tables["maps_information"].values():
        place = (int(row["posX"]), int(row["posY"]))
        if int(row.get("worldMap") or 0) > 0 and place in every:
            zones[int(row.get("subAreaId") or 0)].add(place)
    found: dict[Key, Place] = {}
    for key in {*beside, *learned}:
        told = beside.get(key, Counter())
        named = dict(part for part in key if isinstance(part, tuple))
        areas = set(named.get("areas", ()))
        subareas = {int(zone) for zone in named.get("subareas", ())}
        subareas |= {zone for zone, row in facts.tables["subareas"].items() if int(row.get("areaId") or 0) in areas} if areas else set()
        game = {place for zone in subareas for place in zones.get(zone, ())}
        best = told.most_common(1)[0] if told else None
        if best and best[1] * 2 > told.total() and (best[0] in game or not game and best[1] >= _MIN_PROOFS):
            found[key] = best[0]
        elif len(game) == 1:
            found[key] = next(iter(game))
        elif key in learned and (not subareas or learned[key] in every):
            found[key] = learned[key]
    return found


__all__ = ["STEPS", "STOPS", "places", "stop_key", "written_beside"]
