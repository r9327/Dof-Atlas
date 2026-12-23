"""Right column of an opened guide: prerequisites, items and rewards.

Extracted from ``guides_view.py`` (Atlas V4-26) without any behaviour change.
``GuidesView`` inherits this mixin; every method keeps its name.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Any, ClassVar
from PySide6.QtWidgets import (
    QWidget,
)
from app.modules.encyclopedia.models import Guide, GuideChapter, GuidePart, GuideSeries, GuideStep
from app.modules.encyclopedia.providers import AchievementProvider
from app.modules.encyclopedia.services import (
    LinkService,
    QuestGraphService,
)
from app.modules.encyclopedia.widgets.dashboard import FixedColumnSplitter
from app.core.text import normalize_key as normalize_text
from app.ui.components import (
    AtlasButton, AtlasPanelToggle, atlas_prerequisite_row,
)
from app.modules.encyclopedia.views.guide_detail_rows import (
    CollapsibleInfoSection,
)
from app.modules.encyclopedia.views.guide_detail_widgets import (
    activity_chip_grid,
    clear_layout,
    hidden_label,
    info_section,
    prerequisite_row,
    progress_summary,
    reward_row,
    text_label,
)
from app.modules.encyclopedia.views.guide_image_widgets import (
    _single_shot,
)
from app.modules.encyclopedia.views.guide_quest_vm_access import item_row
from app.modules.encyclopedia.views.guide_quest_vm_access import (
    _vm_call,
    clean_requirement_line,
    clean_text,
    guide_activities,
    guide_items,
    guide_rewards,
    quest_rewards,
    reward_label,
)


if TYPE_CHECKING:
    from app.modules.encyclopedia.services.guide_quest_view_model import (
        DisplayReward,
    )

GUIDE_OVERVIEW_REWARD_LIMIT = 12


class GuidesInfoMixin:
    """Right column of an opened guide: prerequisites, items and rewards."""

    if TYPE_CHECKING:
        GUIDE_OVERVIEW: ClassVar[str]
        _right_panel_collapsed: bool
        _right_panel_rendered_guide_id: str
        _right_panel_saved_width: int
        _right_panel_scroll_position: int
        _selected_series_rewards_truncated: bool
        achievement_provider: AchievementProvider
        center_panel: Any
        current_guide_id: str | None
        detail_page: Any
        graph: QuestGraphService | None
        guide_prerequisites_expanded: dict[str, bool]
        link_service: LinkService
        quest_catalog: Any
        right_layout: Any
        right_panel: Any
        right_panel_scroll_positions: dict[str, int]
        right_panel_toggle: AtlasPanelToggle
        right_scroll: Any
        splitter: FixedColumnSplitter
        state: Any

        def _quest_ids_for_steps(self, steps: Iterable[GuideStep]) -> tuple[int, ...]: ...
        def _selected_series_ref(self, guide: Guide) -> tuple[GuidePart, GuideChapter, GuideSeries] | None: ...
        def _set_classic_splitter_sizes(self, left_width: int, center_min_width: int) -> None: ...
        def guide_progress_tuple(self, guide) -> tuple[int, int, str]: ...
        def open_prerequisite_from_guide(self, quest_id: int) -> bool: ...

    def _remember_right_panel_scroll(self) -> None:
        if (
            self.detail_page is None
            or self.state != self.GUIDE_OVERVIEW
            or not self.current_guide_id
            or self.current_guide_id != self._right_panel_rendered_guide_id
        ):
            return
        if self._right_panel_collapsed:
            position = self._right_panel_scroll_position
        else:
            position = self.right_scroll.verticalScrollBar().value()
        self.right_panel_scroll_positions[self.current_guide_id] = position

    def _toggle_right_panel(self) -> None:
        """Explicit right-column rail: preserve width and scroll across guides."""
        sizes = self.splitter.sizes()
        if not self._right_panel_collapsed:
            if len(sizes) == 3 and sizes[2] > 0:
                self._right_panel_saved_width = max(220, sizes[2])
            self._right_panel_scroll_position = self.right_scroll.verticalScrollBar().value()
            if self.current_guide_id:
                self.right_panel_scroll_positions[self.current_guide_id] = self._right_panel_scroll_position
            self._right_panel_collapsed = True
        else:
            self._right_panel_collapsed = False
        self._apply_right_panel_visibility()

    def _apply_right_panel_visibility(self) -> None:
        hidden = self._right_panel_collapsed
        self.right_panel.setMinimumWidth(0 if hidden else 220)
        self.right_panel.setVisible(not hidden)
        self.right_panel_toggle.set_collapsed(hidden)
        sizes = self.splitter.sizes()
        if len(sizes) == 3:
            self._set_classic_splitter_sizes(sizes[0], self.center_panel.minimumWidth())
        if not hidden:
            position = self.right_panel_scroll_positions.get(
                self.current_guide_id or "", 0
            )
            _single_shot(
                self, 0,
                lambda value=position: self.right_scroll.verticalScrollBar().setValue(value),
            )

    def _selected_series_rewards(
        self,
        guide: Guide,
    ) -> list[DisplayReward]:
        self._selected_series_rewards_truncated = False
        series_ref = self._selected_series_ref(guide)

        if series_ref is None:
            return []

        _part, _chapter, series = series_ref

        rewards: list[DisplayReward] = []
        seen: set[tuple[str, str]] = set()

        for step in sorted(
            series.steps,
            key=lambda item: item.order,
        ):
            if (
                step.step_type != "quest"
                or step.entity_id is None
            ):
                continue

            quest = self.quest_catalog.by_id.get(
                int(step.entity_id)
            )

            if quest is None:
                continue

            achievements = self._achievement_rewards_for_quest(quest)

            for reward in quest_rewards(
                quest,
                achievements,
            ):
                key = (
                    reward_label(reward),
                    str(
                        getattr(
                            reward,
                            "image_path",
                            "",
                        )
                        or ""
                    ),
                )

                if key in seen:
                    continue

                seen.add(key)
                if len(rewards) >= GUIDE_OVERVIEW_REWARD_LIMIT:
                    self._selected_series_rewards_truncated = True
                    return rewards
                rewards.append(reward)

        return rewards

    def _achievement_rewards_for_quest(self, quest) -> tuple:
        return tuple(self.achievement_provider.get_by_quest(int(quest.id)))

    def _populate_guide_info(self, guide: Guide) -> None:
        clear_layout(self.right_layout)
        self.right_layout.addWidget(hidden_label("Informations du guide"))

        completed, total, _state = self.guide_progress_tuple(guide)
        self.right_layout.addWidget(info_section("PROGRESSION", [progress_summary(completed, total)]))

        prereq_entries = self._guide_prerequisite_entries(guide)
        if prereq_entries:
            expanded = self.guide_prerequisites_expanded.get(guide.id, False)
            section = CollapsibleInfoSection(
                "PRÉREQUIS",
                str(len(prereq_entries)),
                "neutral",
                expanded,
                lambda rows=tuple(prereq_entries): [
                    self._guide_prerequisite_row(*row) for row in rows
                ],
            )
            section.toggled.connect(
                lambda value, guide_id=guide.id: self.guide_prerequisites_expanded.__setitem__(guide_id, value)
            )
            self.right_layout.addWidget(section)

        items = guide_items(guide)
        if items:
            self.right_layout.addWidget(info_section("OBJETS NÉCESSAIRES", [item_row(item) for item in items]))

        activities = guide_activities(guide)
        if activities:
            self.right_layout.addWidget(info_section("INFO QUÊTE", [activity_chip_grid(activities)]))

        if guide.category == "aventure":
            rewards = self._selected_series_rewards(guide)
        else:
            # The build has already aggregated rewards from every Quest in
            # this Guide. Without this snapshot the overview resolves hundreds
            # of rich Quest records on the Qt thread (4s+ for alignments).
            # Development/custom data and invalid bundles retain exact legacy
            # behavior instead of silently showing incomplete rewards.
            from app.modules.encyclopedia.services.guide_prebuilt_rewards import (
                cached_rewards,
            )
            rewards = cached_rewards(guide)
            if rewards is None:
                rewards = guide_rewards(
                    guide,
                    self.achievement_provider,
                    (
                        self.quest_catalog.by_id[quest_id]
                        for quest_id in self._quest_ids_for_steps(guide.required_steps)
                        if quest_id in self.quest_catalog.by_id
                    ),
                )

        if rewards:
            reward_widgets = [reward_row(reward) for reward in rewards]
            if self._selected_series_rewards_truncated:
                reward_widgets.append(
                    text_label(
                        "Ouvrez une quête pour consulter toutes ses récompenses.",
                        "MutedLabel",
                    )
                )
            self.right_layout.addWidget(
                info_section(
                    "R\u00c9COMPENSES",
                    reward_widgets,
                )
            )

        self.right_layout.addStretch(1)

    def _guide_prerequisite_entries(
        self, guide: Guide,
    ) -> list[tuple[str, int | None, int | None]]:
        """List actual external requirements, preferring explicitly required Succès.

        Do not infer a Success requirement merely because a quest participates
        in a linked achievement. Only a declared achievement prerequisite
        authorizes suppressing constituent quest names.
        """
        rows: list[tuple[str, int | None, int | None]] = []
        seen: set[str] = set()
        seen_entities: set[tuple[str, int]] = set()
        guide_keys = {
            (step.step_type, int(step.entity_id))
            for step in guide.steps if step.entity_id is not None
        }
        success_refs = [
            ref
            for step in guide.steps
            for ref in step.prerequisites
            if ref.entity_type == "achievement"
            and (ref.entity_type, int(ref.entity_id)) not in guide_keys
        ]
        covered_quests: set[int] = set()
        getter = getattr(self.achievement_provider, "get_by_id", None)

        def add(
            text: str, quest_id: int | None = None, success_id: int | None = None,
        ) -> None:
            clean = clean_requirement_line(text)
            key = normalize_text(clean)
            entity_key = (
                ("quest", int(quest_id)) if quest_id is not None
                else ("achievement", int(success_id)) if success_id is not None
                else None
            )
            if not clean or key in seen or entity_key in seen_entities:
                return
            seen.add(key)
            if entity_key is not None:
                seen_entities.add(entity_key)
            rows.append((clean, quest_id, success_id))

        for ref in success_refs:
            success_id = int(ref.entity_id)
            success = getter(success_id) if callable(getter) else None
            label = str(getattr(success, "name", "") or ref.label)
            add(label, success_id=success_id)
            # Only use explicit achievement-to-quest relations to omit
            # redundant quest prerequisites; never guess from quest titles.
            if guide.category == "dofus" and success is not None:
                links = (
                    tuple(getattr(success, "linked_quests", ()) or ())
                    + tuple(getattr(success, "resolved_linked_quests", ()) or ())
                )
                for link in links:
                    if getattr(link, "entity_type", "") == "quest":
                        covered_quests.add(int(link.entity_id))

        for step in guide.steps:
            for ref in step.prerequisites:
                if ref.entity_type == "achievement":
                    continue
                if (ref.entity_type, ref.entity_id) in guide_keys:
                    continue
                quest_id = int(ref.entity_id) if ref.entity_type == "quest" else None
                if quest_id in covered_quests:
                    continue
                add(ref.label, quest_id=quest_id)

        first_quest = next(
            (
                step for step in guide.steps
                if step.step_type == "quest" and step.entity_id is not None
                and step.counts_for_completion
            ),
            None,
        )
        if first_quest is not None:
            quest = self.quest_catalog.by_id.get(int(first_quest.entity_id))
            if quest is not None:
                for line in quest.prerequisites:
                    quest_id = self._quest_id_from_requirement_line(line)
                    if quest_id not in covered_quests:
                        add(line, quest_id=quest_id)
            if self.graph is not None:
                for quest_id in self.graph.previous_ids(int(first_quest.entity_id)):
                    if quest_id in guide.quest_ids or int(quest_id) in covered_quests:
                        continue
                    record = self.quest_catalog.by_id.get(int(quest_id))
                    if record is not None:
                        add(record.name, quest_id=int(quest_id))

        # The section is already collapsible. An arbitrary [:8] cap silently
        # hid required conditions and prevented players from checking them.
        return rows

    def _quest_id_from_requirement_line(self, line: str) -> int | None:
        return _vm_call("resolve_quest_requirement", line, self.quest_catalog, owner=self)

    def _guide_prerequisite_row(
        self, text: str, quest_id: int | None, success_id: int | None = None,
    ) -> QWidget:
        if quest_id is None and success_id is None:
            return prerequisite_row(text, None)
        button = AtlasButton(
            clean_text(text),
            variant="guide_achievement_link" if success_id is not None else "guide_quest_link",
        )
        if success_id is not None:
            button.setToolTip("Ouvrir ce succès")
            button.clicked.connect(
                lambda _checked=False, sid=int(success_id):
                self.link_service.navigate_to_entity(
                    "achievement", sid, source="guide_prerequisite",
                )
            )
        else:
            button.setToolTip("Ouvrir cette quête")
            button.clicked.connect(
                lambda _checked=False, qid=int(quest_id):
                self.open_prerequisite_from_guide(qid)
            )
        return atlas_prerequisite_row(button)
