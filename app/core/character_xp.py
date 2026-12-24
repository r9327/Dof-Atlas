"""Experience needed for each character level, from the local game data."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from app.core.doduda_rows import keyed_rows
from app.core.file_stamp import mtime_size_stamp_optional


def load_character_xp_table(data_dir: Path) -> dict[int, int]:
    """Read once per version of the file: every quest load asks for it."""
    path = data_dir / "char_xp_mappings.json"
    return dict(_character_xp_table(path, mtime_size_stamp_optional(path)))


@lru_cache(maxsize=2)
def _character_xp_table(path: Path, _stamp: tuple[int, int] | None) -> dict[int, int]:
    try:
        rows = keyed_rows(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}
    table: dict[int, int] = {}
    for level, row in rows.items():
        try:
            value = float(row.get("experiencePoints"))
        except (TypeError, ValueError):
            value = 0.0
        if value >= 0:
            table[level] = int(round(value))
    return table
