"""Alignment Order tracking shown inside the matching Success details.

Extracted from ``achievements_view.py`` (Atlas V4-22) without any behaviour
change. ``AchievementsView`` inherits this mixin; every method keeps its name.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QSizePolicy, QVBoxLayout

from app.modules.encyclopedia.models.entity_ref import EntityRef
from app.ui.components import AtlasButton, AtlasComboBox
from app.ui.unity_skin import apply_unity_panel_shadow

if TYPE_CHECKING:
    from app.modules.encyclopedia.models.achievement import Achievement
    from app.modules.encyclopedia.providers import QuestProvider
    from app.modules.encyclopedia.services import AchievementProgressService, QuestProgressService


def _alignment_order_achievement_ranks() -> dict[int, int]:
    from app.modules.encyclopedia.achievement_catalog_policy import (
        ALIGNMENT_ORDER_ACHIEVEMENT_RANKS,
    )

    return ALIGNMENT_ORDER_ACHIEVEMENT_RANKS


def _alignment_guide_ids() -> dict[str, str]:
    from app.modules.encyclopedia.achievement_catalog_policy import ALIGNMENT_GUIDE_IDS

    return ALIGNMENT_GUIDE_IDS


def _order_quest_ids() -> dict[str, dict[str, tuple[int, ...]]]:
    # guide_path_profiles carries the whole Dofus route catalogue. The Success
    # catalogue only needs this tiny alignment table after an alignment detail
    # is explicitly opened, never for the normal Success list.
    from app.modules.encyclopedia.achievement_catalog_policy import (
        ALIGNMENT_ORDER_QUEST_IDS,
    )

    return ALIGNMENT_ORDER_QUEST_IDS


def _achievement_entity_row_type():
    from app.modules.encyclopedia.widgets.achievement_entity_section import AchievementEntityRow

    return AchievementEntityRow


class AchievementAlignmentMixin:
    """Choose one Order and project its five quests on the Success objectives."""

    if TYPE_CHECKING:
        quest_provider: QuestProvider
        progress_service: AchievementProgressService
        quest_progress_service: QuestProgressService
        character_key: str

        def open_guide(self, guide_id: str) -> bool: ...
        def open_quest_in_quests(self, quest_id: int) -> bool: ...
        def sync_automatic_progress(self) -> bool: ...
        def refresh_completion_styles(self) -> None: ...
        def show_current_achievement(self) -> None: ...

    def build_alignment_order_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("AchievementAlignmentPanel")
        apply_unity_panel_shadow(panel)
        panel.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(9, 8, 9, 8)
        layout.setSpacing(6)

        title = QLabel("ORDRE D'ALIGNEMENT")
        title.setObjectName("PanelTitle")
        layout.addWidget(title)
        help_label = QLabel(
            "Choisissez une seule branche. Le suivi affiche uniquement les cinq quêtes de cet Ordre, dans leur ordre réel."
        )
        help_label.setObjectName("MutedLabel")
        help_label.setWordWrap(True)
        layout.addWidget(help_label)

        combo = AtlasComboBox()
        combo.setObjectName("AchievementAlignmentOrderCombo")
        # Keep the same content-driven width as the Dev UI reference.
        # The popup can show full order names even if the panel is narrow.
        combo.addItem("Choisir un Ordre...", None)
        order_quest_ids = _order_quest_ids()
        for side, orders in order_quest_ids.items():
            city = "Bonta" if side == "bonta" else "Brâkmar"
            for order_name in orders:
                combo.addItem(f"{city} · {order_name}", (side, order_name))
        choice = self.valid_alignment_choice()
        if choice is not None:
            for index in range(1, combo.count()):
                if combo.itemData(index) == choice:
                    combo.setCurrentIndex(index)
                    break
        combo.currentIndexChanged.connect(lambda _index: self.on_alignment_choice_changed(combo.currentData()))
        layout.addWidget(combo)

        if choice is None:
            missing = QLabel("Aucune branche n'est comptée tant qu'un Ordre n'est pas sélectionné.")
            missing.setObjectName("MutedLabel")
            missing.setWordWrap(True)
            layout.addWidget(missing)
            self.add_alignment_guide_button(layout, "bonta")
            self.add_alignment_guide_button(layout, "brakmar")
            return panel

        side, order_name = choice
        self.add_alignment_guide_button(layout, side)

        quest_ids = order_quest_ids[side][order_name]
        done = 0
        for rank, quest_id in enumerate(quest_ids, 1):
            quest = self.quest_provider.get_quest(int(quest_id))
            if quest is None:
                continue
            completed = self.quest_progress_service.is_quest_completed(self.character_key, int(quest_id))
            done += int(completed)
            marker = "✓" if completed else "○"
            link = _achievement_entity_row_type()(EntityRef("quest", int(quest_id), f"{marker} Rang {rank} · {quest.name}"))
            link.entityActivated.connect(self.on_alignment_quest_activated)
            layout.addWidget(link)
        progress = QLabel(f"Progression de l'Ordre · {done} / 5 quêtes")
        progress.setObjectName("MutedLabel")
        layout.addWidget(progress)
        return panel

    def add_alignment_guide_button(self, layout: QVBoxLayout, side: str) -> None:
        city = "Bonta" if side == "bonta" else "Brâkmar"
        guide_button = AtlasButton(
            f"Ouvrir le Guide Alignement {city}", variant="guide_breadcrumb"
        )
        guide_button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        guide_button.clicked.connect(
            lambda _checked=False, guide_id=_alignment_guide_ids()[side]: self.open_guide(guide_id)
        )
        layout.addWidget(guide_button, 0, Qt.AlignLeft)

    def valid_alignment_choice(self) -> tuple[str, str] | None:
        choice = self.progress_service.alignment_order_choice(self.character_key)
        if choice is None:
            return None
        side, order_name = choice
        if order_name not in _order_quest_ids().get(side, {}):
            return None
        return side, order_name

    def alignment_tracking_overrides(
        self,
        achievement: Achievement,
    ) -> tuple[dict[int, bool], set[int], dict[int, EntityRef], dict[int, str]]:
        rank = _alignment_order_achievement_ranks().get(achievement.id)
        if rank is None:
            return {}, set(), {}, {}
        rank_objective = next(
            (
                objective
                for objective in achievement.objectives
                if str(objective.objective_type).casefold() == "critère pr"
            ),
            None,
        )
        if rank_objective is None:
            return {}, set(), {}, {}

        objective_id = int(rank_objective.id)
        readonly = {objective_id}
        choice = self.valid_alignment_choice()
        if choice is None:
            return (
                {objective_id: False},
                readonly,
                {},
                {objective_id: f"{rank_objective.text} · choisissez un Ordre"},
            )

        side, order_name = choice
        quest_id = int(_order_quest_ids()[side][order_name][rank - 1])
        quest = self.quest_provider.get_quest(quest_id)
        if quest is None:
            return {objective_id: False}, readonly, {}, {}
        completed = self.quest_progress_service.is_quest_completed(self.character_key, quest_id)
        return (
            {objective_id: completed},
            readonly,
            {objective_id: EntityRef("quest", quest_id, quest.name)},
            {objective_id: f"{rank_objective.text} · {quest.name}"},
        )

    def on_alignment_choice_changed(self, choice: object) -> None:
        if choice is None:
            self.progress_service.clear_alignment_order_choice(self.character_key)
            self.sync_automatic_progress()
            self.refresh_completion_styles()
            self.show_current_achievement()
            return
        if not isinstance(choice, tuple) or len(choice) != 2:
            return
        side, order_name = str(choice[0]), str(choice[1])
        if order_name not in _order_quest_ids().get(side, {}):
            return
        self.progress_service.set_alignment_order_choice(self.character_key, side, order_name)
        self.sync_automatic_progress()
        self.refresh_completion_styles()
        self.show_current_achievement()

    def effective_quest_refs(self, achievement: Achievement) -> tuple[EntityRef, ...]:
        rank = _alignment_order_achievement_ranks().get(achievement.id)
        if rank is None:
            return achievement.resolved_linked_quests
        choice = self.valid_alignment_choice()
        if choice is None:
            return ()
        side, order_name = choice
        quest_ids = _order_quest_ids()[side][order_name]
        quest_id = int(quest_ids[rank - 1])
        quest = self.quest_provider.get_quest(quest_id)
        if quest is None:
            return ()
        return (EntityRef("quest", quest_id, quest.name),)

    def on_alignment_quest_activated(self, entity_type: str, entity_id: object) -> None:
        if str(entity_type) == "quest":
            self.open_quest_in_quests(entity_id)
