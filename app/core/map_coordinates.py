"""Coordinate validation for Organizer Zaap and Travel commands."""
from __future__ import annotations

import re

from app.core.numbers import INT32_MAX, INT32_MIN

SENTINEL_COORD = INT32_MIN
BRACKETED_POSITION_RE = re.compile(r"\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]")
_TRAVEL_RE = re.compile(r"^/travel\s+(-?\d+)\s*,\s*(-?\d+)$", re.IGNORECASE)
_ZAAP_COMMAND_RE = re.compile(r"^/zaap\s+(-?\d+)\s*,\s*(-?\d+)$", re.IGNORECASE)
_ZAAP_TRAVEL_RE = re.compile(
    r"^/zaap\s+(-?\d+)\s*,\s*(-?\d+)\s*;\s*/travel\s+(-?\d+)\s*,\s*(-?\d+)$",
    re.IGNORECASE,
)


def extract_bracketed_coordinates(value: object) -> tuple[int, int] | None:
    """Decode the first bracketed coordinate, without imposing map bounds."""
    match = BRACKETED_POSITION_RE.search(str(value or ""))
    if match is None:
        return None
    try:
        return int(match.group(1)), int(match.group(2))
    except ValueError:
        # Python limits decimal conversion for pathological source strings.
        return None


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
    """Validate direct travel or a separately authorized Zaap/travel sequence."""
    text = str(value or "").replace("\r", " ").replace("\n", " ").strip()
    match = _TRAVEL_RE.fullmatch(text)
    if match is not None:
        return travel_command_from_pair(*match.groups())
    match = _ZAAP_TRAVEL_RE.fullmatch(text)
    if match is None:
        return None
    parts = match.groups()
    zaap = normalize_coordinate_pair(*parts[:2])
    destination = travel_command_from_pair(*parts[2:])
    return f"/zaap {zaap} ; {destination}" if zaap is not None and destination is not None else None


def parse_zaap_command(value: str) -> tuple[int, int] | None:
    match = _ZAAP_COMMAND_RE.fullmatch(str(value or "").strip())
    canonical = normalize_coordinate_pair(*match.groups()) if match is not None else None
    return tuple(map(int, canonical.split(","))) if canonical is not None else None


def explicit_coordinate_query(value: object) -> tuple[int, int] | None:
    """Read a coordinate search, not arbitrary numbers inside a place name."""
    text = str(value or "").strip()
    match = BRACKETED_POSITION_RE.fullmatch(text) or re.fullmatch(
        r"(-?\d+)(?:\s*,\s*|\s+)(-?\d+)", text,
    )
    if match is None:
        return None
    canonical = normalize_coordinate_pair(*match.groups())
    return tuple(map(int, canonical.split(","))) if canonical is not None else None


def declared_zaap_coordinates(row: object) -> tuple[int, int] | None:
    """Use explicit local map data; refuse malformed or contradictory claims."""
    if not isinstance(row, dict):
        return None
    label = str(row.get("label") or "")
    matches = list(BRACKETED_POSITION_RE.finditer(label))
    if len(matches) > 1:
        return None
    label_coords = explicit_coordinate_query(matches[0].group(0) if matches else label)
    if matches and label_coords is None:
        return None
    if "posX" in row or "posY" in row:
        parts = (row.get("posX"), row.get("posY"))
        if any(type(part) not in (int, str) for part in parts):
            return None
        coords = explicit_coordinate_query(",".join(str(part).strip() for part in parts))
        if coords is None or (label_coords is not None and coords != label_coords):
            return None
        return coords
    return label_coords
