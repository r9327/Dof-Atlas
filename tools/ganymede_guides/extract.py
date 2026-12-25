"""Build the normalized ``atlas.ganymede_guide/v1`` document of one guide.

Quest blocks carry Ganymède's own quest number (``questid``), which is not a
DofusDB ID. The title of the block comes first: when only one game quest bears
that name, it is that one (``source_title``), even if the block cites another
quest. Otherwise a block is resolved when it names exactly one DofusDB quest
itself (``same_block``) or when other blocks across all guides pair the same
Ganymède number with exactly one DofusDB ID (``crosswalk``). Conflicting
pairs are ``ambiguous``; no pair at all is ``absent``. Nothing is inferred.
"""
from __future__ import annotations

from typing import Any

import hashlib
import json
from collections import Counter, defaultdict

from tools.ganymede_guides import fights
from tools.ganymede_guides.actions import classify, refs_with_quantities
from tools.ganymede_guides.npc_names import GameNames, normalize, npc_ids
from tools.ganymede_guides.path import read_units
from tools.ganymede_guides.segments import Segment, split_step
from tools.ganymede_guides.source import SourceGuide

FORMAT = "atlas.ganymede_guide/v1"
SCHEMA_VERSION = 1
Crosswalk = dict[int, list[int]]


# (guide, step) -> its real quest. The three orders of Brâkmar share one page copied from the Bonta guide, with Bonta's
# quest (1916): the steps just before and after each belong to the order's own quest, whose objectives have Merkator too,
# and 1916 needs an order of Bonta.
QUEST_FIXES = {(2263, 667): {1916: 1919}, (2263, 677): {1916: 1921}, (2263, 687): {1916: 1920}}
_NAMING_STATUSES = ("start", "end", "setup")


def _names_block(seg: Segment) -> bool:
    """Whether this body segment's quest tag names its own block.

    Start, end and setup bodies name their quest; an in-progress body only
    does so when the tag opens it. Elsewhere a quest tag may cite another
    quest and is kept as a plain reference.
    """
    if seg.block_status in _NAMING_STATUSES:
        return True
    for piece in seg.pieces:
        if isinstance(piece, str):
            if piece.strip():
                return False
        else:
            return piece.kind == "quest"
    return False


def _block_own_quests(segments: tuple[Segment, ...]) -> dict[int, int | None]:
    found: dict[int, set[int]] = defaultdict(set)
    for seg in segments:
        if seg.kind == "block_body" and seg.block_number is not None and _names_block(seg):
            found[seg.block_number].update(r.dofusdb_id for r in seg.refs
                                           if r.kind == "quest" and r.dofusdb_id is not None)
    numbers = {s.block_number for s in segments if s.block_number is not None}
    return {n: (next(iter(found[n])) if len(found[n]) == 1 else None) for n in numbers}


def quest_pairs(guide: SourceGuide) -> list[tuple[int, int]]:
    """Observed (Ganymède quest number, DofusDB quest ID) pairs of one guide."""
    pairs: list[tuple[int, int]] = []
    for step in guide.steps:
        segments = split_step(step.markup).segments
        owns = _block_own_quests(segments)
        seen: set[int] = set()
        for seg in segments:
            number = seg.block_number
            if number is None or number in seen or seg.ganymede_quest_id is None:
                continue
            seen.add(number)
            own = owns.get(number)
            if own is not None:
                pairs.append((seg.ganymede_quest_id, own))
    return pairs


def build_crosswalk(guides: list[SourceGuide]) -> Crosswalk:
    table: dict[int, set[int]] = defaultdict(set)
    for guide in guides:
        for gid, dofusdb in quest_pairs(guide):
            table[gid].add(dofusdb)
    return {gid: sorted(ids) for gid, ids in sorted(table.items())}


def _titled(segments: tuple[Segment, ...], names: GameNames) -> dict[int, int]:
    """Block number -> the only game quest that bears the title of the block."""
    found = {seg.block_number: names.quest_titles.get(normalize(seg.quest_title), ()) for seg in segments if seg.block_number is not None}
    return {number: ids[0] for number, ids in found.items() if number is not None and len(ids) == 1}


def _quest_context(seg: Segment, own: int | None, titled: int | None, crosswalk: Crosswalk) -> dict[str, Any]:
    gid = seg.ganymede_quest_id
    context: dict[str, Any] = {"ganymede_quest_id": gid, "dofusdb_quest_id": None}
    if titled is not None and titled != own:
        context.update(dofusdb_quest_id=titled, resolution="source_title")
    elif own is not None:
        context.update(dofusdb_quest_id=own, resolution="same_block")
    elif gid is None:
        context.update(resolution="absent", reason="quest_block_without_number")
    elif len(crosswalk.get(gid, [])) == 1:
        context.update(dofusdb_quest_id=crosswalk[gid][0], resolution="crosswalk")
    elif crosswalk.get(gid):
        context.update(resolution="ambiguous", candidates=crosswalk[gid])
    else:
        context.update(resolution="absent", reason="no_dofusdb_quest_tag_observed")
    return context


def _note_image(action: dict[str, Any], count: int, relation: str) -> None:
    """Record that ``count`` source pictures illustrate this action (no picture kept)."""
    known = action.get("image")
    if known is None:
        action["image"] = {"count": count, "relation": relation}
    else:
        known["count"] += count
        if known["relation"] != relation:
            known["relation"] = "mixed"


def _ordered_units(seg: Segment, names: GameNames, speaker: list[int], advice: bool,
                   told: list[fights.Sentence]) -> list[dict[str, Any]]:
    """The line's units; each fact names its own game ID instead of a reference rank."""
    found = read_units(seg, names, speaker, advice, told)
    refs = refs_with_quantities(seg)
    for fact, after in ((fact, unit["path"][rank + 1:]) for unit in found for rank, fact in enumerate(unit.get("path", ()))):
        if "ref" not in fact:
            continue
        ref = refs[fact.pop("ref")]
        if ref["kind"] != "item" or ref.get("quantity") is not None or fact["do"] == "ref":
            fact.pop("loose", None)  # "prepare Wheat": how many is not said; "a sword" says one
        fact[ref["kind"]] = ref["ganymede_guide_id" if ref["kind"] == "guide" else "dofusdb_id"]
        if ref.get("quantity") is not None:
            fact["quantity"] = ref["quantity"]
        written = fact["do"] == "from_to" and any("last" not in other for other in after if other["do"] == "steps")
        if ref.get("ganymede_step") is not None and not written:  # "from this guide (at step 25)"
            fact["step"] = ref["ganymede_step"]
    return found


def _only_title(units: list[dict[str, Any]]) -> bool:
    """A "Tips:" line: it says nothing itself, the next line is the advice."""
    return all([fact.get("key") for fact in unit.get("path", ())] == ["tips"] for unit in units)


def build_step(guide_id: int, step, crosswalk: Crosswalk,
               names: GameNames | None = None, number: int = 0) -> dict[str, Any]:
    """One step's ordered actions.

    A picture belongs to the action whose source text holds it (``inside_action``). A
    picture alone on its line illustrates the action just before it in the
    step (``preceding_line``, the source writes "click ... below:"), else the
    first action after it (``following_line``). A step without any action
    keeps its pictures as ``images_without_action``.

    An NPC is named when a highlighted text of the action, or the name written
    after "talk to", equals a game NPC name (``name_ids``: every game NPC with
    that name); the resolver narrows it with the quest facts. The text itself
    is never kept: ``units`` holds the facts read in each sentence, in order.
    """
    names = names or GameNames()
    speaker: list[int] = []
    told: list[fights.Sentence] = []
    parsed = split_step(step.markup)
    owns = _block_own_quests(parsed.segments)
    fixes = QUEST_FIXES.get((guide_id, number), {})
    titles = {block: fixes.get(quest, quest) for block, quest in _titled(parsed.segments, names).items()}
    actions: list[dict[str, Any]] = []
    bodies_seen: set[int] = set()
    waiting_images = 0
    advice = False
    for seg in parsed.segments:
        first_body = False
        if seg.kind == "block_body" and seg.block_number is not None:
            first_body = seg.block_number not in bodies_seen
            bodies_seen.add(seg.block_number)
        own = owns.get(seg.block_number) if seg.block_number is not None else None
        titled = titles.get(seg.block_number) if seg.block_number is not None else None
        action = classify(seg, first_body_of_block=first_body, own_quest=titled or own, guide_id=guide_id)
        lines = _ordered_units(seg, names, speaker, advice, told)
        advice = bool(lines) and _only_title(lines)
        if action is None and lines and not advice:
            action = {"type": "mention", "type_basis": "no_typed_signal", "checklist": seg.kind == "checkbox",
                      "refs": [], "coords": []}
        if action is None:
            if seg.images and actions:
                _note_image(actions[-1], seg.images, "preceding_line")
            else:
                waiting_images += seg.images
            continue
        talks = [fact["npcs"] for unit in lines for fact in unit.get("path", ())
                 if fact["do"] == "talk" and fact.get("npcs")]
        speaker = talks[-1] if talks else speaker
        named = npc_ids(seg.highlights, names.npcs)
        if named:
            action["npc"] = {"name_ids": named, "basis": "highlighted_name_equals_game_name"}
        elif talks and "npc" in action:
            action["npc"] = {"name_ids": talks[0], "basis": "written_name_equals_game_name"}
        if lines:
            action["units"] = lines
        ordered: dict[str, Any] = {"n": len(actions) + 1, **action}
        if seg.block_number is not None:
            ordered["quest_block"] = seg.block_number
            ordered["quest"] = _quest_context(seg, own, titled, crosswalk)
        if seg.images:
            _note_image(ordered, seg.images, "inside_action")
        if waiting_images:
            _note_image(ordered, waiting_images, "following_line")
            waiting_images = 0
        actions.append(ordered)
    fights.name_opponents(told, names)
    position = None
    if step.x is not None and step.y is not None:
        position = {"world": step.world, "x": step.x, "y": step.y}
    out: dict[str, Any] = {
        "step": number or step.order,
        "stable_id": f"ganymede_{guide_id}_s{step.order:04d}",
        "position": position,
        "actions": actions,
    }
    if parsed.unreadable_refs:
        out["unreadable_refs"] = parsed.unreadable_refs
    if waiting_images:
        out["images_without_action"] = waiting_images
    if not actions:
        out["no_action_reason"] = "no_factual_action_in_source_step"
    return out


def dump_lines(data: dict[str, Any], list_key: str) -> str:
    """Stable JSON text: readable header, then one line per ``list_key`` entry.

    Keeps the files small and their diffs one line per step (or guide row).
    """
    head = {k: v for k, v in data.items() if k != list_key}
    text = json.dumps(head, ensure_ascii=False, indent=2)
    rows = [json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in data[list_key]]
    body = "[\n    " + ",\n    ".join(rows) + "\n  ]" if rows else "[]"
    return text[:-2] + f',\n  "{list_key}": {body}\n}}\n'


def dump_compact(data: dict[str, Any], list_key: str) -> str:
    """Stable JSON: one line per header key, then one line per ``list_key`` entry."""
    line = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":"))  # noqa: E731
    head = [f"  {line(k)}: {line(v)}" for k, v in data.items() if k != list_key]
    rows = ",\n    ".join(line(row) for row in data[list_key])
    body = f"[\n    {rows}\n  ]" if data[list_key] else "[]"
    return "{\n" + ",\n".join([*head, f"  {line(list_key)}: {body}"]) + "\n}\n"


def fingerprint(guide_id: int, steps: list[dict[str, Any]]) -> str:
    canonical = json.dumps({"guide_id": guide_id, "steps": steps}, ensure_ascii=False,
                           sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def guide_coverage(steps: list[dict[str, Any]], listed: int | None,
                   source_orders: list[int]) -> dict[str, Any]:
    actions = [a for s in steps for a in s["actions"]]
    refs = [r for a in actions for r in a["refs"]]
    contexts = [a["quest"] for a in actions if "quest" in a]
    units = [unit for a in actions for unit in a.get("units", ())]
    by_kind: dict[str, int] = defaultdict(int)
    for r in refs:
        by_kind[r["kind"]] += 1
    by_type: dict[str, int] = defaultdict(int)
    for a in actions:
        by_type[a["type"]] += 1
    resolution: dict[str, int] = defaultdict(int)
    for c in contexts:
        resolution[c["resolution"]] += 1
    without_id = [a for a in actions if not a["refs"]
                  and not (a.get("quest") or {}).get("dofusdb_quest_id")]
    extracted = {s["step"] for s in steps}
    top = max([*source_orders, listed or 0])
    return {
        "index_listed_steps": listed,
        "source_steps": len(source_orders),
        "extracted_steps": len(steps),
        "missing_steps": [n for n in range(1, len(source_orders) + 1) if n not in extracted],
        "source_order_gaps": [n for n in range(1, top + 1) if n not in set(source_orders)],
        "index_delta": None if listed is None else len(source_orders) - listed,
        "steps_without_action": sum(1 for s in steps if not s["actions"]),
        "actions": len(actions),
        "checklist_actions": sum(1 for a in actions if a["checklist"]),
        "actions_by_type": dict(sorted(by_type.items())),
        "refs_by_kind": dict(sorted(by_kind.items())),
        "item_or_monster_refs_without_quantity": sum(
            1 for r in refs if r["kind"] in ("item", "monster") and r.get("quantity") is None),
        "quest_context_by_resolution": dict(sorted(resolution.items())),
        "actions_without_id": len(without_id),
        "actions_without_id_by_type": dict(sorted(Counter(a["type"] for a in without_id).items())),
        "npc_ids_absent": sum(1 for a in actions if (a.get("npc") or {}).get("status") == "absent"),
        "npc_named_by_source": sum(1 for a in actions if "name_ids" in (a.get("npc") or {})),
        "lines_with_facts_left_out": sum(any("more" in unit for unit in a.get("units", ())) for a in actions),
        "units": len(units), "units_unread": sum("more" in unit for unit in units if not unit.get("advice")),
        "advice": sum(1 for unit in units if unit.get("advice")),
        "advice_unread": sum("more" in unit for unit in units if unit.get("advice")),
        "images": sum(a["image"]["count"] for a in actions if "image" in a)
        + sum(s.get("images_without_action", 0) for s in steps),
        "steps_with_images": sum(1 for s in steps if s.get("images_without_action")
                                 or any("image" in a for a in s["actions"])),
        "images_without_action": sum(s.get("images_without_action", 0) for s in steps),
        "unreadable_refs": sum(s.get("unreadable_refs", 0) for s in steps),
    }


def build_guide(guide: SourceGuide, index_row: dict[str, Any], crosswalk: Crosswalk,
                retrieved_on: str | None, names: GameNames | None = None) -> dict[str, Any]:
    # A reader counts the steps there are: "step 156" of the source is the 156th, even when an order is missing.
    steps = [build_step(guide.guide_id, step, crosswalk, names, number) for number, step in enumerate(guide.steps, 1)]
    listed = index_row.get("listed_step_count")
    coverage = guide_coverage(steps, listed if type(listed) is int else None,
                              [step.order for step in guide.steps])
    coverage["fingerprint"] = fingerprint(guide.guide_id, steps)
    return {
        "schema_version": SCHEMA_VERSION,
        "format": FORMAT,
        "source": {
            "name": "Ganymède",
            "guide_id": guide.guide_id,
            "source_url": f"https://ganymede-app.com/guides/{guide.guide_id}",
            "source_updated_at": guide.updated_at,
            "retrieved_on": retrieved_on,
            "editorial_text_stored": False,
        },
        "coverage": coverage,
        "steps": steps,
    }
