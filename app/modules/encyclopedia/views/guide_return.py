"""« ← Retour au guide »: from the sheet a guide opened, back to the very same place."""
from __future__ import annotations

from typing import Any, NamedTuple

from PySide6.QtCore import QTimer, Qt

from app.ui.components import AtlasButton

_TRIES, _TRY_MS = 20, 15  # the guide is rebuilt: its height is known a few events later


class GuidePlace(NamedTuple):
    guide: str
    step: int
    scroll: int
    people: tuple[bool, frozenset[str]]


def _reader(guides_view: Any) -> Any:
    """The guide on screen; None for the library or an older detail page."""
    reader = getattr(getattr(guides_view, "stack", None), "currentWidget", lambda: None)()
    return reader if callable(getattr(reader, "shown_people", None)) else None


class GuideReturn:
    """One button beside the tabs, there only while the player looks at a sheet opened from a guide."""

    def __init__(self, page: Any) -> None:
        self.page = page
        self.place: GuidePlace | None = None
        self._coming_back: GuidePlace | None = None
        self.button = AtlasButton("← Retour au guide", size="compact")
        self.button.setToolTip("Revenir au guide, à la même étape")
        self.button.clicked.connect(lambda _checked=False: self.go())
        page.tabs.setCornerWidget(self.button, Qt.TopRightCorner)
        self.button.hide()

    def here(self) -> GuidePlace | None:
        view = self.page.guides_view
        reader = _reader(view)
        guide = str(getattr(view, "current_guide_id", "") or "")
        if reader is None or not guide:
            return None
        return GuidePlace(guide, reader.view_index, reader.scroll.verticalScrollBar().value(), reader.shown_people())

    def offer(self, place: GuidePlace | None) -> None:
        self.place = place
        self.button.setVisible(place is not None)

    def go(self) -> None:
        place = self.place
        self.offer(None)
        if place is not None:
            self._coming_back = place
            self.page.navigate_to_guide(place.guide)

    def arrived(self) -> None:
        """The guide is open again: put it back as it was, then scroll once its height is known."""
        place, view = self._coming_back, self.page.guides_view
        reader = _reader(view)
        if place is None or reader is None or str(getattr(view, "current_guide_id", "")) != place.guide:
            return
        self._coming_back = None
        reader.show_people(place.people)
        reader._show_index(place.step)
        self._scroll(reader, place, _TRIES)

    def _scroll(self, reader: Any, place: GuidePlace, tries: int) -> None:
        bar = reader.scroll.verticalScrollBar()
        bar.setValue(place.scroll)
        if tries and reader.view_index == place.step:
            QTimer.singleShot(_TRY_MS, reader, lambda: self._scroll(reader, place, tries - 1))


__all__ = ["GuidePlace", "GuideReturn"]
