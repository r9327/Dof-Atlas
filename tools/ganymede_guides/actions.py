"""Turn structural segments into ordered, typed actions carrying their own IDs.

Each action records *why* it has its type (``type_basis``). When no structural
or explicit signal exists the type stays ``unknown``: nothing is guessed. The
verb lists below only pick a category; the source words are never stored.
"""
from __future__ import annotations

from typing import Any

import re

from tools.ganymede_guides.segments import Ref, Segment

ACTION_TYPES = (
    "quest_start", "quest_end", "objective", "prepare", "combat", "dungeon",
    "collect", "craft", "deliver", "obtain", "do_quest", "npc_talk", "interact",
    "follow_guide", "move", "mention", "unknown",
)
_BLOCK_TYPES = {"start": "quest_start", "end": "quest_end",
                "setup": "prepare", "in_progress": "objective"}
_COORD = re.compile(r"\[\s*(-?\d{1,3})\s*,\s*(-?\d{1,3})\s*\]")
_ZAAP = re.compile(r"\[\s*zaap\s*:\s*(-?\d{1,3})\s*,\s*(-?\d{1,3})\s*\]", re.I)
_RELATIVE = re.compile(
    r"\b(\d{1,2})\s+maps?\s+(?:to\s+the\s+)?"
    r"((?:top|bottom|up|down)-(?:left|right)|left|right|up|down|top|bottom|north|south|east|west|back)\b", re.I)
_DIRECTION = {"top": "up", "north": "up", "bottom": "down", "south": "down",
              "east": "right", "west": "left", "top-left": "up-left", "top-right": "up-right",
              "bottom-left": "down-left", "bottom-right": "down-right"}
_QTY_BEFORE = re.compile(r"(?:^|[\s(:,])[x×]?\s*(\d{1,6})\s*[x×]?\s*$", re.I)
_QTY_AFTER = re.compile(r"^\s*[x×]\s*(\d{1,6})\b", re.I)
# Ordered: the first matching category wins.
_KEYWORDS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("deliver", re.compile(r"\b(give|bring|deliver|hand over|donne[rz]?|rapporte[rz]?|remet)", re.I)),
    ("npc_talk", re.compile(r"\b(speak|talk|parle[rz]?)\b", re.I)),
    ("combat", re.compile(r"\b(fight|defeat|kill|beat|vaincre|combat(?:s|tre)?|tue[rz]?)\b", re.I)),
    ("craft", re.compile(r"\b(craft|fabrique[rz]?)\b", re.I)),
    ("collect", re.compile(r"\b(harvest|gather|collect|récolte[rz]?|ramasse[rz]?)\b", re.I)),
    ("interact", re.compile(r"\b(click|use|open|activate|interact|clique[rz]?|utilise[rz]?)\b", re.I)),
    ("move", re.compile(r"\b(go to|go up|go down|head to|move to|take the|enter|exit|leave|zaapi?"
                        r"|stairs?|ladder|cave|tunnel|whirlpool|door|portal|pipe|boat|barge|stagecoach|get out|underground"
                        r"|rends?-toi|va(?:s)? en|sor(?:s|tir))\b", re.I)),
)
_TALK = _KEYWORDS[1][1]


def coordinates(text: str) -> list[list[int]]:
    found: list[list[int]] = []
    for match in _COORD.finditer(text):
        pair = [int(match.group(1)), int(match.group(2))]
        if pair not in found:
            found.append(pair)
    return found


def _refs_with_quantities(segment: Segment) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    pieces = segment.pieces
    for index, piece in enumerate(pieces):
        if not isinstance(piece, Ref):
            continue
        if piece.kind == "guide":
            out.append({"kind": "guide", "ganymede_guide_id": piece.ganymede_guide_id,
                        "ganymede_step": piece.ganymede_step})
            continue
        ref: dict[str, Any] = {"kind": piece.kind, "dofusdb_id": piece.dofusdb_id}
        if piece.kind in ("item", "monster"):
            prev = pieces[index - 1] if index else ""
            nxt = pieces[index + 1] if index + 1 < len(pieces) else ""
            before = _COORD.sub(" ", prev) if isinstance(prev, str) else ""
            after = nxt if isinstance(nxt, str) else ""
            match = _QTY_BEFORE.search(before) or _QTY_AFTER.search(after)
            ref["quantity"] = int(match.group(1)) if match else None
        out.append(ref)
    return out


def _zaap(text: str) -> list[int] | None:
    match = _ZAAP.search(text)
    return [int(match.group(1)), int(match.group(2))] if match else None


def _keyword(text: str) -> str | None:
    for category, pattern in _KEYWORDS:
        if pattern.search(text):
            return category
    return None


def classify(segment: Segment, *, first_body_of_block: bool,
             own_quest: int | None = None, guide_id: int | None = None) -> dict[str, Any] | None:
    """Return one action, or None for a segment that carries no fact.

    ``own_quest`` is the block's own quest tag: in the block body it names the
    block and is carried by the action's ``quest`` context, not by its refs.
    """
    text = segment.text
    refs = _refs_with_quantities(segment)
    if segment.kind == "block_body" and own_quest is not None:
        refs = [r for r in refs if not (r["kind"] == "quest" and r["dofusdb_id"] == own_quest)]
    coords = coordinates(text)
    # A link to a step of the same guide is a cross-reference, not a guide to follow.
    kinds = {r["kind"] for r in refs
             if not (r["kind"] == "guide" and r["ganymede_guide_id"] == guide_id)}
    self_links_only = bool(refs) and not kinds
    relative = _RELATIVE.search(text)
    zaap = _zaap(text)
    action: dict[str, Any] = {}

    if segment.kind == "block_body" and first_body_of_block and segment.block_status in ("start", "end"):
        kind, basis = _BLOCK_TYPES[segment.block_status], f"quest_block:{segment.block_status}"
    elif segment.kind == "free" and not segment.block_status:
        # Lines outside the checklist: only an explicit move or verb makes an
        # action; anything else is an informational mention (legend, tips).
        category = _keyword(text)
        if not refs and not coords and not relative and not zaap:
            return None
        if relative:
            kind, basis = "move", "relative_move"
        elif category is not None and (refs or category == "move"):
            kind, basis = category, "keyword"
        else:
            kind, basis = "mention", "not_a_checklist_line"
    elif self_links_only and _keyword(text) is None:
        kind, basis = "mention", "same_guide_link"
    elif "dungeon" in kinds:
        kind, basis = "dungeon", "tag:dungeon"
    elif "monster" in kinds:
        kind, basis = "combat", "tag:monster"
    elif "guide" in kinds:
        kind, basis = "follow_guide", "tag:guide"
    elif relative and not refs:
        kind, basis = "move", "relative_move"
    elif (category := _keyword(text)) is not None:
        kind, basis = category, "keyword"
    elif segment.block_status == "setup" and "item" in kinds:
        kind, basis = "prepare", "quest_block:setup"
    elif kinds == {"item"} and all(r.get("quantity") is not None for r in refs if r["kind"] == "item"):
        kind, basis = "obtain", "tag:item_quantity"
    elif kinds == {"quest"}:
        kind, basis = "do_quest", "tag:quest"
    elif (coords or zaap) and not refs:
        kind, basis = "move", "coordinates"
    elif segment.kind == "block_body" and not refs and not coords:
        return None  # quest block header without any further fact
    elif segment.block_status in _BLOCK_TYPES:
        kind, basis = _BLOCK_TYPES[segment.block_status], f"quest_block:{segment.block_status}"
    else:
        kind, basis = "unknown", "no_typed_signal"

    action["type"] = kind
    action["type_basis"] = basis
    action["checklist"] = segment.kind == "checkbox"
    if relative and kind == "move":
        direction = relative.group(2).lower()
        action["relative"] = {"maps": int(relative.group(1)), "direction": _DIRECTION.get(direction, direction)}
    if _TALK.search(text):
        action["npc"] = {"id": None, "status": "absent", "reason": "no_npc_tag_in_source"}
    if zaap and kind in ("move", "mention"):
        action["zaap"] = zaap
    action["refs"] = refs
    action["coords"] = coords
    return action
