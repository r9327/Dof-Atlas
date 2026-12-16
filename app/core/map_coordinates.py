"""Coordinate validation for direct Organizer Travel commands."""
from __future__ import annotations

import re

from app.core.numbers import INT32_MAX, INT32_MIN

SENTINEL_COORD = INT32_MIN
_TRAVEL_RE = re.compile(r"^/travel\s+(-?\d+)\s*,\s*(-?\d+)$", re.IGNORECASE)
def normalize_coordinate_pair(
    x: str, y: str, *, lower_exclusive: int = SENTINEL_COORD,
) -> str | None:
    """Return canonical signed coordinates without accepting overflow.

    Keep the historical ten-digit input limit and reject the reserved
    signed-32-bit lower bound. A caller may provide its source sentinel.
    """
    parts = (x, y)
    if any(len(part.lstrip("-")) > 10 for part in parts):
        return None
    try:
        first, second = (int(part) for part in parts)
    except (TypeError, ValueError, OverflowError):
        return None
    if not all(lower_exclusive < value <= INT32_MAX for value in (first, second)):
        return None
    return f"{first},{second}"


def travel_command_from_pair(x: str, y: str) -> str | None:
    position = normalize_coordinate_pair(x, y)
    return f"/travel {position}" if position is not None else None


def normalize_travel_command(value: str) -> str | None:
    """Accept one explicit travel command, never a sequence of commands."""
    text = str(value or "").strip()
    match = _TRAVEL_RE.fullmatch(text)
    return travel_command_from_pair(*match.groups()) if match is not None else None
