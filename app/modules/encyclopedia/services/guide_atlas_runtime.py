"""One opened Atlas guide: the shared runtime, its header and the owner's edits."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.modules.encyclopedia.services.guide_atlas_edits import line_fingerprint
from app.modules.encyclopedia.services.guide_atlas_route import (
    OWN_TIP, LineView, guide_route, shown_rows, step_card_source, step_views, to_review,
)
from app.modules.encyclopedia.services.guide_imported_manual_runtime_service import ImportedSourceManualRuntimeService
from app.modules.encyclopedia.services.guide_shared_route_contract import project_authorized_guide


class AtlasGuideRuntimeService(ImportedSourceManualRuntimeService):
    def __init__(self, quest_progress: Any, achievement_progress: Any, guide_progress: Any, *,
                 library: Any, guide: dict[str, Any]) -> None:
        self.library = library
        self.atlas_guide = guide
        self.edits = library.edits.lines(guide["id"])
        super().__init__(quest_progress, achievement_progress, guide_progress,
                         route=guide_route(guide, self.edits, library.edits))

    @property
    def header(self) -> dict[str, Any]:
        return self.atlas_guide["header"]

    def material_rows(self) -> tuple[dict[str, Any], ...]:
        """The guide's known totals per character: the reader multiplies by the chosen ones."""
        return tuple(
            {"item_id": row["id"], "name": row["name"] or f"Objet {row['id']} (nom inconnu)", "kind": "item",
             "quantity": row["quantity"], "optional": False, "source_index": row["step"] - 1}
            for row in self.header["preparation"]["items"] if row["quantity"]
        )

    def step_lines(self, index: int) -> list[LineView]:
        return step_views(self.atlas_guide["steps"][index], self.edits)

    def own_tip(self, index: int) -> str:
        return self.edits.get(f"{self.atlas_guide['steps'][index]['id']}/{OWN_TIP}", {}).get("text", "")

    def lines_to_review(self) -> int:
        return to_review(self.atlas_guide, self.edits)

    def _lines(self, wanted: Callable[[LineView], bool]) -> list[tuple[int, LineView]]:
        return [(index, view) for index in range(len(self.cards)) for view in self.step_lines(index) if wanted(view)]

    def photos_to_do(self) -> list[tuple[int, LineView]]:
        return self._lines(lambda view: view.wants_photo)

    def infos_to_do(self) -> list[tuple[int, LineView]]:
        return self._lines(lambda view: view.wants_info)

    def advice_to_write(self) -> list[tuple[int, LineView]]:
        return self._lines(lambda view: view.is_unwritten_advice and bool(view.reasons))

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
        self._refresh_card(index)
        self.library.set_remaining(guide, self.lines_to_review())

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
