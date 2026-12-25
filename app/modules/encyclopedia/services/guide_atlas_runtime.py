"""One opened Atlas guide: the shared runtime, its header and the owner's edits."""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from app.modules.encyclopedia.services.guide_atlas_edits import line_fingerprint
from app.modules.encyclopedia.services.guide_atlas_route import (
    FIRST, OWN_TIP, PHOTO, LineView, guide_route, shown_rows, step_card_source, step_views,
)
from app.modules.encyclopedia.services.guide_imported_manual_runtime_service import ImportedSourceManualRuntimeService
from app.modules.encyclopedia.services.guide_next_position import Position, guide_positions
from app.modules.encyclopedia.services.guide_shared_route_contract import project_authorized_guide
from app.modules.encyclopedia.services.guide_step_links import GuideSteps
from app.modules.encyclopedia.services.guide_trusted_source_package import source_catalog_progress


class AtlasGuideRuntimeService(ImportedSourceManualRuntimeService):
    def __init__(self, quest_progress: Any, achievement_progress: Any, guide_progress: Any, *,
                 library: Any, guide: dict[str, Any]) -> None:
        self.library = library
        self.atlas_guide = guide
        self._positions: tuple[Position, ...] | None = None
        self._steps: GuideSteps | None = None
        self.edits = library.edits.follow(guide["id"], guide["steps"])
        super().__init__(quest_progress, achievement_progress, guide_progress,
                         route=guide_route(guide, self.edits, library.edits))

    @property
    def header(self) -> dict[str, Any]:
        return self.atlas_guide["header"]

    def material_rows(self) -> tuple[dict[str, Any], ...]:
        """The guide's known totals per character: the reader multiplies by the chosen ones."""
        return tuple(
            {"item_id": row["id"], "name": row["name"] or f"Objet {row['id']} (nom inconnu)", "kind": "item",
             "label": f"{row['name'] or row['id']} · étape {row['step']}",
             "quantity": row["quantity"], "optional": False, "source_index": row["step"] - 1}
            for row in self.header["preparation"]["items"] if row["quantity"]
        )

    def guide_done(self, character_key: str, name: str) -> bool:
        """Every step of another Atlas guide ticked for this character."""
        guide = next((guide for guide in self.library.catalog() if guide.id.endswith(f":{name}")), None)
        if guide is None:
            return False
        done, total, _ = source_catalog_progress(guide, character_key, self.guide_progress)
        return bool(total) and done == total

    def auto_ticked(self, character_keys: Iterable[str], index: int) -> bool:
        """Ticked by Atlas itself for one of these characters."""
        step = self.page_key(self.cards[index], index)
        return any(step in self.guide_progress.auto_steps(key, self.progress_id) for key in character_keys)

    def step_lines(self, index: int) -> list[LineView]:
        return step_views(self.atlas_guide["steps"][index], self.edits)

    def positions(self) -> tuple[Position, ...]:
        """Every place of the guide in order, with the owner's own lines."""
        if self._positions is None:
            self._positions = guide_positions(self.step_lines(index) for index in range(len(self.cards)))
        return self._positions

    def steps_named(self) -> GuideSteps:
        """Which steps, here or in another guide, the lines of this one talk about."""
        if self._steps is None:
            steps = self.atlas_guide["steps"]
            self._steps = GuideSteps(self.guide_id, len(steps), self.library.by_title(), (
                ("".join(run[0] for run in line["t"]) for line in (*step["tips"], *step["lines"])) for step in steps))
        return self._steps

    def own_tip(self, index: int) -> str:
        return self.edits.get(f"{self.atlas_guide['steps'][index]['id']}/{OWN_TIP}", {}).get("text", "")

    def lines_to_do(self, kind: str) -> list[tuple[int, LineView]]:
        """In the order of the guide; the photos without which a line cannot be followed come first."""
        rows = [(index, view) for index in range(len(self.cards)) for view in self.step_lines(index) if kind in view.to_do]
        return sorted(rows, key=lambda row: not row[1].line.get(FIRST)) if kind == PHOTO else rows

    def shown_rows(self, index: int) -> list[str]:
        return shown_rows(self.atlas_guide["steps"][index], self.edits)

    def save_line(self, index: int, view: LineView, *, text: str, capture: str | None, done: bool) -> None:
        """Text equal to the guide's own is not an edit: the line keeps following the guide."""
        own = "".join(run[0] for run in view.line["t"])
        self._save(index, view.key, view.fingerprint, None if text.strip() == own else text, capture, done)

    def save_tip(self, index: int, text: str) -> None:
        step = self.atlas_guide["steps"][index]
        self._save(index, f"{step['id']}/{OWN_TIP}", line_fingerprint([]), text, None, False)

    def _save(self, index: int, key: str, source: str, text: str | None, capture: str | None, done: bool) -> None:
        store, guide = self.library.edits, self.atlas_guide["id"]
        store.save(guide, key, source, text=text, capture=capture, done=done)
        self.edits = store.lines(guide)
        self._positions = None
        self._refresh_card(index)

    def _refresh_card(self, index: int) -> None:
        """Rebuild one sheet in place: every reader keeps the same card and progress key."""
        card = self.cards[index]
        fresh = project_authorized_guide({
            "guide_id": self.atlas_guide["id"], "title": self.atlas_guide["title"],
            "steps": [step_card_source(self.atlas_guide["steps"][index], self.edits, self.library.edits)],
        })["steps"][0]
        fresh["index"] = card["index"]
        card.clear()
        card.update(fresh)


__all__ = ["AtlasGuideRuntimeService"]
