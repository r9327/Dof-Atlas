"""The owner's own words and captures on the Atlas guides, kept apart from them.

One file per guide in the local user data. A new generation only replaces the
shipped guides: the owner's words are never rewritten by it. Each entry remembers
the fingerprint of the line it was written for: it follows that line when others
come before it, and a line that changed since is listed again while editing.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from app.constants import LOCAL_DIR
from app.core.json_store import read_json_validated, write_json_atomic

EDITS_DIR = LOCAL_DIR / "guide_edits"
FORMAT = "atlas.guide_edits/v1"
MAX_TEXT = 4000
_GUIDE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,60}\Z")
_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}/[A-Za-z0-9.]{1,20}\Z")
_CAPTURE = re.compile(r"[0-9a-f]{64}\.(?:jpg|png|webp)\Z")
_FIELDS = {"text", "capture", "done", "source"}


def line_fingerprint(runs: list[list[Any]]) -> str:
    raw = json.dumps(runs, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def _schema_error(payload: Any) -> str | None:
    if not isinstance(payload, dict) or payload.get("format") != FORMAT:
        return "format de modifications de guide inconnu"
    lines = payload.get("lines")
    if not isinstance(lines, dict):
        return "lignes de modifications de guide invalides"
    for key, entry in lines.items():
        if not _KEY.fullmatch(str(key)) or not isinstance(entry, dict) or set(entry) - _FIELDS:
            return "ligne de modification de guide invalide"
    return None


class GuideEdits:
    """Read and write the edits of every guide; one small file opened at a time."""

    def __init__(self, directory: Path = EDITS_DIR) -> None:
        self.directory = Path(directory)

    def _path(self, guide: str) -> Path:
        if not _GUIDE.fullmatch(guide):
            raise ValueError("Unknown guide identity")
        return self.directory / f"{guide}.json"

    def lines(self, guide: str) -> dict[str, dict[str, Any]]:
        path = self._path(guide)
        if not path.is_file():
            return {}
        payload = read_json_validated(path, {"format": FORMAT, "lines": {}}, _schema_error)
        return {str(key): dict(entry) for key, entry in payload["lines"].items()}

    def follow(self, guide: str, steps: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        """The entries, each on the line it was written for: a new generation may have moved it in its step."""
        lines = self.lines(guide)
        moved = {}
        for step in steps:
            keys = {f"{step['id']}/{line['id']}": line_fingerprint(line["t"]) for line in step["lines"]}
            lost = [key for key in lines if key.startswith(f"{step['id']}/") and keys.get(key) != lines[key].get("source")]
            for key in lost:
                same = [other for other, mark in keys.items() if mark == lines[key].get("source")]
                if len(same) == 1 and (same[0] not in lines or same[0] in lost):
                    moved[key] = same[0]
        kept = {key: entry for key, entry in lines.items() if key not in moved}
        if not moved or len(set(moved.values())) != len(moved) or set(moved.values()) & set(kept):
            return lines  # two entries for one line: each stays where it was, listed again
        lines = {**kept, **{new: lines[old] for old, new in moved.items()}}
        write_json_atomic(self._path(guide), {"format": FORMAT, "lines": lines})
        return lines

    def save(self, guide: str, key: str, source: str, *, text: str | None = None,
             capture: str | None = None, done: bool = False) -> None:
        """Replace one entry; an entry that says nothing is removed."""
        if not _KEY.fullmatch(key):
            raise ValueError("Unknown guide line")
        if capture is not None and not _CAPTURE.fullmatch(capture):
            raise ValueError("Unknown capture")
        lines = self.lines(guide)
        text = (text or "").strip()[:MAX_TEXT]
        entry = {name: value for name, value in
                 (("text", text), ("capture", capture), ("done", bool(done))) if value}
        if entry:
            lines[key] = {**entry, "source": source}
        else:
            lines.pop(key, None)
        write_json_atomic(self._path(guide), {"format": FORMAT, "lines": lines})

    def capture_path(self, name: str) -> Path | None:
        if not _CAPTURE.fullmatch(name or ""):
            return None
        path = self.directory / "captures" / name
        return path if path.is_file() else None

    def add_capture(self, data: bytes, suffix: str) -> str:
        """Keep the bytes under their own digest: the same picture is stored once."""
        name = f"{hashlib.sha256(data).hexdigest()}.{suffix}"
        if not _CAPTURE.fullmatch(name):
            raise ValueError("Unsupported capture format")
        path = self.directory / "captures" / name
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            temporary.write_bytes(data)
            temporary.replace(path)
        return name


__all__ = ["EDITS_DIR", "GuideEdits", "line_fingerprint"]
