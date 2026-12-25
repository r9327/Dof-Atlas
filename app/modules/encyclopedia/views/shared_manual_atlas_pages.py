"""Pages of an Atlas guide: several whole steps at once, each with its own tick.

A page is only presentation. Progress stays tied to each step's own ID; the
footer button ticks every step shown and goes on; for a few seconds, "Annuler"
takes back exactly what it ticked.
"""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSignalBlocker, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout

from app.core.character_identity import is_character_key
from app.modules.encyclopedia.services.guide_source_reading_pages import paginate_whole_steps, page_lines, step_line_cost
from app.modules.encyclopedia.views.shared_manual_atlas_links import copy_next_position
from app.ui.components import AtlasButton, AtlasGuideValidationButton, configure_unity_number_spinbox
from app.ui.guide_fields import AtlasGuideDivider, AtlasGuideTick
from app.ui.unity_palette import UNITY_GUIDE_READING_METRICS_PX as GUIDE_READING_METRICS

UNDO_MS = 8000  # how long "Annuler" stays after "Valider et continuer"
# The room for lines comes from the window alone: opening the header must not regroup the pages.
_AROUND_PX = 224  # folded header, bar and footer
_LINE_PX = 27  # one line of a step, with its spacing


class AtlasStepPages:
    def __init__(self, view: Any) -> None:
        self.view = view
        self.rendered = range(0)
        self.ticks: dict[int, AtlasGuideTick] = {}
        self.sheets: dict[int, Any] = {}
        self._pages: tuple[range, ...] = ()
        self._key: tuple[int, int, int] | None = None
        self._undo: list[tuple[int, tuple[str, ...]]] = []
        self._undo_timer = QTimer(view)
        self._undo_timer.setSingleShot(True)
        self._undo_timer.setInterval(UNDO_MS)
        self._undo_timer.timeout.connect(self._forget_undo)

    # -- which steps are shown --------------------------------------------------
    def pages(self) -> tuple[range, ...]:
        """Regrouped when the reading size changes, never while a line is edited."""
        view, cards = self.view, self.view.service.cards
        chars = view.reading_chars(view.scroll.width() - view.scroll.verticalScrollBar().sizeHint().width())
        lines = page_lines((view.height() - _AROUND_PX) // _LINE_PX)
        if self._key != (id(cards), chars, lines):
            self._key = (id(cards), chars, lines)
            self._pages = paginate_whole_steps([
                step_line_cost(card["manual_runtime_metadata"]["source_step"]["actions"][0]["rich_blocks"], chars)
                for card in cards], most=lines)
        return self._pages

    def current(self) -> range:
        return next((page for page in self.pages() if self.view.view_index in page), range(0))

    def turn(self, delta: int) -> None:
        pages = self.pages()
        target = pages.index(self.current()) + delta
        if 0 <= target < len(pages):
            self.view._show_index(pages[target].start)

    def jump(self, value: int) -> None:
        """A typed step number, or one arrow click: the page before or after."""
        jump, page = self.view.page_jump, self.current()
        # One arrow click below the first step stops at 1.
        if value == max(1, page.start + 1 - jump.singleStep()) and not jump.lineEdit().isModified():
            self.turn(-1)
        else:
            self.view._show_index(value - 1)

    def refresh_counter(self) -> None:
        """Steps shown, out of the whole guide: "14 à 16 / 120"."""
        page, total = self.current(), len(self.view.service.cards)
        until = f" à {page.stop}" if len(page) > 1 else ""
        jump = self.view.page_jump
        with QSignalBlocker(jump):
            configure_unity_number_spinbox(
                jump, minimum=1, maximum=total, value=page.start + 1, suffix=f"{until} / {total}")
            jump.setSingleStep(max(1, len(page)))
        jump.setToolTip("Aller à une étape ; les flèches changent de page")
        jump.setAccessibleName("Étapes affichées")

    # -- the steps and their ticks ----------------------------------------------
    def render(self, *, reset_scroll: bool) -> None:
        view = self.view
        self.ticks.clear()
        self.sheets.clear()
        self.rendered = self.current()
        shown = None
        for number in self.rendered:
            if number > self.rendered.start:
                view.cards_layout.addWidget(AtlasGuideDivider(view.content))
            row = QFrame(view.content)
            row.setObjectName("GuideManualLineRow")
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(GUIDE_READING_METRICS["row_spacing"])
            card = view.service.cards[number]
            tick = AtlasGuideTick("", row)
            view._sync_validation_control(tick, card, number)
            with QSignalBlocker(tick):
                tick.setText("")
            tick.setAccessibleName(f"Étape {number + 1} faite")
            tick.toggled.connect(lambda checked, sheet=card, index=number, team=view._progress_participant_keys():
                                 self._tick(sheet, index, checked, team))
            self.ticks[number] = tick
            # The tick sits on the first line of the step, whose sheet has its own margin.
            beside = QVBoxLayout()
            beside.setContentsMargins(0, GUIDE_READING_METRICS["sheet_vertical"], 0, 0)
            beside.addWidget(tick)
            beside.addStretch(1)
            layout.addLayout(beside)
            sheet = view._mount_sheet(number, show_header_title=False, links=view.atlas_tools.step_links())
            self.sheets[number] = sheet
            sheet.page_check.hide()
            for panel in sheet.findChildren(QFrame, "GuideManualCombatSection"):
                # Boxes of monsters and of objects share one column: no frame of their own.
                panel.setObjectName("GuideManualLineRow")
                panel.setGraphicsEffect(None)
                panel.layout().setContentsMargins(0, 0, 0, 0)
            sheet.setMinimumHeight(0)  # several sheets share the page: each keeps its real height
            layout.addWidget(sheet, 1)
            view.cards_layout.addWidget(row)
            row.show()
            view.rendered_card_count += 1
            if number == view.view_index:
                shown = row
        view.cards_layout.addStretch(1)
        self._show_validation()
        view.prev_button.setEnabled(self.rendered.start > 0)
        view.next_button.setEnabled(self.rendered.stop < len(view.service.cards))
        if reset_scroll:
            view._reset_scroll_to_top()
            if shown is not None and view.view_index > self.rendered.start:
                QTimer.singleShot(0, shown, lambda: view.scroll.ensureWidgetVisible(shown))

    def _tick(self, card: dict[str, Any], index: int, checked: bool, team: tuple[str, ...]) -> None:
        self._undo.clear()
        self.view._page_toggled_for_participants(card, index, checked, expected_keys=team)

    def sync_portraits(self) -> None:
        """A portrait carries its badge once every step shown is done."""
        view = self.view
        for key, button in view._participant_buttons.items():
            button.set_step_completed(bool(self.rendered) and is_character_key(key) and all(
                view._card_complete(key, view.service.cards[index], index) for index in self.rendered))

    # -- the footer button ------------------------------------------------------
    def _show_validation(self) -> None:
        view = self.view
        statuses = [status for index in self.rendered
                    for status in view._validation_status(view.service.cards[index], index)]
        done = bool(statuses) and all(automatic or manual for _, automatic, manual, _ in statuses)
        last = self.rendered.stop >= len(view.service.cards)
        button = AtlasGuideValidationButton("Valider" if last else "Valider et continuer")
        button.setCheckable(False)
        writable = getattr(view.service, "can_write_progress", lambda: True)() is True
        button.setEnabled(writable and not (done and last))
        many = len(self.rendered) > 1
        steps = f"les étapes {self.rendered.start + 1} à {self.rendered.stop}" if many else "l'étape affichée"
        button.setToolTip(f"Cocher {steps}" + ("" if last else " et passer à la page suivante"))
        button.clicked.connect(lambda _checked=False, team=view._progress_participant_keys(): self._validate(team))
        view._set_validation_widget(button)
        if self._undo:
            undo = AtlasButton("Annuler", size="compact")
            first, final = self._undo[0][0] + 1, self._undo[-1][0] + 1
            undo.setToolTip(f"Décocher ce qui vient d'être coché : étapes {first} à {final}" if first != final
                            else f"Décocher l'étape {first}, qui vient d'être cochée")
            undo.clicked.connect(lambda _checked=False: self.undo())
            view.validation_layout.addWidget(undo)
        view.validation_host.show()
        self.sync_portraits()

    def _validate(self, team: tuple[str, ...]) -> None:
        view, page = self.view, self.rendered
        self._undo.clear()
        if not team:
            view.participants_button.setChecked(True)
            view._render_window()
            return
        for index in page:
            written = view._write_sheet(view.service.cards[index], index, True, expected_keys=team)
            if written:
                self._undo.append((index, written))
        if self._undo:
            self._undo_timer.start()
        if page.stop < len(view.service.cards):
            view.view_index = page.stop  # the next page: what was shown is done
            view._follow_active_after_progress_change()
            view._reset_scroll_to_top()
            if getattr(view.participant_service, "copies_next_position", lambda: False)():
                copy_next_position(view, after_last=False)
        else:
            view._follow_active_after_progress_change()

    def _forget_undo(self) -> None:
        self._undo.clear()
        self._show_validation()

    def undo(self) -> None:
        """Untick exactly what the last "Valider et continuer" ticked, and show it again."""
        view, batch = self.view, list(self._undo)
        self._undo.clear()
        if not batch:
            return
        view.view_index = batch[0][0]
        self.rendered = self.current()  # only a step that is shown can be written
        for index, keys in batch:
            view._write_sheet(view.service.cards[index], index, False, only=keys)
        view._follow_active_after_progress_change()
        view._show_index(batch[0][0])

    def reflow(self) -> None:
        """After a resize: regroup only when the shown steps are no longer one page."""
        view = self.view
        if self.current() != self.rendered:
            view._refresh_header()
            view._render_window(reset_scroll=True)


__all__ = ["AtlasStepPages"]
