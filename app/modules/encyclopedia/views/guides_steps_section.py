"""Left column of an opened guide: chapters, series and their quests.

Extracted from ``guides_view.py`` (Atlas V4-26) without any behaviour change.
``GuidesView`` inherits this mixin; every method keeps its name.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Any, ClassVar
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QToolButton,
    QWidget,
)
from app.modules.encyclopedia.models import Guide, GuideChapter, GuidePart, GuideSeries, GuideStep
from app.modules.encyclopedia.services import (
    GuideProgressCalculator,
    ProgressCount,
)
from app.core.text import normalize_key as normalize_text
from app.ui.components import (
    AtlasButton, set_unity_widget_property,
)
from app.modules.encyclopedia.views.guide_detail_rows import (
    GuideCollapsedStepsRail,
    GuideStructureRow,
    QuestLine,
)
from app.modules.encyclopedia.views.guide_detail_widgets import (
    clear_layout,
    section_title,
    text_label,
)
from app.modules.encyclopedia.views.guide_titles import (
    _compact_guide_tree_title,
    _series_heading,
    _short_quest_level,
)


if TYPE_CHECKING:
    pass

GUIDE_SERIES_INITIAL_STEP_LIMIT = 40


class GuidesStepsMixin:
    """Left column of an opened guide: chapters, series and their quests."""

    if TYPE_CHECKING:
        GUIDE_OVERVIEW: ClassVar[str]
        QUEST_DETAIL: ClassVar[str]
        center_layout: Any
        center_scroll: Any
        current_character_key: str
        current_quest_id: int | None
        current_series_by_guide: dict[str, str]
        expanded_chapters: dict[str, set[str]]
        left_layout: Any
        progress_calculator: GuideProgressCalculator | None
        quest_catalog: Any
        series_step_limits: dict[tuple[str, str], int]
        state: Any
        steps_collapsed: bool

        def _configure_detail_layout(self, guide: Guide, quest_detail: bool) -> None: ...
        @staticmethod
        def _guide_uses_steps_column(guide: Guide) -> bool: ...
        def current_guide(self) -> Guide | None: ...
        def open_quest_from_guide(self, quest_id: int) -> bool: ...
        def set_quest_completed(self, quest_id: int, completed: bool) -> None: ...
        def set_quest_group_completed(self, quest_ids: Iterable[int], completed: bool) -> None: ...
        def show_guide_overview(self, guide_id: str, preserve_scroll: bool=False) -> None: ...
        def show_quest_detail(self, quest_id: int, preserve_scroll: bool=False) -> bool: ...
        def step_completed(self, guide: Guide, step: GuideStep) -> bool: ...

    def _update_visible_quest_progress(
        self,
        guide: Guide,
        quest_ids: Iterable[int],
    ) -> None:
        ids = {
            int(value)
            for value in quest_ids
        }

        content = self.center_scroll.widget()

        if content is None:
            return

        for line in content.findChildren(QuestLine):
            step = getattr(
                line,
                "step",
                None,
            )

            if (
                step is None
                or step.step_type != "quest"
                or step.entity_id is None
                or int(step.entity_id) not in ids
            ):
                continue

            completed = bool(
                self.step_completed(
                    guide,
                    step,
                )
            )

            line.completed = completed

            state = (
                "done"
                if completed
                else "todo"
            )

            set_unity_widget_property(line, "state", state)

            title = line.findChild(
                QLabel,
                "GuideQuestLineTitle",
            )

            if title is not None:
                set_unity_widget_property(title, "state", state)

            marker = line.findChild(
                QToolButton,
                "GuideQuestState",
            )

            if marker is not None:
                marker.setText(
                    "\u2713"
                    if completed
                    else "\u25cb"
                )

                set_unity_widget_property(marker, "state", state)

    def _series_progress_title(
        self,
        guide: Guide,
        series: GuideSeries,
    ) -> str:
        heading = (
            _compact_guide_tree_title(
                guide,
                series.title,
            ).upper()
            if guide.category == "aventure"
            else _series_heading(series)
        )
        progress = self._progress_count_for_steps(
            guide,
            series.steps,
        )
        return f"{heading} — {progress.completed}/{progress.total}"

    def _update_visible_series_progress(self, guide: Guide) -> None:
        series_ref = self._selected_series_ref(guide)
        content = self.center_scroll.widget()
        if series_ref is None or content is None:
            return
        title = content.findChild(
            QLabel,
            "GuideSeriesHeaderTitle",
        )
        if title is not None:
            title.setText(
                self._series_progress_title(
                    guide,
                    series_ref[2],
                )
            )

    def select_series(self, series_id: str) -> None:
        guide = self.current_guide()
        if guide is None:
            return
        ref = self._series_ref_by_id(guide, str(series_id))
        if ref is None:
            return
        self.current_series_by_guide[guide.id] = str(series_id)
        self.expanded_chapters[guide.id] = {ref[1].id}
        self.show_guide_overview(guide.id, preserve_scroll=False)

    def _ensure_selected_series(self, guide: Guide) -> None:
        if self._selected_series_ref(guide) is not None:
            return
        first = self._first_series_for_guide(guide)
        if first is not None:
            self.current_series_by_guide[guide.id] = first.id

    def _selected_series_id(self, guide: Guide) -> str:
        self._ensure_selected_series(guide)
        return self.current_series_by_guide.get(guide.id, "")

    def _selected_series_ref(self, guide: Guide) -> tuple[GuidePart, GuideChapter, GuideSeries] | None:
        series_id = self.current_series_by_guide.get(guide.id, "")
        ref = self._series_ref_by_id(guide, series_id) if series_id else None
        if ref is not None:
            return ref
        first = self._first_series_for_guide(guide)
        if first is None:
            return None
        self.current_series_by_guide[guide.id] = first.id
        return self._series_ref_by_id(guide, first.id)

    def _series_ref_by_id(self, guide: Guide, series_id: str) -> tuple[GuidePart, GuideChapter, GuideSeries] | None:
        for part, chapter, series in self._series_refs(guide):
            if series.id == series_id:
                return part, chapter, series
        return None

    def _series_ref_for_quest(self, guide: Guide, quest_id: int) -> tuple[GuidePart, GuideChapter, GuideSeries] | None:
        for part, chapter, series in self._series_refs(guide):
            for step in series.steps:
                if step.step_type == "quest" and step.entity_id == int(quest_id):
                    return part, chapter, series
        return None

    def _series_refs(self, guide: Guide) -> list[tuple[GuidePart, GuideChapter, GuideSeries]]:
        refs: list[tuple[GuidePart, GuideChapter, GuideSeries]] = []
        for part in sorted(guide.parts, key=lambda item: (item.order, normalize_text(item.title))):
            for chapter in sorted(part.chapters, key=lambda item: (item.order, normalize_text(item.title))):
                for series in sorted(chapter.series, key=lambda item: (item.order, normalize_text(item.title))):
                    refs.append((part, chapter, series))
        return refs

    def _first_series_for_guide(self, guide: Guide) -> GuideSeries | None:
        refs = self._series_refs(guide)
        return refs[0][2] if refs else None

    def _first_series(self, part: GuidePart) -> GuideSeries | None:
        for chapter in sorted(part.chapters, key=lambda item: (item.order, normalize_text(item.title))):
            first = self._first_series_from_chapter(chapter)
            if first is not None:
                return first
        return None

    @staticmethod
    def _first_series_from_chapter(chapter: GuideChapter) -> GuideSeries | None:
        series = sorted(chapter.series, key=lambda item: (item.order, normalize_text(item.title)))
        return series[0] if series else None

    def _progress_count_for_steps(self, guide: Guide, steps: Iterable[GuideStep]) -> ProgressCount:
        return self.progress_calculator.quest_steps_progress(
            guide,
            steps,
            self.current_character_key,
        )

    def _series_id_in_part(self, part: GuidePart, series_id: str) -> bool:
        return any(series.id == series_id for chapter in part.chapters for series in chapter.series)

    def _series_id_in_chapter(self, chapter: GuideChapter, series_id: str) -> bool:
        return any(series.id == series_id for series in chapter.series)

    def _part_has_visible_children(self, part: GuidePart) -> bool:
        return any(
            self._chapter_title_useful(part, chapter)
            or any(self._series_title_useful(part, chapter, series) for series in chapter.series)
            for chapter in part.chapters
        )

    def _chapter_has_visible_series(self, part: GuidePart, chapter: GuideChapter) -> bool:
        return any(self._series_title_useful(part, chapter, series) for series in chapter.series)

    @staticmethod
    def _chapter_title_useful(part: GuidePart, chapter: GuideChapter) -> bool:
        title_key = normalize_text(chapter.title)
        if not title_key:
            return False
        if len(part.chapters) == 1 and title_key == normalize_text(part.title):
            return False
        return True

    def _quest_ids_for_steps(
        self,
        steps: Iterable[GuideStep],
    ) -> tuple[int, ...]:
        return tuple(
            dict.fromkeys(
                int(step.entity_id)
                for step in steps
                if (
                    step.step_type == "quest"
                    and step.entity_id is not None
                )
            )
        )

    def _populate_guide_left(self, guide: Guide) -> None:
        clear_layout(self.left_layout)

        if self.steps_collapsed:
            self._populate_steps_collapsed()
            return

        self.left_layout.addWidget(
            self._steps_header()
        )

        selected_series_id = (
            self._selected_series_id(guide)
        )

        for part in sorted(
            guide.parts,
            key=lambda item: (
                item.order,
                normalize_text(item.title),
            ),
        ):
            first_series = self._first_series(part)

            progress = (
                self._progress_count_for_steps(
                    guide,
                    part.steps,
                )
            )

            row = GuideStructureRow(
                _compact_guide_tree_title(
                    guide,
                    part.title,
                ),
                (
                    first_series.id
                    if first_series is not None
                    else ""
                ),
                0,
                progress,
                (
                    self._series_id_in_part(
                        part,
                        selected_series_id,
                    )
                    and not self._part_has_visible_children(
                        part
                    )
                ),
                quest_ids=self._quest_ids_for_steps(
                    part.steps
                ),
            )

            row.setToolTip(part.title)
            row.selected.connect(
                self.select_series
            )
            row.completionToggled.connect(
                self.set_quest_group_completed
            )
            self.left_layout.addWidget(row)

            for chapter in sorted(
                part.chapters,
                key=lambda item: (
                    item.order,
                    normalize_text(item.title),
                ),
            ):
                show_chapter = (
                    self._chapter_title_useful(
                        part,
                        chapter,
                    )
                )

                first_chapter_series = (
                    self._first_series_from_chapter(
                        chapter
                    )
                )

                if show_chapter:
                    progress = (
                        self._progress_count_for_steps(
                            guide,
                            chapter.steps,
                        )
                    )

                    row = GuideStructureRow(
                        _compact_guide_tree_title(
                            guide,
                            chapter.title,
                        ),
                        (
                            first_chapter_series.id
                            if first_chapter_series is not None
                            else ""
                        ),
                        1,
                        progress,
                        (
                            self._series_id_in_chapter(
                                chapter,
                                selected_series_id,
                            )
                            and not self._chapter_has_visible_series(
                                part,
                                chapter,
                            )
                        ),
                        quest_ids=self._quest_ids_for_steps(
                            chapter.steps
                        ),
                    )

                    row.setToolTip(chapter.title)
                    row.selected.connect(
                        self.select_series
                    )
                    row.completionToggled.connect(
                        self.set_quest_group_completed
                    )
                    self.left_layout.addWidget(row)

                for series in sorted(
                    chapter.series,
                    key=lambda item: (
                        item.order,
                        normalize_text(item.title),
                    ),
                ):
                    if not self._series_title_useful(
                        part,
                        chapter,
                        series,
                    ):
                        continue

                    progress = (
                        self._progress_count_for_steps(
                            guide,
                            series.steps,
                        )
                    )

                    row = GuideStructureRow(
                        _compact_guide_tree_title(
                            guide,
                            series.title,
                        ),
                        series.id,
                        2 if show_chapter else 1,
                        progress,
                        (
                            series.id
                            == selected_series_id
                        ),
                        quest_ids=self._quest_ids_for_steps(
                            series.steps
                        ),
                    )

                    row.setToolTip(series.title)
                    row.selected.connect(
                        self.select_series
                    )
                    row.completionToggled.connect(
                        self.set_quest_group_completed
                    )
                    self.left_layout.addWidget(row)

        if not guide.parts:
            self.left_layout.addWidget(
                text_label(
                    "Aucune structure locale disponible.",
                    "MutedLabel",
                )
            )

        self.left_layout.addStretch(1)

    def _steps_header(self) -> QWidget:
        header = QFrame()
        header.setObjectName("GuideStepsHeader")

        layout = QHBoxLayout(header)
        layout.setContentsMargins(0, 0, 0, 2)
        layout.setSpacing(6)

        layout.addWidget(
            section_title("\u00c9TAPES"),
            1,
        )

        button = QToolButton()
        button.setObjectName("GuideStepsCollapseButton")
        button.setText("\u2039")
        button.setFixedSize(24, 24)
        button.setFocusPolicy(Qt.NoFocus)
        button.setToolTip("R\u00e9duire la colonne")
        button.clicked.connect(
            lambda: self.set_steps_collapsed(True)
        )

        layout.addWidget(button)
        return header

    def _populate_steps_collapsed(self) -> None:
        rail = GuideCollapsedStepsRail()
        rail.expandedRequested.connect(lambda: self.set_steps_collapsed(False))
        self.left_layout.addWidget(rail, 1)

    def set_steps_collapsed(self, collapsed: bool) -> None:
        if self.steps_collapsed == bool(collapsed):
            return
        self.steps_collapsed = bool(collapsed)
        guide = self.current_guide()
        if guide is not None and self.state == self.GUIDE_OVERVIEW:
            self._configure_detail_layout(guide, False)
            if self._guide_uses_steps_column(guide):
                self._populate_guide_left(guide)
            else:
                clear_layout(self.left_layout)

    def _populate_series_quests(self, guide: Guide) -> None:
        clear_layout(self.center_layout)

        series_ref = self._selected_series_ref(
            guide
        )

        if series_ref is None:
            self.center_layout.addWidget(
                text_label(
                    "Aucune serie locale disponible.",
                    "MutedLabel",
                )
            )
            self.center_layout.addStretch(1)
            return

        _part, _chapter, series = series_ref

        header = QFrame()
        header.setObjectName("GuideSeriesHeader")

        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(
            10,
            7,
            10,
            7,
        )
        header_layout.setSpacing(8)

        title = QLabel()
        title.setObjectName(
            "GuideSeriesHeaderTitle"
        )
        title.setWordWrap(False)
        title.setText(self._series_progress_title(guide, series))
        header_layout.addWidget(title, 1)
        self.center_layout.addWidget(header)

        ordered_steps = sorted(
            series.steps,
            key=lambda item: item.order,
        )
        limit_key = (guide.id, series.id)
        visible_limit = self.series_step_limits.get(
            limit_key,
            GUIDE_SERIES_INITIAL_STEP_LIMIT,
        )
        for step in ordered_steps[:visible_limit]:
            quest = (
                self.quest_catalog.by_id.get(
                    int(step.entity_id)
                )
                if (
                    step.step_type == "quest"
                    and step.entity_id is not None
                )
                else None
            )

            line = QuestLine(
                step,
                completed=self.step_completed(
                    guide,
                    step,
                ),
                level_text=(
                    ""
                    if guide.category == "aventure"
                    else _short_quest_level(quest)
                ),
            )

            line.selected.connect(
                self.open_quest_from_guide
            )

            line.completionToggled.connect(
                self.set_quest_completed
            )

            self.center_layout.addWidget(line)

        if visible_limit < len(ordered_steps):
            remaining = len(ordered_steps) - visible_limit
            increment = min(GUIDE_SERIES_INITIAL_STEP_LIMIT, remaining)
            more = AtlasButton(f"Afficher {increment} quêtes supplémentaires")
            more.setObjectName("GuideSeriesLoadMoreButton")
            more.setToolTip(f"{remaining} quête(s) restent dans cette série")
            more.clicked.connect(
                lambda _checked=False, key=limit_key: self._show_more_series_steps(key)
            )
            self.center_layout.addWidget(more)

        self.center_layout.addStretch(1)

    def _show_more_series_steps(self, key: tuple[str, str]) -> None:
        guide = self.current_guide()
        if guide is None or key[0] != guide.id:
            return
        series_ref = self._selected_series_ref(guide)
        if series_ref is None or series_ref[2].id != key[1]:
            return
        self.series_step_limits[key] = self.series_step_limits.get(
            key,
            GUIDE_SERIES_INITIAL_STEP_LIMIT,
        ) + GUIDE_SERIES_INITIAL_STEP_LIMIT
        self._populate_series_quests(guide)

    def toggle_chapter(self, chapter_id: str) -> None:
        guide = self.current_guide()
        if guide is None:
            return
        opened = self.expanded_chapters.setdefault(guide.id, set())
        if chapter_id in opened:
            opened.clear()
        else:
            self.expanded_chapters[guide.id] = {str(chapter_id)}
        if self.state == self.QUEST_DETAIL and self.current_quest_id is not None:
            self.show_quest_detail(self.current_quest_id, preserve_scroll=True)
        else:
            self.show_guide_overview(guide.id, preserve_scroll=True)

    def step_for_quest(self, guide: Guide, quest_id: int) -> GuideStep | None:
        for step in guide.steps:
            if step.step_type == "quest" and step.entity_id == int(quest_id):
                return step
        return None

    def _ensure_chapters_initialized(self, guide: Guide) -> None:
        if guide.id in self.expanded_chapters:
            return
        selected = self._selected_series_ref(guide)
        if selected is not None:
            self.expanded_chapters[guide.id] = {selected[1].id}
            return
        first_chapter = next(
            (
                chapter
                for part in guide.parts
                for chapter in part.chapters
            ),
            None,
        )
        self.expanded_chapters[guide.id] = (
            {first_chapter.id}
            if first_chapter is not None
            else set()
        )

    @staticmethod
    def _series_title_useful(part: GuidePart, chapter: GuideChapter, series: GuideSeries) -> bool:
        title_key = normalize_text(series.title)
        if not title_key:
            return False
        hidden_keys = {normalize_text(part.title), normalize_text(chapter.title), "quetes", "quêtes"}
        if len(chapter.series) == 1 and title_key in hidden_keys:
            return False
        if len(series.steps) == 1 and normalize_text(series.steps[0].display_title) == title_key:
            return False
        return True
