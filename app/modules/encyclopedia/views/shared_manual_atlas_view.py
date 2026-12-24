"""What the shared reader adds on an Atlas guide: marks to review, own words, captures."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from app.modules.encyclopedia.services.guide_atlas_route import source_runs, why
from app.modules.encyclopedia.views.shared_manual_atlas_edit import StepEditor
from app.modules.encyclopedia.views.shared_manual_atlas_header import AtlasGuideHeader
from app.modules.encyclopedia.views.shared_manual_card_text import SourceTextCard
from app.ui.components import AtlasButton
from app.ui.guide_fields import AtlasGuideRichLine
from app.ui.unity_palette import UNITY_GUIDE_READING_METRICS_PX as GUIDE_READING_METRICS

REVIEW_ROWS = 40  # lines listed at once in "à modifier"


class AtlasGuideTools:
    """Three buttons beside the page counter; the reader stays the shared one."""

    def __init__(self, view: Any) -> None:
        self.view, self.service = view, view.service
        self.header = AtlasGuideHeader(view, self.rich_label)
        self._editing = self._listing_captures = self._listing_reviews = False
        self._reviews_shown = REVIEW_ROWS
        self.step_editor: StepEditor | None = None

    def build_bar(self) -> QWidget:
        bar = QFrame(self.view)
        bar.setObjectName("GuideManualLineRow")
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(GUIDE_READING_METRICS["row_spacing"])
        self.review_button = AtlasButton("", size="compact")
        self.review_button.setToolTip("Lister les lignes qui portent un * et leur raison")
        self.review_button.setCheckable(True)
        self.review_button.toggled.connect(self._reviews_toggled)
        self.captures_button = AtlasButton("", size="compact")
        self.captures_button.setCheckable(True)
        self.captures_button.toggled.connect(self._captures_toggled)
        self.edit_button = AtlasButton("Modifier", size="compact")
        self.edit_button.setCheckable(True)
        self.edit_button.toggled.connect(self._edit_toggled)
        for button in (self.review_button, self.captures_button, self.edit_button):
            row.addWidget(button)
        row.addStretch(1)
        self._refresh_review_bar()
        return bar

    # -- marks, editor and captures --------------------------------------------
    def _refresh_review_bar(self) -> None:
        count, captures = self.service.lines_to_review(), len(self.service.captures_to_do())
        self.review_button.setText(f"* {count} à modifier" if count else "Rien à modifier")
        self.review_button.setEnabled(bool(count) or self._listing_reviews)
        self.captures_button.setText(f"Captures à faire · {captures}")
        self.captures_button.setEnabled(bool(captures) or self._listing_captures)

    def show_next_to_review(self) -> None:
        """The next marked step after this one, then the first of the guide."""
        steps = self.service.steps_to_review()
        if steps:
            last = self.view.step_pages.current().stop - 1
            self.view._show_index(next((index for index in steps if index > last), steps[0]))

    def _edit_toggled(self, opened: bool) -> None:
        self._editing = opened
        self.view._render_window()

    def _captures_toggled(self, opened: bool) -> None:
        self._listing_captures = opened
        self.view._render_window(reset_scroll=True)

    def _reviews_toggled(self, opened: bool) -> None:
        self._listing_reviews, self._reviews_shown = opened, REVIEW_ROWS
        self.view._render_window(reset_scroll=True)

    def _line_saved(self) -> None:
        self._refresh_review_bar()
        self.view._render_window()

    def after_render(self) -> None:
        """Put the open panels around the sheet the reader has just drawn."""
        layout = self.view.cards_layout
        if self._editing:
            first = layout.count() - 1 - len(self.view.step_pages.rendered)  # the last row is the stretch
            for place, index in enumerate(self.view.step_pages.rendered):
                editor = StepEditor(self.service, index, self._line_saved, self.view.content)
                layout.insertWidget(first + 2 * place + 1, editor)
                if index == self.view.view_index:
                    self.step_editor = editor
        if self._listing_captures:
            layout.insertWidget(0, self._captures_panel())
        if self._listing_reviews:
            layout.insertWidget(0, self._reviews_panel())

    def _reviews_panel(self) -> QFrame:
        """Every line still marked, from the steps shown onwards, each with its reason."""
        first = self.view.step_pages.current().start
        marked = [(index, view) for index in self.service.steps_to_review()
                  for view in self.service.step_lines(index) if view.reasons]
        marked.sort(key=lambda row: (row[0] < first, row[0]))
        rows = [(index, [*view.runs, [" "], ["*", "review"], [f" {why(view.reasons)}"]])
                for index, view in marked[:self._reviews_shown]]
        panel = self._step_list(rows, self._open_review)
        if len(marked) > self._reviews_shown:
            more = AtlasButton(f"Afficher la suite · {len(marked) - self._reviews_shown}", size="compact")
            more.clicked.connect(lambda _checked=False: self._more_reviews())
            panel.layout().addWidget(more)
        return panel

    def _more_reviews(self) -> None:
        self._reviews_shown += REVIEW_ROWS
        self.view._render_window()

    def _captures_panel(self) -> QFrame:
        """In route order: which step, which position to copy, what to show."""
        rows = []
        for index, view in self.service.captures_to_do():
            at = self.service.atlas_guide["steps"][index]["at"]
            place = [["[{},{}]".format(*at), "position"]] if at else [["position inconnue"]]
            rows.append((index, [*place, [" · À montrer : "], *view.runs]))
        return self._step_list(rows, self._open_capture_step)

    def _step_list(self, rows: list[tuple[int, list[list[Any]]]], open_step: Callable[[int], None]) -> QFrame:
        panel = QFrame(self.view.content)
        panel.setObjectName("GuideManualLineRow")
        layout = QVBoxLayout(panel)
        for index, runs in rows:
            row = QHBoxLayout()
            layout.addLayout(row)
            go = AtlasButton(f"Étape {self.service.atlas_guide['steps'][index]['n']}", size="compact")
            go.clicked.connect(lambda _checked=False, target=index: open_step(target))
            row.addWidget(go)
            row.addWidget(self.rich_label(runs, index), 1)
        return panel

    def _open_review(self, index: int) -> None:
        with QSignalBlocker(self.review_button):
            self.review_button.setChecked(False)
        self._listing_reviews = False
        self.view._show_index(index)

    def _open_capture_step(self, index: int) -> None:
        with QSignalBlocker(self.captures_button), QSignalBlocker(self.edit_button):
            self.captures_button.setChecked(False)
            self.edit_button.setChecked(True)
        self._listing_captures, self._editing = False, True
        self.view._show_index(index)

    def rich_label(self, runs: list[list[Any]], index: int) -> AtlasGuideRichLine:
        label = AtlasGuideRichLine(SourceTextCard._source_rich_markup(
            source_runs(runs), local_entity_links=callable(self.view.navigate_entity)))
        label.linkActivated.connect(lambda href: self.view._open_source_requirement_link(href, index))
        return label


__all__ = ["AtlasGuideTools"]
