"""The Atlas guides shipped with the app: listed at once, opened one at a time.

The index names each guide file and its digest; a guide whose bytes do not match
is not opened. The home page never opens a guide.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.constants import DATA_DIR
from app.modules.encyclopedia.models.guide import Guide
from app.modules.encyclopedia.services.guide_atlas_edits import GuideEdits

ATLAS_GUIDES_DIR = DATA_DIR / "encyclopedia" / "guides" / "atlas_guides"
FORMAT = "atlas.guide/v1"
PREFIX = "source_guide:"


class AtlasGuideLibrary:
    def __init__(self, directory: Path = ATLAS_GUIDES_DIR, edits: GuideEdits | None = None) -> None:
        self.directory = Path(directory)
        self.edits = edits or GuideEdits()
        self._rows: dict[str, dict[str, Any]] | None = None
        self._catalog: tuple[Guide, ...] = ()

    def rows(self) -> dict[str, dict[str, Any]]:
        if self._rows is None:
            try:
                index = json.loads((self.directory / "index.json").read_text(encoding="utf-8"))
                known = index["guides"] if index.get("format") == f"{FORMAT}-index" else ()
                self._rows = {row["id"]: row for row in known}
            except (OSError, ValueError, KeyError, TypeError):
                self._rows = {}  # no Atlas guide is better than a half-read one
            # Steps are only needed by the catalogue entries, built once here.
            self._catalog = tuple(self._entry(row) for row in self._rows.values())
        return self._rows

    @staticmethod
    def _entry(row: dict[str, Any]) -> Guide:
        steps = tuple(row.pop("steps"))
        level = row["level"]
        return Guide(
            id=f"{PREFIX}{row['id']}", title=f"{row['title']} · pas à pas", category=row["category"],
            category_label=row["category_label"], description=f"{len(steps)} étapes",
            recommended_level_min=level, recommended_level_max=level, total_steps=len(steps), source_step_ids=steps,
        )

    def catalog(self) -> tuple[Guide, ...]:
        self.rows()
        return self._catalog

    def by_title(self) -> dict[str, tuple[str, int]]:
        """Title -> (guide, number of steps): how the lines of a guide name another one."""
        return {str(self.rows()[guide.id.removeprefix(PREFIX)]["title"]): (guide.id, len(guide.source_step_ids or ())) for guide in self.catalog()}

    def load(self, guide_id: str) -> dict[str, Any]:
        """The guide itself, only if its bytes are the ones the index names."""
        row = self.rows()[guide_id]
        raw = (self.directory / f"{guide_id}.json").read_bytes()
        # A checkout may have turned line ends into CRLF; the guide has no bare one.
        if hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() != row["sha256"]:
            raise ValueError(f"Atlas guide {guide_id} does not match its index")
        guide = json.loads(raw)
        if guide.get("format") != FORMAT or guide.get("id") != guide_id:
            raise ValueError(f"Unknown Atlas guide format: {guide_id}")
        return guide

    def authorizes(self, guide_id: str, route: dict[str, Any]) -> bool:
        """A listed guide, and the route this library built for it."""
        name = guide_id.removeprefix(PREFIX)
        return guide_id.startswith(PREFIX) and name in self.rows() and route.get("id") == guide_id

    def page_arguments(self, services: Callable[[], tuple[Any, Any, Any]]) -> dict[str, Any]:
        """What the Encyclopedia page needs; ``services`` is read when a guide opens."""
        if not self.rows():
            return {}

        def factory(name: str) -> Callable[[], Any]:
            def build() -> Any:
                from app.modules.encyclopedia.services.guide_atlas_runtime import AtlasGuideRuntimeService

                return AtlasGuideRuntimeService(*services(), library=self, guide=self.load(name))
            return build

        return {
            "imported_source_factories": {f"{PREFIX}{name}": factory(name) for name in self.rows()},
            "imported_source_authorizer": self.authorizes,
            "imported_source_catalog_provider": self.catalog,
        }


__all__ = ["ATLAS_GUIDES_DIR", "AtlasGuideLibrary"]
