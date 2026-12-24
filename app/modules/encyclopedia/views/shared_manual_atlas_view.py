"""What the shared reader adds on an Atlas guide: the header, and the "Modifier" mode."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSignalBlocker, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from app.modules.encyclopedia.services.guide_atlas_route import source_runs, why
from app.modules.encyclopedia.views.shared_manual_atlas_edit import LineEditor, StepInPlace, TipEditor
from app.modules.encyclopedia.views.shared_manual_atlas_header import AtlasGuideHeader
from app.modules.encyclopedia.views.shared_manual_card_text import SourceTextCard
from app.ui.components import AtlasButton
from app.ui.guide_fields import AtlasGuideRichLine
from app.ui.unity_palette import UNITY_GUIDE_READING_METRICS_PX as GUIDE_READING_METRICS

REVIEW_ROWS = 40  # lines listed at once


class AtlasGuideTools:
    """One "Modifier" button beside the page counter; the rest only shows while editing."""

    def __init__(self, view: Any) -> None:
        self.view, self.service = view, view.service
        self.header = AtlasGuideHeader(view, self.rich_label)
        self._editing = False
        self._listing = ""  # "advice" or "infos" while one of the two lists is open
        self._rows_shown = REVIEW_ROWS
        self._opened: tuple[int, str] = (-1, "")
        self.steps: dict[int, StepInPlace] = {}

    def build_bar(self) -> QWidget:
        bar = QFrame(self.view)
        bar.setObjectName("GuideManualLineRow")
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(GUIDE_READING_METRICS["row_spacing"])
        self.edit_button = AtlasButton("Modifier", size="compact")
        self.edit_button.setCheckable(True)
        self.edit_button.toggled.connect(self._edit_toggled)
        self.photos_button = AtlasButton("", size="compact")
        self.photos_button.setToolTip("Aller à la prochaine photo manquante")
        self.photos_button.clicked.connect(lambda _checked=False: self.open_next_photo())
        self.advice_button = self._list_button("advice", "Lister les conseils à écrire avec tes mots")
        self.infos_button = self._list_button("infos", "Lister ce qui reste introuvable, avec la raison")
        for button in (self.edit_button, self.photos_button, self.advice_button, self.infos_button):
            row.addWidget(button)
        row.addStretch(1)
        self._refresh_bar()
        return bar

    def _list_button(self, kind: str, hint: str) -> AtlasButton:
        button = AtlasButton("", size="compact")
        button.setToolTip(hint)
        button.setCheckable(True)
        button.toggled.connect(lambda listed: self._list_toggled(kind if listed else ""))
        return button

    @property
    def editor(self) -> LineEditor | TipEditor | None:
        """The only field open in the guide."""
        step = self.steps.get(self._opened[0])
        return step.editor if step else None

    # -- the three counters-------------------------------------------------------
    def _refresh_bar(self) -> None:
        service = self.service
        for button, title, count in ((self.photos_button, "Photos à faire", len(service.photos_to_do())),
                                     (self.advice_button, "Conseils à écrire", len(service.advice_to_write())),
                                     (self.infos_button, "Infos à compléter", len(service.infos_to_do()))):
            button.setText(f"{title} · {count}")
            button.setEnabled(bool(count) or button.isChecked())
            button.setVisible(self._editing)

    def open_next_photo(self) -> None:
        """The photo after the open line, else the first from the steps shown on; then round again."""
        photos = self.service.photos_to_do()
        if not photos:
            return
        keys = [(index, view.key) for index, view in photos]
        opened = self._place(self._opened)
        start = opened or (self.view.step_pages.current().start, -1)
        self.open_line(*next((key for key in keys if (self._place(key) or start) > start), keys[0]))

    def _place(self, opened: tuple[int, str]) -> tuple[int, int] | None:
        """Where a line stands in the guide: its step, then its rank in the step."""
        index, key = opened
        rows = [view.key for view in self.service.step_lines(index)] if key else []
        return (index, rows.index(key)) if key in rows else None

    # -- editing in place ---------------------------------------------------------
    def _edit_toggled(self, editing: bool) -> None:
        self._editing, self._opened = editing, (-1, "")
        self.edit_button.setText("Terminer" if editing else "Modifier")
        if not editing:
            self._close_list()
        self._refresh_bar()
        self.view._render_window()

    def open_line(self, index: int, key: str) -> None:
        self._opened = (index, key)
        self._close_list()
        if index in self.view.step_pages.current():
            self.view._render_window()
        else:
            self.view._show_index(index)
        editor = self.editor
        if editor is not None:
            editor.text.setFocus()
            QTimer.singleShot(0, editor, lambda: self.view.scroll.ensureWidgetVisible(editor))

    def _closed(self, _saved: bool) -> None:
        self._refresh_bar()
        # The clicked button belongs to the row about to be redrawn: leave its event first.
        QTimer.singleShot(0, self.view, self._redraw_closed)

    def _redraw_closed(self) -> None:
        index, key = self._opened
        self._opened = (-1, "")
        self.view._render_window()
        self._opened = (index, key)  # "Photos à faire" goes on from here

    def after_render(self) -> None:
        """While editing, the sheets just drawn become clickable, and the open line a field."""
        self.steps = {}
        if not self._editing:
            return
        for index in self.view.step_pages.rendered:
            opened = self._opened[1] if self._opened[0] == index else ""
            self.steps[index] = StepInPlace(
                self.service, index, self.view.step_pages.sheets[index], opened, self.open_line, self._closed)
        if self._listing:
            self.view.cards_layout.insertWidget(0, self._list_panel())

    # -- the list of what is left ---------------------------------------------------
    def _list_toggled(self, kind: str) -> None:
        self._close_list()
        self._listing, self._rows_shown = kind, REVIEW_ROWS
        if kind:
            button = self.advice_button if kind == "advice" else self.infos_button
            with QSignalBlocker(button):
                button.setChecked(True)
        self.view._render_window(reset_scroll=True)

    def _close_list(self) -> None:
        for button in (self.advice_button, self.infos_button):
            with QSignalBlocker(button):
                button.setChecked(False)
        self._listing = ""

    def _list_panel(self) -> QFrame:
        """One of the two lists, from the steps shown onwards, each line with its reason."""
        first = self.view.step_pages.current().start
        panel = QFrame(self.view.content)
        panel.setObjectName("GuideManualLineRow")
        layout = QVBoxLayout(panel)
        rows = self.service.advice_to_write() if self._listing == "advice" else self.service.infos_to_do()
        rows.sort(key=lambda row: (row[0] < first, row[0]))
        for index, view in rows[:self._rows_shown]:
            row = QHBoxLayout()
            layout.addLayout(row)
            go = AtlasButton(f"Étape {self.service.atlas_guide['steps'][index]['n']}", size="compact")
            go.clicked.connect(lambda _checked=False, target=index, key=view.key: self.open_line(target, key))
            row.addWidget(go)
            mark = [[" "], ["*", "review"]] if view.marks else [[f" ({why(view.reasons)})"]]
            row.addWidget(self.rich_label([*view.runs, *mark], index), 1)
        if len(rows) > self._rows_shown:
            more = AtlasButton(f"Afficher la suite · {len(rows) - self._rows_shown}", size="compact")
            more.clicked.connect(lambda _checked=False: self._more_rows())
            layout.addWidget(more)
        return panel

    def _more_rows(self) -> None:
        self._rows_shown += REVIEW_ROWS
        self.view._render_window()

    def rich_label(self, runs: list[list[Any]], index: int) -> AtlasGuideRichLine:
        label = AtlasGuideRichLine(SourceTextCard._source_rich_markup(
            source_runs(runs), local_entity_links=callable(self.view.navigate_entity)))
        label.linkActivated.connect(lambda href: self.view._open_source_requirement_link(href, index))
        return label


__all__ = ["AtlasGuideTools"]
