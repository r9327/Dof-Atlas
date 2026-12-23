"""Rebuildable caches of the composed manual route: in-process bundle and disk sidecar."""
from __future__ import annotations

import copy
import json
import os
import weakref
import zlib
from pathlib import Path
from threading import RLock
from typing import Any
from uuid import uuid4

from app.modules.encyclopedia.services.guide_ultime_manual_route import _manual_tree_signature


ROOT = Path(__file__).resolve().parents[4]
MANUAL_DIR = ROOT / "data" / "routes" / "guide_ultime_manual"
MANIFEST_PATH = MANUAL_DIR / "manifest_v1.json"
MANUAL_RUNTIME_COMPACT_CACHE = (
    ROOT / ".cache" / "dofus_atlas" / "guide_ultime_manual_runtime_v1.json"
)
_MANUAL_RUNTIME_COMPACT_SCHEMA = 1
_MANUAL_BUNDLE_LOCK = RLock()
_MANUAL_BUNDLE_CACHE: dict[tuple[object, ...], dict[str, Any]] = {}
_MAX_MANUAL_BUNDLE_CACHE_ENTRIES = 4


def _manual_bundle_catalog_signature(service: Any) -> tuple[object, ...]:
    provider = getattr(service, "quest_provider", None)
    getter = getattr(provider, "get_catalog", None)
    if callable(getter):
        try:
            catalog = getter()
            catalog_ref = weakref.ref(catalog)
            hash(catalog_ref)
        except Exception:
            catalog_ref = None
        if catalog_ref is not None:
            # A global cache key must not own a heavy Quest catalogue after Home.
            return ("catalog", catalog_ref)
    mapping = getattr(service, "_quest_name_to_id", {})
    if isinstance(mapping, dict):
        return (
            "quest-map",
            tuple(sorted((str(name), int(quest_id)) for name, quest_id in mapping.items())),
        )
    return ("provider", id(provider))


def _manual_bundle_cache_key(service: Any) -> tuple[object, ...]:
    manual_dir = Path(getattr(service, "manual_dir")).resolve()
    route = getattr(service, "route", None)
    branches = route.get("conditional_branches") if isinstance(route, dict) else None
    if isinstance(branches, dict) and branches:
        try:
            branch_signature = json.dumps(branches, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        except TypeError:
            branch_signature = repr(branches)
    else:
        branch_signature = ""
    return (
        str(manual_dir),
        _manual_tree_signature(manual_dir),
        _manual_bundle_catalog_signature(service),
        branch_signature,
    )


def _manual_bundle_snapshot(service: Any) -> dict[str, Any]:
    return {
        "route": copy.deepcopy(service.route),
        "manual_audit_data": copy.deepcopy(service.manual_audit_data),
        "manual_preview_active": bool(service.manual_preview_active),
        "manual_preview_chapters": tuple(service.manual_preview_chapters),
        "manual_manifest_active": bool(service.manual_manifest_active),
        "manual_chapters": tuple(service.manual_chapters),
        "common_quest_ids": tuple(service._common_quest_ids),
        "full_success_ids": tuple(service._full_success_ids),
    }


def _restore_manual_bundle(service: Any, bundle: dict[str, Any]) -> None:
    service.route = copy.deepcopy(bundle["route"])
    service.cards = service.route.get("steps", [])
    service.manual_audit_data = copy.deepcopy(bundle["manual_audit_data"])
    service.manual_preview_active = bool(bundle["manual_preview_active"])
    service.manual_preview_chapters = tuple(bundle["manual_preview_chapters"])
    service.manual_manifest_active = bool(bundle["manual_manifest_active"])
    service.manual_chapters = tuple(bundle["manual_chapters"])
    service._common_quest_ids = tuple(bundle["common_quest_ids"])
    service._full_success_ids = tuple(bundle["full_success_ids"])
    service.manual_preview_error = ""


def clear_manual_bundle_cache() -> None:
    with _MANUAL_BUNDLE_LOCK:
        _MANUAL_BUNDLE_CACHE.clear()

def _manual_runtime_quest_signature(service: Any) -> int:
    mapping = getattr(service, "_quest_name_to_id", {})
    if not isinstance(mapping, dict):
        return 0
    payload = json.dumps(
        sorted((str(name), int(quest_id)) for name, quest_id in mapping.items()),
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return int(zlib.crc32(payload) & 0xFFFFFFFF)


def _manual_runtime_json_encode(value: Any) -> Any:
    if isinstance(value, (bytes, bytearray)):
        return {"__atlas_bytes_hex__": bytes(value).hex()}
    if isinstance(value, dict):
        return {
            str(key): _manual_runtime_json_encode(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_manual_runtime_json_encode(item) for item in value]
    return value


def _manual_runtime_json_default(value: Any) -> Any:
    """Encode only non-JSON byte payloads; avoid cloning the entire route.

    The previous writer recursively copied hundreds of nested cards and
    generated a second expanded hex tree alongside the original compact
    route before serializing it. json.dumps can handle native dict/list/tuple
    nodes directly and invokes this callback only for byte payloads.
    """
    if isinstance(value, (bytes, bytearray)):
        return {"__atlas_bytes_hex__": bytes(value).hex()}
    raise TypeError(f"Unsupported manual cache value: {type(value).__name__}")


def _manual_runtime_json_decode(value: Any) -> Any:
    if isinstance(value, dict):
        if set(value) == {"__atlas_bytes_hex__"}:
            raw = value.get("__atlas_bytes_hex__")
            if isinstance(raw, str):
                try:
                    return bytes.fromhex(raw)
                except ValueError:
                    return b""
        return {
            str(key): _manual_runtime_json_decode(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_manual_runtime_json_decode(item) for item in value]
    return value


def _manual_runtime_source_signature(service: Any, cache_path: Path) -> list[list[object]]:
    """Fingerprint authored JSON only, never the generated runtime cache itself."""

    manual_dir = Path(service.manual_dir).resolve()
    cache_path = Path(cache_path).resolve()
    rows = _manual_tree_signature(manual_dir)
    if cache_path.parent == manual_dir:
        rows = tuple(row for row in rows if row[0] != cache_path.name)
    return [list(row) for row in rows]


def write_manual_runtime_compact_cache(
    service: Any,
    path: Path = MANUAL_RUNTIME_COMPACT_CACHE,
) -> int:
    """Persist the already-composed compact manual route outside Atlas' heap."""

    cards = list(getattr(service, "cards", ()) or ())
    if not cards:
        raise RuntimeError("Route manuelle compacte vide")
    route = dict(getattr(service, "route", {}) or {})
    route.pop("steps", None)
    payload = {
        "schema_version": _MANUAL_RUNTIME_COMPACT_SCHEMA,
        "source_signature": _manual_runtime_source_signature(service, path),
        "quest_signature": _manual_runtime_quest_signature(service),
        # Keep original route nodes and compact sheet bytes until the JSON
        # encoder visits them; avoid retaining a second expanded Python tree.
        "route": route,
        "cards": cards,
        "manual_audit_data": getattr(service, "manual_audit_data", {}) or {},
        "manual_preview_active": bool(
            getattr(service, "manual_preview_active", False)
        ),
        "manual_preview_chapters": list(
            getattr(service, "manual_preview_chapters", ()) or ()
        ),
        "manual_manifest_active": bool(
            getattr(service, "manual_manifest_active", False)
        ),
        "manual_chapters": list(
            getattr(service, "manual_chapters", ()) or ()
        ),
        "common_quest_ids": [
            int(value)
            for value in getattr(service, "_common_quest_ids", ()) or ()
        ],
        "full_success_ids": [
            int(value)
            for value in getattr(service, "_full_success_ids", ()) or ()
        ],
    }
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # All Atlas instances can rebuild this shared source cache concurrently.
    # Never reuse a fixed .tmp path: keep publish atomic and writers isolated.
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{uuid4().hex}.tmp")
    try:
        # Encode directly to the temporary file: json.dumps + write_text
        # used to retain a second complete copy of 267 manual cards in RAM.
        with temporary.open("w", encoding="utf-8", newline="") as stream:
            json.dump(
                payload, stream,
                ensure_ascii=False,
                separators=(",", ":"),
                default=_manual_runtime_json_default,
            )
        temporary.replace(path)
    finally:
        # Keep the last complete generation after a failed write, and avoid
        # accumulating large abandoned Guide sidecars across Windows restarts.
        temporary.unlink(missing_ok=True)
    return len(cards)


def restore_manual_runtime_compact_cache(
    service: Any,
    path: Path = MANUAL_RUNTIME_COMPACT_CACHE,
) -> bool:
    """Restore one verified compact manual route without composing chapters."""

    path = Path(path)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return False
    if not isinstance(payload, dict):
        return False
    if type(payload.get("schema_version")) is not int or payload["schema_version"] != _MANUAL_RUNTIME_COMPACT_SCHEMA:
        return False
    expected_source = _manual_runtime_source_signature(service, path)
    if payload.get("source_signature") != expected_source:
        return False
    if type(payload.get("quest_signature")) is not int or payload["quest_signature"] != _manual_runtime_quest_signature(service):
        return False

    decoded_cards = _manual_runtime_json_decode(payload.get("cards"))
    decoded_route = _manual_runtime_json_decode(payload.get("route"))
    decoded_audit = _manual_runtime_json_decode(payload.get("manual_audit_data"))
    if not isinstance(decoded_cards, list) or not decoded_cards:
        return False
    if not all(isinstance(card, dict) for card in decoded_cards):
        return False
    if not isinstance(decoded_route, dict) or not isinstance(decoded_audit, dict):
        return False

    decoded_route["steps"] = decoded_cards
    service.route = decoded_route
    service.cards = decoded_cards
    service.manual_audit_data = decoded_audit
    service.manual_preview_active = bool(payload.get("manual_preview_active"))
    service.manual_preview_chapters = tuple(
        str(value) for value in payload.get("manual_preview_chapters", []) or []
    )
    service.manual_manifest_active = bool(payload.get("manual_manifest_active"))
    service.manual_chapters = tuple(
        str(value) for value in payload.get("manual_chapters", []) or []
    )
    service._common_quest_ids = tuple(
        int(value) for value in payload.get("common_quest_ids", []) or []
    )
    service._full_success_ids = tuple(
        int(value) for value in payload.get("full_success_ids", []) or []
    )
    service.manual_preview_error = ""
    return True
