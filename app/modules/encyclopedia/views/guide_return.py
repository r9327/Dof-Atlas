"""« ← Retour »: from the sheet or the step a guide opened, back to the very same place."""
from __future__ import annotations

from typing import Any, NamedTuple

from PySide6.QtCore import QTimer, Qt

from app.ui.components import AtlasButton

_TRIES, _TRY_MS = 20, 15  # the guide is rebuilt: its height is known a few events later
_KEPT = 20  # places one can come back to, one after the other


class GuidePlace(NamedTuple):
    guide: str
    step: int
    scroll: int
    people: tuple[bool, frozenset[str]]


class _Step(NamedTuple):
    """Where a link leads; number 0 is the guide itself, open where one reads it."""

    guide: str
    number: int


def _reader(guides_view: Any) -> Any:
    """The guide on screen; None for the library or an older detail page."""
    reader = getattr(getattr(guides_view, "stack", None), "currentWidget", lambda: None)()
    return reader if callable(getattr(reader, "shown_people", None)) else None


class GuideReturn:
    """One button beside the tabs, there only while the player looks at what a guide opened."""

    def __init__(self, page: Any) -> None:
        self.page = page
        self.places: list[GuidePlace] = []
        self.on_sheet = False
        self._going: GuidePlace | _Step | None = None
        self.button = AtlasButton("", size="compact")
        self.button.clicked.connect(lambda _checked=False: self.go())
        page.tabs.setCornerWidget(self.button, Qt.TopRightCorner)
        self._show()

    def here(self) -> GuidePlace | None:
        view = self.page.guides_view
        reader = _reader(view)
        guide = str(getattr(view, "current_guide_id", "") or "")
        if reader is None or not guide:
            return None
        return GuidePlace(guide, reader.view_index, reader.scroll.verticalScrollBar().value(), reader.shown_people())

    # -- what may be offered ------------------------------------------------------
    def sheet_opened(self, place: GuidePlace | None) -> None:
        """A sheet opened from a guide (its place), or from such a sheet (None: the way back stays)."""
        if place is not None:
            self._keep(place)
        elif not self.on_sheet:
            self.places.clear()
        self.on_sheet = bool(self.places)
        self._show()

    def left_by_hand(self) -> None:
        """Another tab, the library: the player chose to be elsewhere."""
        if self._going is None:
            self.places.clear()
            self.on_sheet = False
            self._show()

    def _keep(self, place: GuidePlace) -> None:
        self.places = [*self.places[1 - _KEPT:], place]

    def _show(self) -> None:
        self.button.setText("← Retour au guide" if self.on_sheet else "← Retour")
        if self.places:
            self.button.setToolTip(f"Revenir au même endroit, étape {self.places[-1].step + 1}")
        self.button.setVisible(bool(self.places))

    # -- going there --------------------------------------------------------------
    def follow(self, guide: str, step: int) -> bool:
        """« Étape 33 »: that step, in this guide or another, with the way back."""
        place = self.here()
        if place is None:
            return False
        self._keep(place)
        self.on_sheet = False
        opened = self._travel(_Step(guide, step), guide)
        if not opened:
            self.places.pop()
        self._show()
        return opened

    def go(self) -> None:
        if self.places:
            place = self.places.pop()
            self.on_sheet = False
            self._travel(place, place.guide)
            self._show()

    def _travel(self, target: GuidePlace | _Step, guide: str) -> bool:
        self._going = target
        there = self.here()
        if there is not None and there.guide == guide and not self.page.guides_view.isHidden():
            self.arrived()  # already open: nothing to build again
            return True
        if self.page.navigate_to_guide(guide):
            return True
        self._going = None
        return False

    def arrived(self) -> None:
        """The guide is open: show the step, or put it back as it was and scroll once its height is known."""
        target, view = self._going, self.page.guides_view
        reader = _reader(view)
        if target is None or reader is None or str(getattr(view, "current_guide_id", "")) != target.guide:
            return
        self._going = None
        if isinstance(target, _Step):
            if target.number:
                reader.step_pages.show_step(target.number - 1)
            return
        reader.show_people(target.people)
        reader._show_index(target.step)
        self._scroll(reader, target, _TRIES)

    def _scroll(self, reader: Any, place: GuidePlace, tries: int) -> None:
        bar = reader.scroll.verticalScrollBar()
        bar.setValue(place.scroll)
        if tries and reader.view_index == place.step:
            QTimer.singleShot(_TRY_MS, reader, lambda: self._scroll(reader, place, tries - 1))


__all__ = ["GuidePlace", "GuideReturn"]
