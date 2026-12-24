"""Flatten the Atlas manual route: one resolved file per canonical content.

Each file the manifest names (chapters, conditional and transversal routes,
temporal registry, Ocre and success registries) is resolved through the app's
own loaders and written once, unversioned, marked ``"resolved": true``. Before
anything is written, every flattened file is reloaded through the same loaders
from a scratch copy and compared, field by field, with the stacked result; any
difference stops the run with nothing written. ``--write`` then rewrites the
manifest, writes the lock of the flattened files and removes every other file.

Exit codes: 0 done (or nothing to do), 1 a flattened file would differ,
2 invalid input.
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

from app.modules.encyclopedia.services import guide_ultime_manual_route as route
from app.modules.encyclopedia.services.guide_ultime_temporal_registry import load_temporal_registry
from tools import audit_guide_ultime_canonical_lock as canonical_lock
from tools.ganymede_guides.extract import dump_compact

TOOL_SPEC = {
    "schema_version": 1,
    "id": "guide_base_manual_flatten",
    "role": "Flatten the stacked Atlas manual route into one resolved file per content",
    "capabilities": ["guide_data", "data_migration"],
    "modes": ["check", "write"],
    "cost_hint": "cheap",
    "side_effects": "repo_mutation_explicit",
    "structured_output": True,
    "canonical": False,
    "recommended_tests": ["tests.test_guide_manual_flatten"],
    "target_scopes": ["data/routes/guide_ultime_manual/"],
}

MANUAL = Path(__file__).resolve().parents[2] / "data/routes/guide_ultime_manual"
MANIFEST = "manifest_v1.json"
LOCK = canonical_lock.LOCK.name
PROVENANCE = ("_resolved_from", "_stage_imports_resolved")
COMPOSITION = ("base_file", "supersedes", "stage_patches", "stage_removals", "stage_imports",
               "insertions", "stage_order", "entry_patches", "entry_insertions")
SINGLE_KEYS = ("temporal_registry", "ocre_capture_registry", "ocre_final_route", "success_contracts")
# Read by tools outside the manifest: validate_guide_ultime_manual_bundle and
# audit_guide_ultime_manual_final_coverage.
EXTRA_FILES = ("dofus_argente_coverage_v1.json", "success_contracts_pandala_v1.json")
# Older names of a route now held whole by one flattened file.
FAMILY_ALIASES = {
    **{f"bonta_1_{rank}": "bonta_1_100" for rank in (20, 22, 40, 50, 60, 70, 80, 90)},
    "ocre_completion_route": "ocre_final_route",
}
MAX_LINES = 1000
VERSIONED = re.compile(r"\b([a-z0-9_]+?)_v\d+(\.json)?\b")


# Keys whose files the app reads through ``load_manual_chapter``.
CHAPTER_KEYS = {"chapters", "conditional_routes:bonta_order"}


class FlattenError(ValueError):
    """A flattened file would not reload to the same content."""


def flat_name(filename: str) -> str:
    return re.sub(r"_v\d+\.json$", ".json", filename)


def canonical_files(manifest: dict[str, Any]) -> list[tuple[str, str]]:
    """(manifest key, file) for every file the manifest designates."""
    canonical = manifest["canonical"]
    rows = [("chapters", c["file"]) for c in canonical["chapters"]]
    rows += [("conditional_routes:bonta_order" if str(c.get("id", "")).startswith("bonta_order_rank")
              else "conditional_routes", c["file"]) for c in canonical.get("conditional_routes", [])]
    rows += [("transversal_routes", f if isinstance(f, str) else f["file"])
             for f in canonical.get("transversal_routes", [])]
    rows += [(key, canonical[key]) for key in SINGLE_KEYS if canonical.get(key)]
    storage = manifest.get("storage") or {}
    rows += [("extra", f) for f in storage.get("tool_data", EXTRA_FILES)]
    return rows


def renamer(names: set[str], flats: set[str]):
    """Rewrite a value that names a version of a flattened route to its flat name.

    Only whole values are rewritten (dependencies, hooks, route files). Prose
    keeps its wording: the app derives line ids from it, and those ids key the
    player's saved progress.
    """
    def family_of(stem: str) -> str | None:
        family = FAMILY_ALIASES.get(stem, stem)
        return family if f"{family}.json" in flats else None

    def token(match: re.Match[str]) -> str:
        stem, ext = match.group(1), match.group(2) or ""
        if f"{match.group(0).removesuffix('.json')}.json" not in names:
            return match.group(0)
        family = family_of(stem)
        return f"{family}{ext}" if family else match.group(0)

    def rename(value: Any) -> Any:
        if isinstance(value, dict):
            return {k: rename(v) for k, v in value.items()}
        if isinstance(value, list):
            return [rename(v) for v in value]
        if isinstance(value, str) and VERSIONED.fullmatch(value):
            return VERSIONED.sub(token, value)
        return value

    return rename


def load(directory: Path, key: str, filename: str) -> dict[str, Any]:
    """Resolve one file through the loader the app uses for its manifest key."""
    path = directory / filename
    if key == "temporal_registry":
        return load_temporal_registry(path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    if key in CHAPTER_KEYS or "base_file" in payload or "stages" in payload:
        return route.load_manual_chapter(path)
    return payload


def flatten(resolved: dict[str, Any]) -> dict[str, Any]:
    flat = {k: copy.deepcopy(v) for k, v in resolved.items() if k not in PROVENANCE + COMPOSITION}
    return {"resolved": True, **flat}


def comparable(payload: dict[str, Any]) -> str:
    keep = {k: v for k, v in payload.items() if k not in PROVENANCE + COMPOSITION + ("resolved",)}
    return json.dumps(keep, ensure_ascii=False, sort_keys=True)


def build(directory: Path) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """New manifest and flattened files, verified by reloading a scratch copy."""
    manifest = json.loads((directory / MANIFEST).read_text(encoding="utf-8"))
    designated = canonical_files(manifest)
    names = {p.name for p in directory.glob("*.json")}
    rename = renamer(names, {flat_name(f) for _, f in designated})
    flats: dict[str, dict[str, Any]] = {}
    expected: dict[str, str] = {}
    for key, filename in designated:
        resolved = rename(load(directory, key, filename))
        name = flat_name(filename)
        if name in flats and comparable(flats[name]) != comparable(resolved):
            raise FlattenError(f"two designated files flatten to {name}")
        flats[name] = flatten(resolved)
        expected[name] = comparable(resolved)
    new_manifest = rename(rewrite_manifest(manifest))
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        for name, payload in flats.items():
            (scratch / name).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        route.clear_manual_route_cache()
        for key, filename in canonical_files(new_manifest):
            if comparable(load(scratch, key, filename)) != expected[filename]:
                raise FlattenError(f"{filename} reloads differently once flattened")
    route.clear_manual_route_cache()
    return new_manifest, flats


def rewrite_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(manifest)
    canonical = result["canonical"]
    for row in [*canonical["chapters"], *canonical.get("conditional_routes", [])]:
        row["file"] = flat_name(row["file"])
    canonical["transversal_routes"] = [
        flat_name(f) if isinstance(f, str) else {**f, "file": flat_name(f["file"])}
        for f in canonical.get("transversal_routes", [])]
    for key in SINGLE_KEYS:
        if canonical.get(key):
            canonical[key] = flat_name(canonical[key])
    result["storage"] = {
        "layout": "resolved_flat",
        "lock": LOCK,
        "tool_data": [flat_name(f) for f in EXTRA_FILES],
        "history": "Stacked versions were flattened in Guides 2026 lot 3b; their history is in git.",
    }
    result.pop("superseded", None)
    return result


def dump(payload: dict[str, Any]) -> str:
    """Indented JSON, or one line per entry of the largest list past MAX_LINES."""
    pretty = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    lists = [k for k, v in payload.items() if isinstance(v, list) and v]
    if pretty.count("\n") <= MAX_LINES or not lists:
        return pretty
    return dump_compact(payload, max(lists, key=lambda k: len(json.dumps(payload[k]))))


def run(args: argparse.Namespace) -> int:
    directory: Path = args.manual_dir
    manifest = json.loads((directory / MANIFEST).read_text(encoding="utf-8"))
    if manifest.get("storage", {}).get("layout") == "resolved_flat":
        print(json.dumps({"status": "already_flat"}))
        return 0
    try:
        new_manifest, flats = build(directory)
    except FlattenError as error:
        print(json.dumps({"status": "FAIL", "reason": str(error)}, ensure_ascii=False))
        return 1
    texts = {name: dump(payload) for name, payload in flats.items()}
    removed = sorted(p.name for p in directory.glob("*.json") if p.name not in texts and p.name != MANIFEST)
    summary = {"status": "PASS", "flattened": sorted(texts), "removed": len(removed),
               "stages": sum(len(p.get("stages", [])) for k, p in flats.items()
                             if k in {flat_name(c["file"]) for c in manifest["canonical"]["chapters"]})}
    if args.write:
        staging = Path(tempfile.mkdtemp(dir=directory.parent))
        try:
            for name, text in texts.items():
                (staging / name).write_text(text, encoding="utf-8")
            for name in removed:
                (directory / name).unlink()
            for name in texts:
                shutil.move(str(staging / name), str(directory / name))
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        (directory / MANIFEST).write_text(dump(new_manifest), encoding="utf-8")
        route.clear_manual_route_cache()
        if directory.resolve() == canonical_lock.BASE.resolve():
            (directory / LOCK).write_text(dump(canonical_lock.build_lock()), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--manual-dir", type=Path, default=MANUAL)
    parser.add_argument("--write", action="store_true", help="flatten in place")
    return run(parser.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
