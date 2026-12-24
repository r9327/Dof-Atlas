"""Read the flat files of the manual Guide Ultime route (one resolved file per content)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# Keys of the former stacked versions: such a file is not playable as it stands.
_STACK_KEYS = frozenset({
    "base_file", "stage_patches", "stage_removals", "stage_imports", "insertions",
    "stage_order", "entry_patches", "entry_insertions",
})


def _manual_tree_signature(directory: Path) -> tuple[tuple[str, int, int], ...]:
    rows: list[tuple[str, int, int]] = []
    try:
        files = sorted(Path(directory).glob("*.json"), key=lambda path: path.name.casefold())
    except OSError:
        return ()
    for path in files:
        try:
            stat = path.stat()
        except OSError:
            continue
        rows.append((path.name, int(stat.st_mtime_ns), int(stat.st_size)))
    return tuple(rows)


def load_manual_chapter(path: Path) -> dict[str, Any]:
    """Return one route file as a private object graph, never a partial stacked one."""
    path = Path(path).resolve()
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Objet JSON attendu: {path}")
    stacked = sorted(_STACK_KEYS & payload.keys())
    if stacked:
        raise ValueError(f"Route empilée non prise en charge: {path.name} ({', '.join(stacked)})")
    payload["_resolved_from"] = [path.name]
    return payload
