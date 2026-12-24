"""Fail-closed selection of exactly one Ganymède Dofus route per existing guide.

Keep canonical certification distinct from source-trusted manual step completion;
never silently certify Doduda objectives or migrate historical progress.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

_MANIFEST = "cutover_manifest.json"
_ID = re.compile(r"^[a-z0-9_]+$")
_ALLOWED_ACTION_KINDS = frozenset({
    "quest_objective", "interaction", "travel", "combat",
    "dungeon", "collect", "craft", "prepare", "information",
})


def route_fingerprint(source_guide_id: int, step_ids: list[str]) -> str:
    return hashlib.sha256(json.dumps(
        {"source_guide_id": source_guide_id, "step_ids": step_ids},
        sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")).hexdigest()


def certified_payload_sha256(payload: dict) -> str:
    """Bind the cutover manifest to the full replacement payload."""
    encoded = json.dumps(
        payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _is_sha256(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _enabled_declaration(manifest: object, guide_id: str) -> dict | None:
    """Return the manifest entry of one enabled guide, with typed identities."""
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        return None
    declarations = manifest.get("guides")
    if not isinstance(declarations, dict):
        return None
    declaration = declarations.get(guide_id)
    if (not isinstance(declaration, dict)
            or declaration.get("enabled") is not True
            or declaration.get("status") not in {"CERTIFIED_FOR_CUTOVER", "TRUSTED_SOURCE_STEPS"}):
        return None
    return declaration


def _declared_identity_is_valid(declaration: dict) -> bool:
    source_id = declaration.get("source_guide_id")
    count = declaration.get("source_step_count")
    return (type(source_id) is int and source_id > 0
            and type(count) is int and count > 0
            and _is_sha256(declaration.get("fingerprint"))
            and _is_sha256(declaration.get("payload_sha256")))


def _payload_matches_declaration(payload: dict, guide_id: str, declaration: dict) -> bool:
    """The replacement claims exactly what the manifest signed."""
    count = declaration["source_step_count"]
    return not (payload.get("schema_version") != 1
                or payload.get("id") != guide_id
                or payload.get("category") != "dofus"
                or payload.get("source_guide_id") != declaration["source_guide_id"]
                or payload.get("route_origin") != "GANYMEDE_CONTINUOUS_STEP_ORDER"
                or payload.get("replacement_status") != declaration["status"]
                or payload.get("replacement_active") is not True
                or payload.get("completeness_status") != "complete"
                or payload.get("expected_source_step_count") != count
                or payload.get("playable_step_count") != count
                or payload.get("source_text_copied") is not False
                or payload.get("guide_progress_id_unchanged") is not True
                or payload.get("cutover_blockers") != [])


def _progress_claims_are_safe(payload: dict, status: str, *, from_trusted_root: bool) -> bool:
    """Neither level may claim progress it has not proven."""
    if status == "CERTIFIED_FOR_CUTOVER":
        return payload.get("legacy_manual_steps_migration_verified") is True
    return not (not from_trusted_root
                or payload.get("progress_migration_not_required") is not True
                or payload.get("legacy_manual_steps_migration_verified") is not False
                or payload.get("canonical_objectives_certified") is not False
                or payload.get("auto_completion_allowed") is not False
                or not isinstance(payload.get("source_link_snapshot"), str)
                or not payload["source_link_snapshot"].endswith("_observed_links.json"))


def _certified_actions_are_valid(step: dict) -> bool:
    """Canonical level: every action was verified by Atlas, with evidence."""
    if step.get("source_action_review_status") != "CERTIFIED_CANONICAL_ACTIONS":
        return False
    actions = step.get("verified_actions")
    if not isinstance(actions, list) or not actions:
        return False
    for action in actions:
        if (not isinstance(action, dict)
                or action.get("verified") is not True
                or action.get("kind") not in _ALLOWED_ACTION_KINDS
                or not isinstance(action.get("text"), str)
                or not action["text"].strip()
                or not isinstance(action.get("evidence"), list)
                or not action["evidence"]):
            return False
    return True


def _source_actions_are_valid(step: dict) -> bool:
    """Source level: labelled candidates only, and the step text is their list."""
    if (step.get("source_action_review_status") not in {
            "REVIEW_SOURCE_ACTION", "AUTO_EXTRACTED_NEEDS_REVIEW"}
            or step.get("verified_actions") != []):
        return False
    actions = step.get("source_action_candidates")
    if not isinstance(actions, list) or not actions:
        return False
    labels = []
    for action in actions:
        if not isinstance(action, dict) or not isinstance(action.get("kind"), str):
            return False
        label = action.get("label")
        if not isinstance(label, str) or not label.strip() or len(label) > 120:
            return False
        labels.append(" ".join(label.split()))
    return isinstance(step.get("content"), str) and step["content"] == "\n".join(labels)


def _validated_step_ids(payload: dict, declaration: dict) -> list[str] | None:
    """Return the stable IDs of the single section, or None on any mismatch."""
    source_id, status = declaration["source_guide_id"], declaration["status"]
    sections = payload.get("sections")
    if (not isinstance(sections, list) or len(sections) != 1
            or not isinstance(sections[0], dict)):
        return None
    steps = sections[0].get("steps")
    if not isinstance(steps, list) or len(steps) != declaration["source_step_count"]:
        return None
    certified = status == "CERTIFIED_FOR_CUTOVER"
    step_ids = []
    for number, step in enumerate(steps, 1):
        expected_id = f"ganymede_{source_id}_step_{number:04d}"
        if (not isinstance(step, dict)
                or step.get("id") != expected_id
                or step.get("source_guide_id") != source_id
                or step.get("source_step_number") != number
                or step.get("manual_completion_allowed") is not True
                or (not certified and step.get("auto_completion_allowed") is not False)
                or step.get("original_prose_imported") is not False):
            return None
        if not (_certified_actions_are_valid(step) if certified else _source_actions_are_valid(step)):
            return None
        step_ids.append(expected_id)
    return step_ids


def select_verified_replacement_path(
    guides_dir: Path,
    catalog_row: dict,
    *,
    allow_source_manual: bool = False,
) -> Path | None:
    """Select exactly one integrity-checked Dofus route, or keep the legacy file.

    Two explicit levels are supported: canonical actions verified by Atlas, or
    source-trusted Ganymede steps with *manual* progress only. The latter never
    claims canonical objective completion or migrates old per-step saves.
    """
    if not isinstance(catalog_row, dict) or catalog_row.get("category") != "dofus":
        return None
    guide_id = catalog_row.get("id")
    if not isinstance(guide_id, str) or _ID.fullmatch(guide_id) is None:
        return None

    drafts = Path(guides_dir) / "replacement_drafts"
    trusted = drafts / "cutovers"
    root = trusted if (trusted / _MANIFEST).is_file() else drafts
    manifest_path = root / _MANIFEST
    if not manifest_path.is_file():
        return None
    try:
        declaration = _enabled_declaration(
            json.loads(manifest_path.read_text(encoding="utf-8")), guide_id,
        )
        if declaration is None:
            return None
        # Source-hint routes have no canonical quest/objective connections yet.
        # Until the guide UI explicitly supports them, keep the legacy runtime
        # route and all existing quest navigation/progression contracts.
        if declaration["status"] == "TRUSTED_SOURCE_STEPS" and allow_source_manual is not True:
            return None
        if not _declared_identity_is_valid(declaration):
            return None
        path = root / f"{guide_id}.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        if (not isinstance(payload, dict)
                or certified_payload_sha256(payload) != declaration["payload_sha256"]
                or not _payload_matches_declaration(payload, guide_id, declaration)
                or not _progress_claims_are_safe(
                    payload, declaration["status"], from_trusted_root=root == trusted)):
            return None
        step_ids = _validated_step_ids(payload, declaration)
        if (step_ids is None
                or route_fingerprint(declaration["source_guide_id"], step_ids)
                != declaration["fingerprint"]):
            return None
        return path
    except (OSError, ValueError, TypeError, KeyError):
        return None
