"""What the shared reader adds on an Atlas guide: the header, and the "Modifier" mode."""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QWidget

from app.modules.encyclopedia.services.guide_atlas_route import ADVICE, FIRST, INFO, PHOTO, source_runs
from app.modules.encyclopedia.services.guide_next_position import NEXT_POSITIONS
from app.modules.encyclopedia.views.shared_manual_atlas_edit import LineEditor, StepInPlace, TipEditor
from app.modules.encyclopedia.views.shared_manual_atlas_header import AtlasGuideHeader
from app.modules.encyclopedia.views.shared_manual_atlas_links import StepLinks
from app.ui.components import AtlasButton
from app.ui.guide_fields import AtlasGuideQuestLine, AtlasGuideRichLine
from app.ui.unity_palette import UNITY_GUIDE_READING_METRICS_PX as GUIDE_READING_METRICS

LISTS = {  # what the owner still has to do: the button's words, and its hint
    PHOTO: ("Photos à faire", "Aller à la prochaine photo manquante"),
    ADVICE: ("Conseils à écrire", "Aller au prochain conseil à écrire avec tes mots"),
    INFO: ("Infos à compléter", "Aller à la prochaine info introuvable"),
}


class AtlasGuideTools:
    """One "Modifier" button beside the page counter; the rest only shows while editing."""

    def __init__(self, view: Any) -> None:
        self.view, self.service = view, view.service
        self.header = AtlasGuideHeader(view, self.rich_label, self.links)
        self._editing = False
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
        row.addWidget(self.edit_button)
        self.quest = AtlasGuideQuestLine(bar)
        self.quest.linkActivated.connect(lambda href: self.view._open_source_requirement_link(href, self.view.view_index))
        row.addWidget(self.quest, 1)
        self.list_buttons: dict[str, AtlasButton] = {}
        for kind, (_, hint) in LISTS.items():
            button = self.list_buttons[kind] = AtlasButton("", size="compact")
            button.setToolTip(hint)
            button.clicked.connect(lambda _checked=False, kind=kind: self.open_next(kind))
            row.addWidget(button)
        self._refresh_bar()
        return bar

    @property
    def editor(self) -> LineEditor | TipEditor | None:
        """The only field open in the guide."""
        step = self.steps.get(self._opened[0])
        return step.editor if step else None

    # -- the quest under way -------------------------------------------------------
    def step_to_do(self) -> int:
        """The first step shown that is not done yet by everyone taking part."""
        view, page = self.view, self.view.step_pages.current()
        keys = view._progress_participant_keys()
        return next((index for index in page if not keys or not all(
            view._card_complete(key, view.service.cards[index], index) for key in keys)), page.start)

    def quests_above(self) -> list[int]:
        """The quests the top bar names for the page."""
        return self.service.atlas_guide["steps"][self.step_to_do()]["quests"] if self.service.cards else []

    def refresh_quest(self) -> None:
        """Said once for the page: the quests of the step to do. The next position starts there too."""
        names = self.service.atlas_guide["quests"]
        runs: list[list[Any]] = []
        for quest in self.quests_above():
            runs += [[", " if runs else "Quête : "], [names[str(quest)], "quest", quest]]
        self.quest.setText(self._markup(runs, self.links()) if runs else "")
        self.quest.setToolTip("".join(run[0] for run in runs))
        NEXT_POSITIONS.follow(self.service.guide_id, self.service.positions(), self.step_to_do())

    # -- clicks --------------------------------------------------------------------
    def links(self, opened_above: Iterable[tuple[str, int]] = (), *, in_order: bool = False) -> StepLinks:
        return StepLinks(self.view.has_sheet, opened_above, steps=self.service.steps_named(), open_step=self._open_step, in_order=in_order)

    def step_links(self) -> StepLinks:
        """The links of one step: a quest of the top bar already has its arrow up there."""
        return self.links((("quest", quest) for quest in self.quests_above()), in_order=True)

    def _open_step(self, guide: str, step: int) -> None:
        """Another place to read; the page keeps the way back."""
        if callable(self.view.navigate_entity):
            self.view.navigate_entity("guide", guide, source="guide_step", step=step)

    # -- the three lists -----------------------------------------------------------
    def _refresh_bar(self) -> None:
        for kind, button in self.list_buttons.items():
            count = len(self.service.lines_to_do(kind))
            button.setText(f"{LISTS[kind][0]} · {count}")
            button.setEnabled(bool(count))
            button.setVisible(self._editing)

    def open_next(self, kind: str) -> None:
        """The next line of that list after the open one, else from the steps shown on; then round again.

        The photos a line cannot do without come before the others, wherever one stands.
        """
        keys = [(index, view.key) for index, view in self.service.lines_to_do(kind)]
        if not keys:
            return
        first = self._place(keys[0], kind)
        start = self._place(self._opened, kind) or (first[0] if first else 1, self.view.step_pages.current().start, -1)
        self.open_line(*next((key for key in keys if (self._place(key, kind) or start) > start), keys[0]))

    def _place(self, opened: tuple[int, str], kind: str) -> tuple[int, int, int] | None:
        """Where a line stands in that list: whether it can wait, its step, then its rank in the step."""
        index, key = opened
        rows = {view.key: (rank, view) for rank, view in enumerate(self.service.step_lines(index))} if key else {}
        if key not in rows:
            return None
        rank, view = rows[key]
        return int(kind != PHOTO or not view.line.get(FIRST)), index, rank

    # -- editing in place ---------------------------------------------------------
    def _edit_toggled(self, editing: bool) -> None:
        self._editing, self._opened = editing, (-1, "")
        self.edit_button.setText("Terminer" if editing else "Modifier")
        self._refresh_bar()
        self.view._render_window()

    def open_line(self, index: int, key: str) -> None:
        self._opened = (index, key)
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
        self._opened = (index, key)  # the next click on a list goes on from here

    def after_render(self) -> None:
        """While editing, the sheets just drawn become clickable, and the open line a field."""
        self.steps = {}
        if not self._editing:
            return
        for index in self.view.step_pages.rendered:
            opened = self._opened[1] if self._opened[0] == index else ""
            self.steps[index] = StepInPlace(
                self.service, index, self.view.step_pages.sheets[index], opened, self.open_line, self._closed)

    def rich_label(self, runs: list[list[Any]], links: StepLinks) -> AtlasGuideRichLine:
        label = AtlasGuideRichLine(self._markup(runs, links))
        label.linkActivated.connect(lambda href: links.follow(href) or self.view._open_source_requirement_link(href, 0))
        return label

    @staticmethod
    def _markup(runs: list[list[Any]], links: StepLinks) -> str:
        return links.markup(source_runs(runs))


__all__ = ["AtlasGuideTools"]
