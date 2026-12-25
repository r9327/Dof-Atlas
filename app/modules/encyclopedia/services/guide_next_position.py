"""The position to go to next in the guide being read. Qt-free.

Positions keep the order of the lines and the world the guide gives them. One
that ``/travel`` cannot reach is still the next one: it is said, never copied,
and never replaced by a later one.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any, NamedTuple

from app.modules.encyclopedia.services.guide_atlas_route import source_runs
from app.modules.encyclopedia.services.guide_atlas_worlds import AWAY, PLACE


class Position(NamedTuple):
    step: int
    text: str
    pair: str  # "x,y" when /travel may be copied, else ""


def guide_positions(steps: Iterable[Iterable[Any]]) -> tuple[Position, ...]:
    """Every position of the lines of each step; what the tips mention is not a place to go."""
    found = []
    for index, lines in enumerate(steps):
        for run in (run for line in lines for run in source_runs(line.runs)):
            at = PLACE.match(run["text"]) if run["role"] in ("position", AWAY) else None
            if at:
                pair = f"{int(at[1])},{int(at[2])}" if run["role"] == "position" else ""
                found.append(Position(index, run["text"], pair))
    return tuple(found)


class NextPositions:
    """Where the reader is among them. It outlives the page, for the global shortcut."""

    def __init__(self) -> None:
        self._guide, self._step = "", -1
        self._positions: tuple[Position, ...] = ()
        self._at = 0
        self._last: Position | None = None

    def follow(self, guide: str, positions: tuple[Position, ...], step: int) -> None:
        """The first step left to do on the page shown: a new one starts from its first position."""
        if guide != self._guide:
            self._last = None
        if (guide, step) != (self._guide, self._step):
            self._at = next((rank for rank, row in enumerate(positions) if row.step >= step), len(positions))
        self._guide, self._step, self._positions = guide, step, positions

    @property
    def reading(self) -> bool:
        return bool(self._guide)

    def take(self, *, after_last: bool = False) -> Position | None:
        """The next one, then the one after it. ``after_last`` skips the place just copied."""
        while self._at < len(self._positions):
            row = self._positions[self._at]
            self._at += 1
            if after_last and row.pair and self._last is not None and row.pair == self._last.pair:
                continue
            self._last = row
            return row
        return None


NEXT_POSITIONS = NextPositions()

__all__ = ["NEXT_POSITIONS", "NextPositions", "Position", "guide_positions"]
