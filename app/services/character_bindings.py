from __future__ import annotations

from pathlib import Path
from threading import RLock

from app.core.character_identity import is_verified_character_binding
from app.core.json_store import (
    InvalidPersistentJsonError,
    read_json_validated,
    write_json_atomic,
)
from app.core.text import normalize_key

_BINDING_LOCK = RLock()


def binding_schema_error(payload: object) -> str | None:
    if not isinstance(payload, dict):
        return "la racine doit être un objet"
    for group_name in ("characters", "legacy_slots", "slots"):
        if group_name not in payload:
            continue
        rows = payload[group_name]
        if not isinstance(rows, dict):
            return f"{group_name} doit être un objet"
        for raw_key, row in rows.items():
            if not str(raw_key).isdigit():
                return f"{group_name} contient une clé non numérique: {raw_key!r}"
            if not isinstance(row, dict):
                return f"{group_name}[{raw_key!r}] doit être un objet"
    return None


def read_binding_payload(path: Path) -> dict:
    payload = read_json_validated(Path(path), {}, binding_schema_error)
    return dict(payload)


def merge_verified_binding_classes(
    binding_path: Path,
    class_candidates: dict[str, set[str]],
    valid_class_keys: set[str],
) -> bool:
    """Persist only unambiguous class metadata on already verified identities.

    This never creates a character identity. It only enriches rows that were
    previously learned through the fail-closed network resolver, and it uses
    the same lock/atomic replace path as identity updates so class preservation
    cannot clobber a concurrent network binding refresh.
    """

    path = Path(binding_path)
    valid = {
        str(value or "").strip().casefold()
        for value in valid_class_keys
        if str(value or "").strip()
    }
    normalized_candidates: dict[str, set[str]] = {}
    for raw_name, raw_classes in class_candidates.items():
        name_key = normalize_key(raw_name)
        if not name_key:
            continue
        classes = {
            str(class_key or "").strip().casefold()
            for class_key in raw_classes
            if str(class_key or "").strip().casefold() in valid
        }
        if classes:
            normalized_candidates.setdefault(name_key, set()).update(classes)

    with _BINDING_LOCK:
        try:
            payload = read_binding_payload(path)
        except InvalidPersistentJsonError:
            return False
        row_groups = [
            rows
            for key in ("characters", "legacy_slots", "slots")
            if isinstance((rows := payload.get(key)), dict)
        ]
        if not row_groups:
            return False

        verified_name_counts: dict[str, int] = {}
        for rows in row_groups:
            for row in rows.values():
                if not is_verified_character_binding(row):
                    continue
                name_key = normalize_key(row.get("name"))
                if name_key:
                    verified_name_counts[name_key] = verified_name_counts.get(name_key, 0) + 1

        changed = False
        for rows in row_groups:
            for raw_key, row in list(rows.items()):
                if not is_verified_character_binding(row):
                    continue
                name_key = normalize_key(row.get("name"))
                if not name_key or verified_name_counts.get(name_key) != 1:
                    continue

                candidates = set(normalized_candidates.get(name_key, set()))
                existing_raw = str(row.get("class_key") or "").strip().casefold()
                if existing_raw in valid:
                    candidates.add(existing_raw)

                if len(candidates) == 1:
                    resolved = next(iter(candidates))
                    if existing_raw == resolved and row.get("class_key") == resolved:
                        continue
                    updated = dict(row)
                    updated["class_key"] = resolved
                    rows[str(raw_key)] = updated
                    changed = True
                elif row.get("class_key") and (existing_raw not in valid or len(candidates) > 1):
                    updated = dict(row)
                    updated.pop("class_key", None)
                    rows[str(raw_key)] = updated
                    changed = True

        if not changed:
            return False

        write_json_atomic(path, payload)
        return True
