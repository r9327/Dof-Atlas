"""Continuous original-source Guide reading with viewport-sized pages.

A reading page is ONLY presentation. The untouched source cards keep their
original IDs, complete authored blocks, prerequisites, and progress contract.
No generated step headings, guessed Quest order, or sentence splitting.
"""
from __future__ import annotations

import copy
import math
import re
from typing import Any

from app.core.map_coordinates import BRACKETED_POSITION_RE, normalize_coordinate_pair
from app.ui.entity_link_roles import GUIDE_SOURCE_HIGHLIGHT_COLOR_ROLES

SOURCE_PAGE_TARGET_LINES = 18

_RELATIVE_MAP_MOVE = re.compile(
    r"(?:(?:allez|avancez|faites|fais) +)?(?:[0-9]+|une?) +(?:maps?|cartes?) +"
    r"(?:(?:en (?:haut|bas))(?: [àa] (?:gauche|droite))?|[àa] (?:gauche|droite))"
    r"|(?:go |move )?(?:[0-9]+|one) +maps? +(?:up|down|left|right)(?:[- ](?:left|right))?",
    re.IGNORECASE,
)


def _remaining_runs(runs: list[dict[str, Any]], prefix: str) -> list[dict[str, Any]]:
    """Strip an explicitly indexed prerequisite prefix without altering runs."""
    size = len(prefix)
    remaining = []
    for run in runs:
        if size >= len(run["text"]):
            size -= len(run["text"])
            continue
        item = dict(run)
        item["text"] = item["text"][size:]
        size = 0
        remaining.append(item)
    if size or not remaining:
        raise ValueError("Invalid source prerequisite prefix")
    return remaining


def _is_relative_map_move(text: str, runs: list[dict[str, Any]]) -> bool:
    return (
        _RELATIVE_MAP_MOVE.fullmatch(text.strip().rstrip(". ")) is not None
        and not any(run.get("href") or run.get("entity_id") for run in runs)
    )


def _is_zaap_caption(text: str, runs: list[dict[str, Any]]) -> bool:
    label = text.strip().casefold()
    return (
        (label.startswith("zaap ") or label.endswith(" zaap"))
        and not BRACKETED_POSITION_RE.search(label)
        and not any(run.get("href") or run.get("entity_id") for run in runs)
    )


def _has_travel_link(runs: list[dict[str, Any]]) -> bool:
    for run in runs:
        role = run.get("role", "plain")
        text = run["text"]
        if role == "position":
            match = BRACKETED_POSITION_RE.fullmatch(text.strip())
            if match and normalize_coordinate_pair(*match.groups()) is not None:
                return True
        elif (
            not run.get("href")
            and (role == "plain" or role in GUIDE_SOURCE_HIGHLIGHT_COLOR_ROLES)
            and any(normalize_coordinate_pair(*match.groups()) is not None
                    for match in BRACKETED_POSITION_RE.finditer(text))
        ):
            return True
    return False


_TRAVEL_LEAD = re.compile(
    r"(?:(?:ensuite|puis) +)?(?:allez|rendez-vous) +(?:en|à)|"
    r"(?:(?:then|next) +)?(?:go|head) +to", re.IGNORECASE,
)
_DUNGEON_ACTION = re.compile(
    r"\b(?:effectuez|effectuer|faites|faire|terminez|terminer)\s+(?:(?:le|ce)\s+)?donjon\b"
    r"|\b(?:complete|run|finish)\s+(?:(?:the|this)\s+)?dungeon\b", re.IGNORECASE,
)
_TRAVEL_TAIL = re.compile(r"(?:\[zaap:\s*-?\d+\s*,\s*-?\d+\s*\])?\s*\.?", re.IGNORECASE)
_MONSTER_AMOUNT = re.compile(r"\s*([1-9][0-9]{0,8})\s*[x×]?\s*", re.IGNORECASE)


def _compact_travel_runs(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    text = "".join(run["text"] for run in runs).strip()
    match = BRACKETED_POSITION_RE.search(text)
    if (
        match and _TRAVEL_LEAD.fullmatch(text[:match.start()].strip())
        and _TRAVEL_TAIL.fullmatch(text[match.end():].strip())
        and not any(run.get("href") or run.get("entity_id") for run in runs)
        and normalize_coordinate_pair(*match.groups()) is not None
    ):
        for run in runs:
            if run["text"].strip() == match.group():
                return [{**run, "text": match.group()}]
        return [{"role": "position", "text": match.group()}]
    return runs


def source_monster_target(item: dict[str, Any]) -> tuple[int, int, str] | None:
    runs = item.get("runs") or []
    typed = [i for i, run in enumerate(runs)
             if run.get("role") in {"monster", "boss"} and type(run.get("entity_id")) is int]
    if len(typed) != 1 or not item.get("id"):
        return None
    index = typed[0]
    amount = _MONSTER_AMOUNT.fullmatch("".join(run["text"] for run in runs[:index]))
    if amount is None or "".join(run["text"] for run in runs[index + 1:]).strip() not in {"", "."}:
        return None
    return runs[index]["entity_id"], int(amount[1]), runs[index]["text"].strip()


def source_dungeon_target(runs: list[dict[str, Any]]) -> int | None:
    ids = {run["entity_id"] for run in runs
           if run.get("role") == "dungeon" and type(run.get("entity_id")) is int}
    if len(ids) == 1 and _DUNGEON_ACTION.search("".join(run["text"] for run in runs)):
        return next(iter(ids))
    return None


def source_route_blocks(
    rich: list[dict[str, Any]], excluded: set[int], inline: dict[int, str],
):
    """Yield visible blocks with their original indexes for both reader modes."""
    clickable_destination = False
    zaap_caption_index = -1
    for block_index, block in enumerate(rich):
        if block_index in excluded:
            continue
        if block["type"] == "image" and block["alt"].strip().casefold() == "zaap":
            zaap_caption_index = block_index + 1
            continue
        current = copy.deepcopy(block)
        if block_index in inline:
            if current["type"] != "paragraph":
                raise ValueError("Prerequisite prefix is not original prose")
            current["runs"] = _remaining_runs(current["runs"], inline[block_index])
        if current["type"] in {"paragraph", "heading"}:
            runs = current["runs"]
            text = "".join(run["text"] for run in runs)
            if block_index == zaap_caption_index and _is_zaap_caption(text, runs):
                continue
            if (clickable_destination and current["type"] == "paragraph"
                    and _is_relative_map_move(text, runs)):
                continue
            clickable_destination = _has_travel_link(runs)
            current["runs"] = _compact_travel_runs(runs)
        if current["type"] == "checklist":
            for item_index, item in enumerate(current["items"]):
                runs = item.get("runs") or []
                if (block_index == zaap_caption_index and item_index == 0
                        and _is_zaap_caption(item["text"], runs)):
                    continue
                if clickable_destination and _is_relative_map_move(item["text"], runs):
                    continue
                clickable_destination = clickable_destination or _has_travel_link(runs)
                if runs:
                    item["runs"] = _compact_travel_runs(runs)
                yield block_index, {"type": "checklist_item", "item": item}
        else:
            yield block_index, current


def authored_reading_blocks(cards: Any) -> tuple[dict[str, Any], ...]:
    """Project source blocks in order for the coordinate-based reader."""
    result: list[dict[str, Any]] = []
    for source_index, card in enumerate(cards):
        original = (card.get("manual_runtime_metadata") or {}).get("source_step")
        if not isinstance(original, dict):
            raise ValueError(f"Source fiche {source_index + 1} has no original step")
        actions = original.get("actions")
        if not isinstance(actions, list) or len(actions) != 1:
            raise ValueError("One authored fiche must retain exactly one source action")
        rich = actions[0].get("rich_blocks")
        if not isinstance(rich, list):
            raise ValueError("Missing original source rich blocks")
        excluded = set(card.get("manual_prerequisite_block_indexes", ()))
        excluded.update(card.get("manual_preparation_block_indexes", ()))
        excluded.update(card.get("manual_reward_block_indexes", ()))
        inline = {
            entry["block_index"]: entry["prefix"]
            for entry in card.get("manual_prerequisite_inline_leads", ())
        }
        result.extend({
            "source_index": source_index,
            "source_block_index": block_index,
            "block": block,
        } for block_index, block in source_route_blocks(rich, excluded, inline))
    return tuple(result)


def review_candidate_reading_blocks(cards: Any) -> tuple[dict[str, Any], ...]:
    """Read-only Cawotte pilot pages using its existing source action labels.

    Prerequisites/materials remain in their own tabs. No candidate action
    gains gameplay authority; original source IDs and 64 cards remain intact.
    """
    result: list[dict[str, Any]] = []
    for source_index, card in enumerate(cards):
        if card.get("manual_review_only") is not True or not card.get("source_step_id"):
            raise ValueError("Preview pagination requires typed review-only source IDs")
        sections = card.get("manual_sections") or {}
        rows = sections.get("now", ()) if isinstance(sections, dict) else ()
        if not isinstance(rows, (tuple, list)):
            raise ValueError("Invalid authored preview actions")
        for source_action_index, row in enumerate(rows):
            if not isinstance(row, dict):
                raise ValueError("Invalid authored preview action")
            text = str(row.get("text") or "").strip()
            if not text:
                continue
            position = str(row.get("position") or "").strip()
            runs: list[dict[str, Any]] = []
            match = BRACKETED_POSITION_RE.fullmatch(position)
            target = normalize_coordinate_pair(*match.groups()) if match else None
            if target is not None:
                runs.append({
                    "text": position, "role": "position",
                    "href": "travel-copy:" + target,
                })
                runs.append({"text": " · ", "role": "plain"})
            runs.append({"text": text, "role": "plain"})
            result.append({
                "source_index": source_index,
                "source_step_id": str(card["source_step_id"]),
                "source_action_index": source_action_index,
                "block": {"type": "paragraph", "runs": runs},
            })
    return tuple(result)


def _visual_line_cost(block: dict[str, Any], chars_per_line: int) -> int:
    kind = block["type"]
    if kind == "image":
        return 7  # Shared thumbnail <=160px at ~20px per line.
    if kind == "checklist_item":
        text = block["item"]["text"]
    else:
        text = "".join(run["text"] for run in block["runs"])
    # Author-owned hard returns remain intact; Qt handles actual wrapping.
    return max(1, sum(
        max(1, math.ceil(len(line) / max(24, chars_per_line)))
        for line in text.split("\n")
    ))


def paginate_authored_blocks(
    blocks: tuple[dict[str, Any], ...],
    *,
    chars_per_line: int,
    target_lines: int = SOURCE_PAGE_TARGET_LINES,
) -> tuple[tuple[dict[str, Any], ...], ...]:
    """Balance whole authored blocks near 18 lines; avoid short tails when possible.

    Up to two extra visual lines per page let an otherwise orphaned final
    block fit earlier. One long authored paragraph may exceed this budget:
    it scrolls intact rather than being cut between pages.
    """
    if not isinstance(chars_per_line, int) or chars_per_line < 24:
        raise ValueError("Viewport must provide an estimated reading width")
    if not 8 <= target_lines <= 32:
        raise ValueError("Invalid reading line budget")
    if not blocks:
        return ()
    max_lines = target_lines + 2
    # A large paragraph owns one scrollable page; it must not create a
    # fictitious backlog of empty pages when estimating page count.
    costs = [
        min(max_lines, _visual_line_cost(entry["block"], chars_per_line))
        for entry in blocks
    ]
    remaining_cost = sum(costs)
    remaining_pages = min(len(blocks), max(1, math.ceil(remaining_cost / max_lines)))
    pages: list[tuple[dict[str, Any], ...]] = []
    current: list[dict[str, Any]] = []
    current_cost = 0
    for index, (entry, cost) in enumerate(zip(blocks, costs)):
        # Recalculate the ideal average after EVERY finished page. A fixed
        # per-page budget would leave one lonely action on the final page.
        if current:
            ideal = remaining_cost / remaining_pages
            entries_after = len(blocks) - index
            may_close = remaining_pages > 1 and entries_after >= remaining_pages - 1
            # The average is a balancing hint, not permission to overflow a
            # page. Whole blocks can require more pages than the sum-based
            # estimate, especially when several long paragraphs are adjacent.
            if current_cost + cost > max_lines or (may_close and (
                current_cost >= ideal
                or abs(current_cost - ideal) <= abs(current_cost + cost - ideal)
            )):
                pages.append(tuple(current))
                remaining_cost -= current_cost
                remaining_pages = max(
                    1, remaining_pages - 1, math.ceil(remaining_cost / max_lines),
                )
                current = []
                current_cost = 0
        current.append(entry)
        current_cost += cost
    if current:
        pages.append(tuple(current))
    return tuple(pages)

def source_page_for_index(
    pages: tuple[tuple[dict[str, Any], ...], ...], source_index: int
) -> int:
    """Find an original step's page without losing stable source IDs."""
    for page_number, page in enumerate(pages):
        if any(entry["source_index"] == source_index for entry in page):
            return page_number
    # A source fiche may consist exclusively of dedicated prerequisites.
    # Its identity maps to the first following page (or the final page).
    for page_number, page in enumerate(pages):
        if page[0]["source_index"] > source_index:
            return page_number
    return max(0, len(pages) - 1)
