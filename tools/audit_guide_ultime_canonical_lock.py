"""Check the lock of the flattened Guide Ultime manual route.

Since Guides 2026 lot 3b the manual route holds one resolved file per content
(``tools.guide_base.manual_flatten``). The lock pins each of those files by a
SHA-256 of its text (line endings normalised, so a Windows checkout hashes the
same), the stage count of every chapter, and the route total. It also refuses
any file in the folder that the manifest does not designate, so stacked
versions cannot come back unnoticed.

``--write`` rewrites the lock from the current files; review the diff before
committing it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from app.modules.encyclopedia.services.guide_ultime_manual_route import load_manual_chapter

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data" / "routes" / "guide_ultime_manual"
MANIFEST = BASE / "manifest_v1.json"
LOCK = BASE / "canonical_lock.json"
MANIFEST_SUPPORT_KEYS = ("temporal_registry", "ocre_capture_registry", "ocre_final_route", "success_contracts")
EXPECTED_LOCK_SCHEMA_VERSION = 5
EXPECTED_LOCK_ID = "guide_ultime_manual_resolved_flat"
EXPECTED_STAGE_COUNT = 267


def _load(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Objet JSON attendu: {path}")
    return payload


def fingerprint(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def designated(manifest: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Chapters and supporting files the manifest designates, in manifest order."""
    raw = manifest.get("canonical")
    canonical: dict[str, Any] = raw if isinstance(raw, dict) else {}
    rows = sorted((r for r in canonical.get("chapters", []) or [] if isinstance(r, dict)),
                  key=lambda r: int(r.get("order") or 0))
    chapters = [{"order": int(r.get("order") or 0), "id": str(r.get("id") or ""),
                 "file": str(r.get("file") or ""), "stage_count": r.get("stage_count")} for r in rows]
    supports: list[dict[str, Any]] = []
    for row in canonical.get("conditional_routes", []) or []:
        if isinstance(row, dict):
            supports.append({"id": str(row.get("id") or ""), "manifest_section": "conditional_routes",
                             "file": str(row.get("file") or "")})
    for row in canonical.get("transversal_routes", []) or []:
        name = row if isinstance(row, str) else str((row or {}).get("file") or "")
        supports.append({"id": name.removesuffix(".json"), "manifest_section": "transversal_routes", "file": name})
    for key in MANIFEST_SUPPORT_KEYS:
        if canonical.get(key):
            supports.append({"id": key, "manifest_section": key, "file": str(canonical[key])})
    raw = manifest.get("storage")
    storage: dict[str, Any] = raw if isinstance(raw, dict) else {}
    for name in storage.get("tool_data", []) or []:
        supports.append({"id": str(name).removesuffix(".json"), "manifest_section": "storage.tool_data",
                         "file": str(name)})
    return chapters, supports


def build_lock() -> dict[str, Any]:
    chapters, supports = designated(_load(MANIFEST))
    for row in chapters:
        row["stage_count"] = len(load_manual_chapter(BASE / row["file"]).get("stages", []) or [])
    for row in [*chapters, *supports]:
        row["sha256"] = fingerprint(BASE / row["file"])
    return {
        "schema_version": EXPECTED_LOCK_SCHEMA_VERSION,
        "lock_id": EXPECTED_LOCK_ID,
        "manifest": MANIFEST.name,
        "locked_stage_count": sum(int(row["stage_count"]) for row in chapters),
        "policy": [
            "Chaque fichier est la version résolue de son contenu (resolved: true); aucune version empilée.",
            "Toute modification d'un fichier verrouillé change son empreinte: réécrire le verrou avec --write et relire le diff.",
            "L'historique des versions empilées est dans git, avant l'aplatissement du lot 3b des Guides 2026.",
        ],
        "chapters": chapters,
        "supporting_routes": supports,
    }


def audit() -> dict[str, Any]:
    errors: list[dict[str, Any]] = []
    manifest = _load(MANIFEST)
    lock = _load(LOCK) if LOCK.is_file() else {}
    if not lock:
        errors.append({"code": "lock_missing", "file": LOCK.name})
    if lock.get("schema_version") != EXPECTED_LOCK_SCHEMA_VERSION:
        errors.append({"code": "lock_schema_drift", "expected": EXPECTED_LOCK_SCHEMA_VERSION,
                       "actual": lock.get("schema_version")})
    if lock.get("lock_id") != EXPECTED_LOCK_ID:
        errors.append({"code": "lock_id_drift", "expected": EXPECTED_LOCK_ID, "actual": lock.get("lock_id")})

    chapters, supports = designated(manifest)
    locked_chapters = [r for r in lock.get("chapters", []) or [] if isinstance(r, dict)]
    locked_supports = [r for r in lock.get("supporting_routes", []) or [] if isinstance(r, dict)]
    key = lambda r: (r.get("id"), r.get("file"))  # noqa: E731
    if [key(r) for r in chapters] != [key(r) for r in locked_chapters]:
        errors.append({"code": "lock_chapters_differ_from_manifest",
                       "manifest": [key(r) for r in chapters], "lock": [key(r) for r in locked_chapters]})
    if sorted(map(key, supports)) != sorted(map(key, locked_supports)):
        errors.append({"code": "lock_supports_differ_from_manifest",
                       "manifest": sorted(map(key, supports)), "lock": sorted(map(key, locked_supports))})

    total = 0
    rows: list[dict[str, Any]] = []
    for row in [*locked_chapters, *locked_supports]:
        path = BASE / str(row.get("file") or "")
        entry: dict[str, Any] = {"id": row.get("id"), "file": path.name, "exists": path.is_file()}
        rows.append(entry)
        if not path.is_file():
            errors.append({"code": "locked_file_missing", "file": path.name})
            continue
        if _load(path).get("resolved") is not True:
            errors.append({"code": "locked_file_not_resolved", "file": path.name})
        entry["sha256"] = fingerprint(path)
        if entry["sha256"] != row.get("sha256"):
            errors.append({"code": "locked_file_drift", "file": path.name,
                           "expected": row.get("sha256"), "actual": entry["sha256"]})
        if row in locked_chapters:
            count = len(load_manual_chapter(path).get("stages", []) or [])
            entry["stage_count"] = count
            total += count
            declared = {r["id"]: r.get("stage_count") for r in chapters}.get(row.get("id"))
            if count != row.get("stage_count") or (declared is not None and count != declared):
                errors.append({"code": "stage_count_drift", "chapter": row.get("id"), "resolved": count,
                               "lock": row.get("stage_count"), "manifest": declared})

    if total != lock.get("locked_stage_count") or total != EXPECTED_STAGE_COUNT:
        errors.append({"code": "route_stage_total_drift", "resolved": total,
                       "lock": lock.get("locked_stage_count"), "expected": EXPECTED_STAGE_COUNT})

    allowed = {MANIFEST.name, LOCK.name} | {str(r.get("file")) for r in [*chapters, *supports]}
    stray = sorted(p.name for p in BASE.glob("*.json") if p.name not in allowed)
    if stray:
        errors.append({"code": "undesignated_files", "files": stray})

    return {
        "lock_id": lock.get("lock_id"),
        "status": "PASS" if not errors else "FAIL",
        "chapter_count": len(locked_chapters),
        "supporting_route_count": len(locked_supports),
        "locked_stage_count": lock.get("locked_stage_count"),
        "resolved_stage_count": total,
        "files": rows,
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Vérifie le verrou de la route manuelle aplatie du Guide Ultime.")
    parser.add_argument("--strict", action="store_true", help="Retourne 1 si le verrou a dérivé.")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--write", action="store_true", help="Réécrit le verrou depuis les fichiers actuels.")
    args = parser.parse_args()
    if args.write:
        LOCK.write_text(json.dumps(build_lock(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = audit()
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    print(rendered)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    return 1 if args.strict and report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
