"""Read-only candidate review for signed Ganymède and Atlas quest-start maps.

A matching quest ID and location are NOT permission to issue game commands.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from pathlib import Path

from app.core.character_identity import require_character_key
from app.modules.encyclopedia.services.adventure_route_engine import RouteAction
from app.modules.encyclopedia.services.guide_ganymede_cutover import (
    certified_payload_sha256,
    select_verified_replacement_path,
)


def _validate_start_correspondence(
    step: Mapping[str, object],
    action: RouteAction,
    canonical_map_positions: Mapping[int, tuple[int, int]],
) -> None:
    """Require the signed step and independent Atlas quest-start map to agree."""
    if not isinstance(action, RouteAction):
        raise ValueError("Reviewed binding must provide a canonical RouteAction")
    candidates = step.get("source_action_candidates")
    if not isinstance(candidates, list) or not candidates:
        raise ValueError("Reviewed source step has no structured actions")
    starts = [
        row for row in candidates
        if isinstance(row, Mapping) and row.get("kind") == "quest_start"
    ]
    passive = {"prepare_object", "optional_preparation", "optional_drop"}
    if (len(starts) != 1
            or any(not isinstance(row, Mapping)
                   or row.get("kind") not in passive | {"quest_start"}
                   for row in candidates)):
        raise ValueError("Source step has ambiguous destinations or actions")
    quest_id = starts[0].get("quest_id")
    if (type(quest_id) is not int or quest_id <= 0
            or action.quest_id != quest_id
            or action.action_id != f"quest:{quest_id}:start"
            or action.kind != "start"
            or action.activates_quest is not True
            or action.requires_active_quest is not False):
        raise ValueError("Canonical quest start does not match source action")
    observed = step.get("source_coordinates_mentioned")
    location = action.location
    if (not isinstance(observed, list) or len(observed) != 1
            or not isinstance(observed[0], list) or len(observed[0]) != 2
            or any(type(v) is not int for v in observed[0])
            or type(location.map_id) is not int or location.map_id <= 0
            or type(location.x) is not int or type(location.y) is not int
            or -(2**31) in (location.x, location.y)
            or abs(location.x) > 10000 or abs(location.y) > 10000
            or observed[0] != [location.x, location.y]):
        raise ValueError("Canonical map coordinates do not corroborate source")
    # The route adapter may supply an action with a map ID but without a
    # resolved maps_information record. A positive map ID alone is not proof.
    if not isinstance(canonical_map_positions, Mapping):
        raise ValueError("Atlas map registry must be explicitly supplied")
    atlas_position = canonical_map_positions.get(location.map_id)
    if (not isinstance(atlas_position, tuple) or len(atlas_position) != 2
            or any(type(coord) is not int for coord in atlas_position)
            or -(2**31) in atlas_position
            or atlas_position != (location.x, location.y)):
        raise ValueError("Atlas map record does not corroborate quest start")


def signed_source_start_ids(
    steps: Iterable[Mapping[str, object]], *, strict: bool = True,
) -> tuple[int, ...]:
    """Extract only typed source quest-start IDs in one shared audit contract.

    Interactive previews can use strict=False to skip malformed suggestions,
    but both full CLI audits MUST use the strict default. No text inference.
    """
    unique: set[int] = set()
    for step in steps:
        if not isinstance(step, Mapping):
            raise ValueError("Malformed signed Ganymède step")
        actions = step.get("source_action_candidates")
        if not isinstance(actions, list):
            raise ValueError("Signed step lacks structured source actions")
        for row in actions:
            if not isinstance(row, Mapping):
                if strict:
                    raise ValueError("Malformed signed source action")
                continue
            if row.get("kind") != "quest_start":
                continue
            quest_id = row.get("quest_id")
            if type(quest_id) is not int or quest_id <= 0:
                if strict:
                    raise ValueError("Malformed signed quest start ID")
                continue
            unique.add(quest_id)
    return tuple(sorted(unique))


def _review_step_start(
    step: Mapping[str, object],
    starts: list[Mapping[str, object]],
    source_starts: Mapping[int, int],
    by_quest: Mapping[int, list[RouteAction]],
    canonical_map_positions: Mapping[int, tuple[int, int]],
) -> dict[str, object]:
    """Compare one source quest start with its single canonical Atlas start."""
    quest_id = starts[0].get("quest_id") if len(starts) == 1 else None
    action: RouteAction | None = None
    if len(starts) != 1:
        status, reason = "BLOCKED_SOURCE_AMBIGUOUS", "Multiple quest starts in source stage"
    elif type(quest_id) is not int or quest_id <= 0:
        status, reason = "BLOCKED_QUEST_ID", "Source quest start lacks positive integer ID"
    elif source_starts[quest_id] != 1:
        status, reason = "BLOCKED_SOURCE_REPEATED", "Quest start repeats across stages"
    elif not (matches := by_quest.get(quest_id, ())):
        status, reason = "BLOCKED_ATLAS_MISSING", "No canonical start for this quest ID"
    elif len(matches) != 1:
        status, reason = "BLOCKED_ATLAS_AMBIGUOUS", "Canonical quest has duplicate starts"
    else:
        action = matches[0]
        try:
            _validate_start_correspondence(step, action, canonical_map_positions)
        except ValueError as exc:
            status, reason = "BLOCKED_LOCATION_UNVERIFIED", str(exc)
        else:
            status = "CANDIDATE_REQUIRES_APPROVAL"
            reason = "Exact quest, single source action and Atlas map agree"
    return {
        "source_step_id": step["id"],
        "source_step_number": step["source_step_number"],
        "source_observed_coordinates": step["source_coordinates_mentioned"],
        "quest_id": quest_id,
        "canonical_action_id": action.action_id if action is not None else None,
        "canonical_map_id": action.location.map_id if action is not None else None,
        "status": status,
        "reason": reason,
    }


def review_signed_ganymede_start_candidates(
    guides_dir: Path,
    atlas_guide_id: str,
    actions: Iterable[RouteAction],
    canonical_map_positions: Mapping[int, tuple[int, int]],
    character_keys: Iterable[str],
) -> dict[str, object]:
    """Report exact map correspondences as candidates for manual review."""
    keys = tuple(require_character_key(key) for key in character_keys)
    if not keys or len(keys) != len(set(keys)):
        raise ValueError("Review requires unique explicit participants")
    if not isinstance(canonical_map_positions, Mapping):
        raise ValueError("Atlas map registry must be supplied independently")
    path = select_verified_replacement_path(
        Path(guides_dir), {"id": atlas_guide_id, "category": "dofus"},
        allow_source_manual=True,
    )
    if path is None:
        raise ValueError("No signed Ganymède source route available")
    payload = json.loads(path.read_text(encoding="utf-8"))
    manifest = json.loads((path.parent / "cutover_manifest.json").read_text(encoding="utf-8"))
    record = manifest.get("guides", {}).get(atlas_guide_id)
    sha = certified_payload_sha256(payload)
    if (not isinstance(record, dict)
            or record.get("status") != "TRUSTED_SOURCE_STEPS"
            or record.get("payload_sha256") != sha
            or payload.get("id") != atlas_guide_id):
        raise ValueError("Ganymède cutover signature mismatch")
    steps = payload["sections"][0]["steps"]
    if len(steps) != record["source_step_count"]:
        raise ValueError("Signed source stage count mismatch")

    by_quest: dict[int, list[RouteAction]] = defaultdict(list)
    for action in actions:
        if not isinstance(action, RouteAction):
            raise ValueError("Atlas review requires typed canonical RouteAction")
        if (type(action.quest_id) is int and action.quest_id > 0
                and action.kind == "start"
                and action.action_id == f"quest:{action.quest_id}:start"
                and action.activates_quest is True):
            by_quest[action.quest_id].append(action)
    source_starts: Counter[int] = Counter(
        row["quest_id"]
        for step in steps
        for row in step["source_action_candidates"]
        if isinstance(row, Mapping) and row.get("kind") == "quest_start"
        and type(row.get("quest_id")) is int
    )

    entries: list[dict[str, object]] = []
    for step in steps:
        starts = [
            row for row in step["source_action_candidates"]
            if isinstance(row, Mapping) and row.get("kind") == "quest_start"
        ]
        if not starts:
            continue
        entries.append(_review_step_start(
            step, starts, source_starts, by_quest, canonical_map_positions,
        ))
    return {
        "schema_version": 1,
        "status": "REVIEW_ONLY_NO_AUTOMATIC_TRAVEL",
        "atlas_guide_id": atlas_guide_id,
        "source_guide_id": payload["source_guide_id"],
        "source_payload_sha256": sha,
        "selected_character_keys": list(keys),
        "source_step_count": len(steps),
        "candidate_count": sum(
            row["status"] == "CANDIDATE_REQUIRES_APPROVAL" for row in entries
        ),
        "blocked_count": sum(
            row["status"] != "CANDIDATE_REQUIRES_APPROVAL" for row in entries
        ),
        "entries": entries,
        "verified_stage_travel": {},
        "ready_for_automatic_planning": False,
    }


__all__ = [
    "review_signed_ganymede_start_candidates",
    "signed_source_start_ids",
]
