"""Quest and guide progress shown and edited from the Guides tab.

Extracted from ``guides_view.py`` (Atlas V4-26) without any behaviour change.
``GuidesView`` inherits this mixin; every method keeps its name.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Any, ClassVar
from pathlib import Path
from app.core.character_identity import is_character_key
from app.core.file_stamp import mtime_ctime_size_stamp_or_zero
from app.modules.encyclopedia.models import Guide, GuideStep
from app.modules.encyclopedia.providers import AchievementProvider, GuideProvider
from app.modules.encyclopedia.services import (
    AchievementProgressService,
    GuideProgressCalculator,
    GuideProgressService,
    QuestProgressService,
)
from app.modules.encyclopedia.views.guide_progress_presentation import guide_progress_state
from app.modules.encyclopedia.views.guide_image_widgets import (
    _single_shot,
)
from app.modules.encyclopedia.views.guide_titles import GUIDE_ULTIME_LEGACY_ID


if TYPE_CHECKING:
    from app.modules.encyclopedia.views.shared_manual_guide_view import SharedGuideManualView



class GuidesProgressMixin:
    """Quest and guide progress shown and edited from the Guides tab."""

    if TYPE_CHECKING:
        GUIDE_OVERVIEW: ClassVar[str]
        QUEST_DETAIL: ClassVar[str]
        _external_progress_signature: tuple[object, ...] | None
        _home_progress_cache: dict[str, tuple[int, int, str]]
        _runtime_ready: bool
        achievement_progress_service: AchievementProgressService
        achievement_provider: AchievementProvider
        current_character_key: str
        current_guide_id: str | None
        current_quest_id: int | None
        guide_progress_service: GuideProgressService
        guide_ultime_view: SharedGuideManualView | None
        guides: list[Guide]
        left_scroll: Any
        progress_calculator: GuideProgressCalculator | None
        provider: GuideProvider
        quest_progress: Any
        quest_progress_service: QuestProgressService
        right_scroll: Any
        state: Any

        def _ensure_home_progress_cache(self) -> None: ...
        def _ensure_progress_runtime(self) -> None: ...
        def _populate_guide_info(self, guide: Guide) -> None: ...
        def _populate_guide_left(self, guide: Guide) -> None: ...
        def _refresh_guide_ultime_home_labels(self) -> None: ...
        def _render_header(self, guide: Guide, quest=None) -> None: ...
        def _update_visible_quest_progress(self, guide: Guide, quest_ids: Iterable[int]) -> None: ...
        def _update_visible_series_progress(self, guide: Guide) -> None: ...
        def current_guide(self) -> Guide | None: ...
        def refresh_home(self) -> None: ...
        def show_guide_overview(self, guide_id: str, preserve_scroll: bool=False) -> None: ...
        def show_quest_detail(self, quest_id: int, preserve_scroll: bool=False) -> bool: ...

    def _sync_achievement_progress(self) -> bool:
        if not is_character_key(self.current_character_key):
            return False
        return self.achievement_progress_service.sync_from_quest_progress(
            self.current_character_key,
            self.achievement_provider,
            self.quest_progress_service,
            self.provider,
        )

    def _refresh_external_progress_standard(self) -> None:
        if not self._runtime_ready:
            return
        self.quest_progress = self.quest_progress_service.reload()
        self.guides = self.provider.load_all()
        self._sync_achievement_progress()
        self.refresh_home()
        if self.current_guide_id and self.current_quest_id is not None:
            self.show_quest_detail(self.current_quest_id, preserve_scroll=True)
        elif self.current_guide_id:
            self.show_guide_overview(self.current_guide_id, preserve_scroll=True)

    def step_completed(self, guide: Guide, step: GuideStep) -> bool:
        return self.progress_calculator.step_completed(guide, step, self.current_character_key)

    def set_manual_step(self, guide_id: str, step_id: str, completed: bool) -> None:
        self.guide_progress_service.set_manual_step_completed(
            self.current_character_key,
            str(guide_id),
            str(step_id),
            bool(completed),
        )

    def set_quest_completed(
        self,
        quest_id: int,
        completed: bool,
    ) -> None:
        guide = self.current_guide()

        left_position = (
            self.left_scroll
            .verticalScrollBar()
            .value()
        )

        right_position = (
            self.right_scroll
            .verticalScrollBar()
            .value()
        )

        self.quest_progress_service.set_quest_completed(
            self.current_character_key,
            int(quest_id),
            bool(completed),
        )

        self.quest_progress = (
            self.quest_progress_service.reload()
        )
        self._sync_achievement_progress()

        if guide is None:
            return

        if self.state == self.GUIDE_OVERVIEW:
            self._update_visible_quest_progress(
                guide,
                (int(quest_id),),
            )

            self._update_visible_series_progress(guide)

            self._populate_guide_left(
                guide
            )

            self._render_header(guide)

            self._populate_guide_info(
                guide
            )

            def restore_side_scrolls() -> None:
                left_bar = (
                    self.left_scroll
                    .verticalScrollBar()
                )

                right_bar = (
                    self.right_scroll
                    .verticalScrollBar()
                )

                left_bar.setValue(
                    min(
                        left_position,
                        left_bar.maximum(),
                    )
                )

                right_bar.setValue(
                    min(
                        right_position,
                        right_bar.maximum(),
                    )
                )

            _single_shot(
                self,
                0,
                restore_side_scrolls,
            )

            _single_shot(
                self,
                50,
                restore_side_scrolls,
            )

            return

        if (
            self.state == self.QUEST_DETAIL
            and self.current_quest_id is not None
        ):
            self.show_quest_detail(
                self.current_quest_id,
                preserve_scroll=True,
            )

    def on_shared_quest_progress_changed(self, quest_id: int) -> None:
        self.quest_progress = self.quest_progress_service.reload()
        self._sync_achievement_progress()
        guide = self.current_guide()
        if guide is not None:
            self._update_visible_quest_progress(guide, (int(quest_id),))
            self._render_header(guide)
            if self.state == self.GUIDE_OVERVIEW:
                self._update_visible_series_progress(guide)
                self._populate_guide_left(guide)
                self._populate_guide_info(guide)

    def _guide_progress_tuple_uncached(self, guide: Guide) -> tuple[int, int, str]:
        self._ensure_progress_runtime()
        compact_quest_ids = getattr(self.provider, "progress_quest_ids_for", None)
        if callable(compact_quest_ids):
            progress = self.progress_calculator.quest_ids_progress(
                guide.id,
                compact_quest_ids(guide.id),
                self.current_character_key,
            )
        else:
            progress = self.progress_calculator.guide_progress(
                guide,
                self.current_character_key,
            )
        return progress.completed, progress.total, self._state(progress.completed, progress.total)

    def guide_state(self, guide: Guide) -> str:
        return self.guide_progress_tuple(guide)[2]

    @staticmethod
    def _state(completed: int, total: int) -> str:
        return guide_progress_state(completed, total)

    @staticmethod
    def _progress_file_stamp(path: Path) -> tuple[int, int, int]:
        return mtime_ctime_size_stamp_or_zero(path)

    def _current_external_progress_signature(self) -> tuple[object, ...]:
        return (
            self.current_character_key,
            self._progress_file_stamp(Path(self.quest_progress_service.path)),
            self._progress_file_stamp(Path(self.achievement_progress_service.path)),
            self._progress_file_stamp(Path(self.guide_progress_service.path)),
        )

    def _external_progress_changed(self) -> bool:
        signature = self._current_external_progress_signature()
        return signature != self._external_progress_signature

    def _mark_external_progress_refreshed(self) -> None:
        self._external_progress_signature = self._current_external_progress_signature()

    def guide_progress_tuple(self, guide) -> tuple[int, int, str]:
        self._ensure_home_progress_cache()
        guide_id = str(getattr(guide, "id", ""))
        cached = self._home_progress_cache.get(guide_id)
        if cached is not None:
            return cached
        progress = self._guide_progress_tuple_uncached(guide)
        self._home_progress_cache[guide_id] = progress
        return progress

    def set_quest_group_completed(
        self,
        quest_ids: Iterable[int],
        completed: bool,
    ) -> None:
        ids = tuple(dict.fromkeys(int(value) for value in quest_ids))
        if not ids:
            return

        guide = self.current_guide()
        left_position = self.left_scroll.verticalScrollBar().value()
        right_position = self.right_scroll.verticalScrollBar().value()

        # One authoritative batch mutation replaces the legacy scalar loop that
        # reloaded and rewrote the entire progress JSON once per quest.
        self.quest_progress_service.set_quests_completed(
            self.current_character_key,
            ids,
            bool(completed),
        )
        self.quest_progress = self.quest_progress_service.progress
        self._sync_achievement_progress()
        self._mark_external_progress_refreshed()

        if guide is None:
            return

        if self.state == self.GUIDE_OVERVIEW:
            self._update_visible_quest_progress(guide, ids)
            self._update_visible_series_progress(guide)
            self._populate_guide_left(guide)
            self._render_header(guide)
            self._populate_guide_info(guide)

            def restore_side_scrolls() -> None:
                left_bar = self.left_scroll.verticalScrollBar()
                right_bar = self.right_scroll.verticalScrollBar()
                left_bar.setValue(min(left_position, left_bar.maximum()))
                right_bar.setValue(min(right_position, right_bar.maximum()))

            _single_shot(self, 0, restore_side_scrolls)
            _single_shot(self, 50, restore_side_scrolls)
            return

        if self.state == self.QUEST_DETAIL and self.current_quest_id is not None:
            self.show_quest_detail(self.current_quest_id, preserve_scroll=True)

    def refresh_external_progress(self) -> None:
        if not self._external_progress_changed():
            return
        if self.current_guide_id != GUIDE_ULTIME_LEGACY_ID:
            self._refresh_external_progress_standard()
            if self.guide_ultime_view is not None:
                self.guide_ultime_view.refresh_external_progress()
            self._mark_external_progress_refreshed()
            return
        self.quest_progress = self.quest_progress_service.reload()
        self.guide_progress_service.reload()
        self._sync_achievement_progress()
        self._refresh_guide_ultime_home_labels()
        if self.guide_ultime_view is not None:
            self.guide_ultime_view.refresh_external_progress()
        self._mark_external_progress_refreshed()

    def _on_guide_ultime_quest_progress_changed(self, quest_id: int) -> None:
        self.quest_progress = self.quest_progress_service.reload()
        self._sync_achievement_progress()
        self._refresh_guide_ultime_home_labels()
        if self.guide_ultime_view is not None:
            self.guide_ultime_view.refresh(reset_to_active=False)
        self._mark_external_progress_refreshed()
