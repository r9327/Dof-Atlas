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
from app.modules.encyclopedia.services.guide_generated_route_reading import _native_review_ids

SOURCE_PAGE_TARGET_LINES = 18
STEP_PAGE_LINES = (12, 20)  # fewest and most lines of a page made of whole steps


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


_TRAVEL_LEAD = re.compile(
    r"(?:(?:ensuite|puis) +)?(?:allez|rendez-vous) +(?:en|à)|"
    r"(?:(?:then|next) +)?(?:go|head) +to", re.IGNORECASE,
)
_DUNGEON_ACTION = re.compile(
    r"\b(?:effectuez|effectuer|faites|faire|terminez|terminer|"
    r"parlez\s+(?:au|aux|à)\s+[^.!?;:\n]+?\s+pour\s+effectuer)"
    r"\s+(?:(?:le|ce)\s+)?donjon\b"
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
    if len(ids) == 1 and _DUNGEON_ACTION.match("".join(run["text"] for run in runs).lstrip()):
        return next(iter(ids))
    return None


def source_route_blocks(
    rich: list[dict[str, Any]], card: dict[str, Any],
):
    """Yield the authored route blocks used for display and objective validation."""
    excluded = set(card.get("manual_prerequisite_block_indexes", ()))
    excluded.update(card.get("manual_preparation_block_indexes", ()))
    excluded.update(card.get("manual_reward_block_indexes", ()))
    inline = {
        entry["block_index"]: entry["prefix"]
        for entry in card.get("manual_prerequisite_inline_leads", ())
    }
    for block_index, block in enumerate(rich):
        if block_index in excluded:
            continue
        if block["type"] == "image" and block["alt"].strip().casefold() == "zaap":
            continue
        current = copy.deepcopy(block)
        if block_index in inline:
            if current["type"] != "paragraph":
                raise ValueError("Prerequisite prefix is not original prose")
            current["runs"] = _remaining_runs(current["runs"], inline[block_index])
        if current["type"] in {"paragraph", "heading"}:
            current["runs"] = _compact_travel_runs(current["runs"])
        if current["type"] == "checklist":
            for item in current["items"]:
                runs = item.get("runs") or []
                if runs:
                    item["runs"] = _compact_travel_runs(runs)
                yield block_index, {"type": "checklist_item", "item": item}
        else:
            yield block_index, current


def _shows_source_position(block: dict[str, Any], position: str) -> bool:
    if block["type"] == "checklist_item":
        item = block["item"]
        runs = item.get("runs") or [{"text": item["text"]}]
    else:
        runs = block.get("runs", ())
    return any(
        normalize_coordinate_pair(*match.groups()) == position
        for run in runs
        for match in BRACKETED_POSITION_RE.finditer(run["text"])
    )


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
        visible = tuple(source_route_blocks(rich, card))
        # The continuous reader hides the source heading. Retain its exact
        # coordinate when the authored route text has no equivalent position.
        coordinates = original.get("coordinates")
        if isinstance(coordinates, (tuple, list)) and len(coordinates) == 2:
            position = normalize_coordinate_pair(*(str(value) for value in coordinates))
            if position is not None and not any(
                _shows_source_position(block, position) for _, block in visible
            ):
                result.append({
                    "source_index": source_index,
                    "source_block_index": None,
                    "block": {"type": "paragraph", "runs": [
                        {"role": "position", "text": f"[{position}]"},
                    ]},
                })
        result.extend({
            "source_index": source_index,
            "source_block_index": block_index,
            "block": block,
        } for block_index, block in visible)
    return tuple(result)


def review_candidate_reading_blocks(cards: Any) -> tuple[dict[str, Any], ...]:
    """Read-only review pages using existing source or generated action labels.

    Original source IDs remain intact. Generated native identities are only
    evidence; no candidate action gains gameplay authority.
    """
    result: list[dict[str, Any]] = []
    seen_native: set[str] = set()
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
            native_ids = _native_review_ids(row)
            text = str(row.get("text") or "").strip()
            if not text:
                if native_ids:
                    raise ValueError("Native review action has no instruction")
                continue
            if seen_native.intersection(native_ids):
                raise ValueError("Repeated native action in review")
            seen_native.update(native_ids)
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
            role = "warning" if row.get("kind") == "warning" else "plain"
            runs.append({"text": text, "role": role})
            entry = {
                "source_index": source_index,
                "source_step_id": str(card["source_step_id"]),
                "source_action_index": source_action_index,
                "block": {"type": "paragraph", "runs": runs},
            }
            if native_ids:
                entry["native_action_ids"] = native_ids
            result.append(entry)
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

def step_line_cost(blocks: list[dict[str, Any]], chars_per_line: int) -> int:
    """Visual lines of one whole step, its checklist rows counted one by one."""
    rows = [
        row for block in blocks
        for row in ([{"type": "checklist_item", "item": item} for item in block["items"]]
                    if block["type"] == "checklist" else [block])
    ]
    return sum(_visual_line_cost(row, chars_per_line) for row in rows)


def page_lines(visible: int) -> int:
    """The most lines of a page for a window that shows ``visible`` of them."""
    return min(max(visible, STEP_PAGE_LINES[0]), STEP_PAGE_LINES[1])


def paginate_whole_steps(
    costs: list[int], *, least: int = STEP_PAGE_LINES[0], most: int = STEP_PAGE_LINES[1],
) -> tuple[range, ...]:
    """Group whole steps into pages of ``least`` to ``most`` lines, never cutting one.

    Only the last page may be shorter, and only a step that is longer on its own
    may exceed the limit. When no grouping satisfies both, the one that misses
    them by the fewest lines wins, then the one with the fewest pages.
    """
    best: list[tuple[int, int, int]] = [(0, 0, 0)]  # (lines missed, pages, start of the last page)
    for end in range(1, len(costs) + 1):
        choice = None
        total = longest = 0
        for start in range(end - 1, -1, -1):
            total += costs[start]
            longest = max(longest, costs[start])
            excess = max(0, total - max(most, longest))
            missed = excess + (max(0, least - total) if end < len(costs) else 0)
            candidate = (best[start][0] + missed, best[start][1] + 1, start)
            if choice is None or candidate[:2] < choice[:2]:
                choice = candidate
            if excess > most:
                break
        best.append(choice)
    pages = []
    end = len(costs)
    while end:
        start = best[end][2]
        pages.append(range(start, end))
        end = start
    return tuple(reversed(pages))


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
