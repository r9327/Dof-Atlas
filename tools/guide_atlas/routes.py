"""The road written under the position of the next step: a zaap, a ferryman, skis, a few maps.

"Then go to [x,y]", then how to get there: the position says it all, as for any
outdoor way (``travel``). Only when nothing else follows, up to the end of the step.
"""
from __future__ import annotations

from typing import Any

SKIS = frozenset({11994, 11995, 11996})  # used to go faster; they stay in "À préparer"
_ROAD = frozenset({"walk", "zaap", "zaapi", "ride", "in_place", "named", "side", "furthest", "surface", "exit", "at", "reach"})


def road(slots: list[Any], after: tuple[int, int] | None) -> tuple[Any, list[Any]] | None:
    """The slot of the position and those of its road, a ride or skis being on it."""
    heading = next((rank for rank in range(len(slots) - 1, -1, -1)
                    if slots[rank].fact["do"] == "at" and tuple(slots[rank].fact["to"]) == after), None)
    if after is None or heading is None:
        return None
    way = slots[heading + 1:]
    if any("miss" in slot.unit or slot.fact["do"] not in _ROAD and slot.fact.get("item") not in SKIS for slot in way):
        return None
    if not any(slot.fact["do"] == "ride" or slot.fact.get("item") in SKIS for slot in way):
        return None
    return slots[heading], way


def shorten(slots: list[Any], after: tuple[int, int] | None) -> None:
    found = road(slots, after)
    if not found:
        return
    heading, way = found
    out = next((slot for slot in way if slot.fact["do"] == "exit"), None)
    for slot in way:
        if slot is not out:
            slot.drop()
    if out and not heading.stuck:
        heading.move_after(out, heading.fact, alone=True)
