"""Per-guide and global completeness report of the Ganymède extraction."""
from __future__ import annotations

from typing import Any

from collections import defaultdict

REPORT_FORMAT = "atlas.ganymede_completeness/v1"
_SUMMED = ("source_steps", "extracted_steps", "steps_without_action", "actions",
           "checklist_actions", "item_or_monster_refs_without_quantity",
           "actions_without_id", "npc_ids_absent", "npc_named_by_source", "unreadable_refs",
           "images", "steps_with_images", "images_without_action")


def guide_row(guide_id: int, doc: dict[str, Any] | None, listed: int | None,
              deterministic: bool | None, reason: str | None = None) -> dict[str, Any]:
    if doc is None:
        return {"guide_id": guide_id, "status": "NOT_EXTRACTED", "reason": reason,
                "index_listed_steps": listed}
    cov = doc["coverage"]
    gaps = []
    if cov["missing_steps"]:
        gaps.append("missing_steps")
    if cov["index_delta"]:
        gaps.append("source_step_count_differs_from_index")
    if cov["source_order_gaps"] and cov["index_delta"] != 0:
        # Holes with the listed count met are steps deleted at the source.
        gaps.append("source_order_gaps")
    if deterministic is False:
        gaps.append("non_deterministic")
    return {"guide_id": guide_id, "status": "COMPLETE" if not gaps else "GAPS", "gaps": gaps,
            "deterministic": deterministic, **{k: v for k, v in cov.items()}}


def _merge(target: dict[str, int], source: dict[str, int]) -> None:
    for key, value in source.items():
        target[key] = target.get(key, 0) + value


def global_report(rows: list[dict[str, Any]], crosswalk: dict[int, list[int]],
                  index_count: int) -> dict[str, Any]:
    extracted = [r for r in rows if r["status"] != "NOT_EXTRACTED"]
    totals: dict[str, int] = {k: sum(int(r[k]) for r in extracted) for k in _SUMMED}
    by_type: dict[str, int] = {}
    by_kind: dict[str, int] = {}
    by_resolution: dict[str, int] = {}
    without_id: dict[str, int] = {}
    for r in extracted:
        _merge(by_type, r["actions_by_type"])
        _merge(by_kind, r["refs_by_kind"])
        _merge(by_resolution, r["quest_context_by_resolution"])
        _merge(without_id, r["actions_without_id_by_type"])
    gaps: dict[str, list[int]] = defaultdict(list)
    for r in rows:
        if r["status"] == "NOT_EXTRACTED":
            gaps[f"not_extracted:{r.get('reason')}"].append(r["guide_id"])
        for gap in r.get("gaps", []):
            gaps[gap].append(r["guide_id"])
    return {
        "schema_version": 1,
        "format": REPORT_FORMAT,
        "editorial_text_stored": False,
        "summary": {
            "index_guides": index_count,
            "selected_guides": len(rows),
            "extracted_guides": len(extracted),
            "complete_guides": sum(1 for r in rows if r["status"] == "COMPLETE"),
            "index_listed_steps": sum(int(r["index_listed_steps"] or 0) for r in extracted),
            **totals,
            "actions_by_type": dict(sorted(by_type.items())),
            "refs_by_kind": dict(sorted(by_kind.items())),
            "quest_context_by_resolution": dict(sorted(by_resolution.items())),
            "actions_without_id_by_type": dict(sorted(without_id.items())),
            "crosswalk_ganymede_quests": len(crosswalk),
            "crosswalk_ambiguous_quests": sorted(g for g, ids in crosswalk.items() if len(ids) > 1),
            "all_deterministic": all(r.get("deterministic") is True for r in extracted),
        },
        "gaps": {k: sorted(v) for k, v in sorted(gaps.items())},
        "guides": sorted(rows, key=lambda r: r["guide_id"]),
    }
