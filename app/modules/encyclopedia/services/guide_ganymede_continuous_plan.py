"""Project the exact signed Ganymède cutover route into per-character stages.

The public Ganymède stage order is authoritative for manual step tracking.
Source action references and coordinates are *not* proof of quest completion
or possessed resources. No auto-checks.
"""
from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from app.modules.encyclopedia.services.guide_ganymede_cutover import (
    certified_payload_sha256,
    select_verified_replacement_path,
)
from app.modules.encyclopedia.services.guide_ganymede_plan_input import (
    _apply_localized_label,
    _localized_labels,
    prepare_ganymede_plan_input,
)
from app.modules.encyclopedia.services.guide_ganymede_preparation import (
    stage_preparation_preview,
    summarize_stage_preparation,
)
from app.modules.encyclopedia.services.guide_route_naming import (
    title_for_ganymede_step,
)


def _quest_link_by_id(
    quest_id: int | None,
    provider: object | None,
    names: dict[int, str | None],
) -> dict[str, Any] | None:
    """Match a source quest ID to the existing Atlas QuestProvider by ID only."""
    if quest_id is None:
        return None
    if type(quest_id) is not int or quest_id <= 0:
        raise ValueError("Invalid source quest ID")
    if quest_id not in names:
        resolved = None
        if provider is not None:
            getter = getattr(provider, "get_quest", None)
            if not callable(getter):
                raise ValueError("Expected the existing get_quest(id) provider contract")
            record = getter(quest_id)
            if record is not None:
                if type(getattr(record, "id", None)) is not int or record.id != quest_id:
                    raise ValueError("Source quest and Atlas catalogue IDs do not match")
                name = getattr(record, "name", None)
                if isinstance(name, str) and name.strip():
                    resolved = name.strip()
        names[quest_id] = resolved
    name = names[quest_id]
    return {
        "quest_id": quest_id,
        "quest_name": name,
        "catalog_id_verified": name is not None,
        "navigation_allowed": name is not None,
        "quest_completion_verified": False,
    }


def canonical_map_positions_from_doduda(
    raw_maps: Mapping[int, Mapping[str, object]],
    map_ids: Iterable[int],
) -> dict[int, tuple[int, int]]:
    """Resolve only requested map IDs from the already-loaded Atlas snapshot.

    AdventureRouteAdapter.raw_maps comes from Doduda maps_information.json.
    Unavailable, malformed or sentinel positions are omitted from map review.
    """
    if not isinstance(raw_maps, Mapping):
        raise ValueError("Canonical game map records must be a mapping")
    result: dict[int, tuple[int, int]] = {}
    for map_id in dict.fromkeys(map_ids):
        if type(map_id) is not int or map_id <= 0:
            raise ValueError("Canonical map IDs must be positive integers")
        record = raw_maps.get(map_id)
        if not isinstance(record, Mapping):
            continue
        if ("id" in record
                and (type(record["id"]) is not int or record["id"] != map_id)):
            continue
        x, y = record.get("posX"), record.get("posY")
        if (type(x) is int and type(y) is int
                and -(2**31) not in (x, y)
                and abs(x) <= 10000 and abs(y) <= 10000):
            result[map_id] = (x, y)
    return result


def _load_signed_route(
    guides_dir: Path, audited_needs: Mapping[str, Any], atlas_guide_id: str,
) -> tuple[dict, dict]:
    """Reload the signed route and prove it is the one the audit described."""
    path = select_verified_replacement_path(
        Path(guides_dir), {"id": atlas_guide_id, "category": "dofus"},
        allow_source_manual=True,
    )
    if path is None:
        raise ValueError("No signed, manually trackable Ganymède replacement")
    payload = json.loads(path.read_text(encoding="utf-8"))
    manifest = json.loads((path.parent / "cutover_manifest.json").read_text(encoding="utf-8"))
    record = manifest.get("guides", {}).get(atlas_guide_id, {})
    if (not isinstance(record, dict)
            or record.get("status") != "TRUSTED_SOURCE_STEPS"
            or certified_payload_sha256(payload) != record.get("payload_sha256")):
        raise ValueError("Signed Ganymède route changed while loading")
    steps = payload["sections"][0]["steps"]
    guide_id = payload["source_guide_id"]
    if (audited_needs["guides"][atlas_guide_id]["source_guide_id"] != guide_id
            or len(steps) != record["source_step_count"]):
        raise ValueError("Audited needs and signed Ganymède route disagree")
    return payload, record


def _audited_actions_by_position(
    proposals: Iterable[dict[str, Any]],
) -> dict[str, dict[int, dict]]:
    """Index audited actions by stable step ID, then by source position."""
    by_step: dict[str, dict[int, dict]] = {}
    for proposal in proposals:
        sid, action_index = proposal["stable_step_id"], proposal["source_action_index"]
        if action_index in by_step.setdefault(sid, {}):
            raise ValueError("Duplicate audited action at source position")
        by_step[sid][action_index] = proposal
    return by_step


def _manual_marks(
    completed_source_steps: Mapping[str, Iterable[str]] | None,
    selected: Iterable[str],
    valid_ids: set[str],
) -> dict[str, frozenset[str]]:
    """Validate manual progress: selected characters and known steps only."""
    manual_marks = completed_source_steps or {}
    if not isinstance(manual_marks, Mapping) or any(
        key not in selected for key in manual_marks
    ):
        raise ValueError("Manual progress must belong to a selected character")
    marks: dict[str, frozenset[str]] = {}
    for key in selected:
        values = manual_marks.get(key, ())
        if isinstance(values, (str, bytes)) or not isinstance(
            values, (set, frozenset, list, tuple)
        ):
            raise ValueError("Manual progress needs explicit stable step IDs")
        items = tuple(values)
        if (any(not isinstance(item, str) or item not in valid_ids for item in items)
                or len(items) != len(set(items))):
            raise ValueError("Foreign, duplicated or invalid Ganymède progress ID")
        marks[key] = frozenset(items)
    return marks


def _index_preparation(
    rows: Iterable[dict], step_count: int,
) -> tuple[dict[str, list[dict]], dict[int, list[dict]]]:
    """Index needs by the step that mentions them and by the step that needs them."""
    preparation_by_step: dict[str, list[dict]] = {}
    preparation_due_step: dict[int, list[dict]] = {}
    for row in rows:
        preparation_by_step.setdefault(row["source_step_id"], []).append(row)
        due = row["needed_at_source_step"]
        if type(due) is not int or not 1 <= due <= step_count:
            raise ValueError("Preparation need points outside signed Ganymède steps")
        preparation_due_step.setdefault(due, []).append(row)
    return preparation_by_step, preparation_due_step


def _signed_references(action: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "object_ids": list(dict.fromkeys(
            ([action["object_id"]] if type(action.get("object_id")) is int else [])
            + (action.get("object_ids") or [])
        )),
        "quest_id": action.get("quest_id"),
        "monster_id": action.get("monster_id"),
        "dungeon_id": action.get("dungeon_id"),
        "guide_id": action.get("guide_id"),
    }


def _audited_action_facts(
    row: Mapping[str, Any], action: Mapping[str, Any],
    signed_references: Mapping[str, Any],
) -> dict[str, Any]:
    """Facts of an action the audit described; it may never contradict the route."""
    if row["source_label"] != action["label"]:
        raise ValueError("Audited action no longer matches signed source")
    classification = row["classification"]
    audited_references = row["source_references"]
    for namespace, observed in audited_references.items():
        signed = signed_references[namespace]
        # A preparation audit can omit the associated quest ID,
        # but must never contradict an ID actually reported.
        if namespace == "object_ids":
            if observed and set(observed) != set(signed):
                raise ValueError("Conflicting source object IDs")
        elif observed is not None and observed != signed:
            raise ValueError(f"Conflicting source {namespace} ID")
    details = row["source_details"]
    tree_predecessor = (
        details.get("public_tree_predecessor_verified") is True
        if row["kind"] == "guide_dependency" else False
    )
    if (classification == "related_guide_reference"
            and details.get("public_tree_predecessor_verified") is not False):
        raise ValueError("Navigation link cannot block the route")
    if (row["kind"] == "guide_dependency"
            and classification == "prerequisite_candidate"
            and details.get("public_tree_predecessor_verified") is not True):
        raise ValueError("Only proven Ganymède tree ancestors are predecessors")
    return {
        "display_label": row["display_label"],
        "localized_name_verified": row["localized_name_verified"],
        "classification": classification,
        "optional": row["optional"],
        "quantity_candidate": row["quantity_candidate"],
        "obtainable_on_route_candidate": classification == "acquire_on_route_candidate",
        "public_tree_predecessor_verified": tree_predecessor,
    }


def _unaudited_action_facts(
    action: Mapping[str, Any], signed_references: Mapping[str, Any],
    labels: Mapping[tuple[int, str, int], dict], *, guide_id: int, step_id: str, index: int,
) -> dict[str, Any]:
    """Facts of an action without audited preparation.

    It still belongs to the route; its references are display-only, not canonical.
    """
    overlay = {
        "source_guide_id": guide_id,
        "stable_step_id": step_id,
        "source_action_index": index,
        "source_references": signed_references,
        "source_label": action["label"],
    }
    _apply_localized_label(overlay, labels)
    return {
        "display_label": overlay["display_label"],
        "localized_name_verified": overlay["localized_name_verified"],
        "classification": "source_action_reference",
        "optional": action.get("optional") is True,
        "quantity_candidate": None,
        "obtainable_on_route_candidate": False,
        "public_tree_predecessor_verified": False,
    }


def _project_step_actions(
    step: Mapping[str, Any], audited: Mapping[int, dict], labels: Mapping[tuple[int, str, int], dict],
    quest_provider: object | None, quest_names: dict[int, str | None], *, guide_id: int,
) -> tuple[list[dict], list[dict], set[str]]:
    """Return action rows, quests linked once per step, and audited proposal IDs."""
    candidates = step["source_action_candidates"]
    if not isinstance(candidates, list):
        raise ValueError("Missing source actions")
    action_rows: list[dict] = []
    linked_quests: list[dict] = []
    covered: set[str] = set()
    seen_quest_ids: set[int] = set()
    for index, action in enumerate(candidates):
        if not isinstance(action, dict) or not isinstance(action.get("label"), str):
            raise ValueError("Malformed source action")
        references = _signed_references(action)
        row = audited.get(index)
        if row is not None:
            facts = _audited_action_facts(row, action, references)
            covered.add(row["proposal_id"])
        else:
            facts = _unaudited_action_facts(
                action, references, labels,
                guide_id=guide_id, step_id=step["id"], index=index,
            )
        quest_link = _quest_link_by_id(references["quest_id"], quest_provider, quest_names)
        show_quest_button = False
        if quest_link is not None and quest_link["quest_id"] not in seen_quest_ids:
            seen_quest_ids.add(quest_link["quest_id"])
            linked_quests.append(quest_link)
            show_quest_button = quest_link["navigation_allowed"]
        action_rows.append({
            "source_action_index": index,
            "quest_reference": quest_link,
            "quest_hover_name": quest_link["quest_name"] if quest_link else None,
            "show_quest_button": show_quest_button,
            "kind": action.get("kind"),
            "source_label": action["label"],
            "display_label": facts["display_label"],
            "localized_name_verified": facts["localized_name_verified"],
            "classification": facts["classification"],
            "source_references": references,
            "optional": facts["optional"],
            "quantity_candidate": facts["quantity_candidate"],
            "obtainable_on_route_candidate": facts["obtainable_on_route_candidate"],
            "public_tree_predecessor_verified": facts["public_tree_predecessor_verified"],
            "navigation_only": facts["classification"] == "related_guide_reference",
            "must_purchase": False,
            "canonical_objective_verified": False,
            "auto_completion_allowed": False,
        })
    return action_rows, linked_quests, covered


def _observed_positions(step: Mapping[str, Any]) -> list[list[int]]:
    positions = step.get("source_coordinates_mentioned", [])
    if not isinstance(positions, list):
        raise ValueError("Malformed observed coordinates")
    if any(not isinstance(p, list) or len(p) != 2 or any(
        type(v) is not int for v in p
    ) for p in positions):
        raise ValueError("Invalid observed Ganymède coordinates")
    return positions


def project_ganymede_continuous_plan(
    guides_dir: Path,
    audited_needs: Mapping[str, object],
    atlas_guide_id: str,
    character_keys: Iterable[str],
    *,
    completed_source_steps: Mapping[str, Iterable[str]] | None = None,
    known_owned_items: Mapping[str, Mapping[int, int]] | None = None,
    french_label_evidence: Mapping[str, object] | None = None,
    quest_provider: object | None = None,
) -> dict[str, object]:
    """Join all signed source steps and audited needs without losing empty stages.

    `completed_source_steps` is *manual*, scoped by stable character key to
    step IDs for this one guide. It cannot certify linked quests or items.
    The projection retains source coordinates for display.
    """
    source = prepare_ganymede_plan_input(
        audited_needs, character_keys,
        atlas_guide_ids=[atlas_guide_id],
        french_label_evidence=french_label_evidence,
    )
    selected = source["selected_character_keys"]
    payload, record = _load_signed_route(Path(guides_dir), audited_needs, atlas_guide_id)
    steps = payload["sections"][0]["steps"]
    guide_id = payload["source_guide_id"]
    by_step = _audited_actions_by_position(source["source_action_proposals"])
    marks = _manual_marks(completed_source_steps, selected, {step["id"] for step in steps})

    preparation = stage_preparation_preview(
        source,
        known_owned_items=known_owned_items,
        completed_source_steps={
            key: {atlas_guide_id: marks[key]} for key in selected
        },
    )
    preparation_by_step, preparation_due_step = _index_preparation(
        preparation["rows"], len(steps),
    )
    compact = summarize_stage_preparation(preparation)
    labels = _localized_labels(french_label_evidence)
    quest_names: dict[int, str | None] = {}
    stages = []
    covered: set[str] = set()
    for number, step in enumerate(steps, 1):
        sid = f"ganymede_{guide_id}_step_{number:04d}"
        if (step["id"] != sid
                or step["source_step_number"] != number
                or step["source_guide_id"] != guide_id
                or step["auto_completion_allowed"] is not False
                or step["manual_completion_allowed"] is not True):
            raise ValueError("Invalid signed step identity or completion contract")
        pending = [key for key in selected if sid not in marks[key]]
        completed = [key for key in selected if sid in marks[key]]
        action_rows, linked_quests, step_covered = _project_step_actions(
            step, by_step.get(sid, {}), labels, quest_provider, quest_names, guide_id=guide_id,
        )
        covered |= step_covered
        positions = _observed_positions(step)
        title = title_for_ganymede_step(step["title"], number)
        stages.append({
            "id": sid,
            "source_step_number": number,
            "source_page": step["source_page"],
            "title": step["title"],
            "short_title": title.text,
            "title_review_required": title.review_required,
            "source_coordinates_mentioned": positions,
            "action_rows": action_rows,
            "linked_quests": linked_quests,
            "preparation_rows": preparation_by_step.get(sid, []),
            # Source occurrence and due time are different: a need mentioned
            # early can matter just before a much later dungeon/action.
            "preparation_due_rows": preparation_due_step.get(number, []),
            "pending_character_keys": pending,
            "manually_completed_character_keys": completed,
            "all_selected_participants_completed": bool(selected) and not pending,
            "automatic_completion_allowed": False,
        })
    missing = {
        row["proposal_id"] for row in source["source_action_proposals"]
    } - covered
    if missing:
        raise ValueError("Audited source actions are absent from signed route")
    actual = next(
        (step["id"] for step in stages if step["pending_character_keys"]), None
    )
    return {
        "schema_version": 1,
        "status": "TRUSTED_SOURCE_STEPS_MANUAL_ONLY",
        "atlas_guide_id": atlas_guide_id,
        "source_guide_id": guide_id,
        "source_payload_sha256": record["payload_sha256"],
        "selected_character_keys": selected,
        "source_step_count": len(stages),
        "source_action_count": sum(len(step["action_rows"]) for step in stages),
        "audited_action_count": len(covered),
        "catalog_quest_ids_resolved": sum(name is not None for name in quest_names.values()),
        "catalog_quest_ids_unresolved": sum(name is None for name in quest_names.values()),
        "preparation_item_occurrences": preparation["open_item_occurrences_per_character"],
        "preparation_summary": compact,
        "unknown_stock_rows": preparation["unknown_stock_rows"],
        "must_purchase": False,
        "actual_step_id": actual,
        "manual_progress_only": True,
        "auto_completion_allowed": False,
        "ready_for_automatic_planning": False,
        "stages": stages,
    }


__all__ = [
    "canonical_map_positions_from_doduda", "project_ganymede_continuous_plan",
]
