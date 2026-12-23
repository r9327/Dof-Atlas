"""Shared widget builders for guide and quest detail pages."""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from html import escape
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from app.ui.guide_glyphs import atlas_icon
from app.core.map_coordinates import BRACKETED_POSITION_RE as TRAVEL_COORD_RE
from app.core.map_coordinates import (
    DOCUMENTARY_POSITION_RE, travel_command_from_link,
)
from app.core.text import normalize_key as normalize_text
from app.ui.components import (
    AtlasButton, atlas_prerequisite_row, clear_unity_widget_layout, configure_unity_progress_bar,
)
from app.ui.entity_link_roles import entity_link_markup
from app.ui.theme import PALETTE, render_theme_template
from app.modules.encyclopedia.views.guide_image_widgets import SolutionImageLabel
from app.modules.encyclopedia.views.guide_titles import _display_quest_level_text
from app.modules.encyclopedia.views.guide_quest_vm_access import (
    DisplaySolutionBlock,
    _vm_call,
    clean_text,
    quest_solution_blocks,
    reward_label,
)

if TYPE_CHECKING:
    from app.modules.encyclopedia.services.guide_quest_view_model import DisplayReward, SolutionStep


def hidden_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("GuideCompatLabel")
    label.setVisible(False)
    return label


def info_section(title: str, widgets: list[QWidget]) -> QWidget:
    section = QFrame()
    section.setObjectName("GuideInfoSection")
    layout = QVBoxLayout(section)
    layout.setContentsMargins(0, 8, 0, 8)
    layout.setSpacing(6)
    legacy_titles = {
        "PRÉREQUIS": "Prérequis",
        "OBJETS NÉCESSAIRES": "Objets nécessaires",
        "INFO QUÊTE": "Info quête",
        "RÉCOMPENSES": "Récompenses",
    }
    legacy = legacy_titles.get(title)
    if legacy:
        layout.addWidget(hidden_label(legacy))
    layout.addWidget(section_title(title))
    for widget in widgets:
        layout.addWidget(widget)
    return section


def progress_summary(completed: int, total: int) -> QWidget:
    row = QFrame()
    row.setObjectName("GuideProgressSummary")
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)

    bar = configure_unity_progress_bar(
        QProgressBar(), object_name="GuideTinyProgress", maximum=max(1, total),
        height_role="progress_secondary",
    )
    bar.setValue(min(completed, total) if total else 0)
    layout.addWidget(bar, 1)

    label = QLabel(f"{completed} / {total}" if total else "0 / 0")
    label.setObjectName("GuideProgressText")
    label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    layout.addWidget(label)
    return row


def prerequisite_row(text: str, done: bool | None) -> QWidget:
    return atlas_prerequisite_row(text_label(text, "GuideInfoLine"), done)


def activity_chip_grid(labels: Iterable[str]) -> QWidget:
    container = QFrame()
    container.setObjectName("GuideActivityGrid")
    grid = QGridLayout(container)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setHorizontalSpacing(6)
    grid.setVerticalSpacing(6)
    for index, label in enumerate(labels):
        chip = QFrame()
        chip.setObjectName("GuideActivityChip")
        chip_layout = QHBoxLayout(chip)
        chip_layout.setContentsMargins(6, 3, 7, 3)
        chip_layout.setSpacing(5)
        icon = icon_label(atlas_icon(activity_icon_key(label)), "GuideInfoIcon", 18, 14)
        chip_layout.addWidget(icon)
        text = QLabel(label)
        text.setObjectName("GuideActivityText")
        text.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        chip_layout.addWidget(text)
        grid.addWidget(chip, index // 2, index % 2)
    return container


def clear_layout(layout) -> None:
    clear_unity_widget_layout(layout, recursive=True)


def panel_title(text: str, object_name: str = "PanelTitle") -> QLabel:
    label = QLabel(text)
    label.setObjectName(object_name)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return label


def section_title(text: str) -> QLabel:
    return panel_title(text, "GuideInfoSectionTitle")


def text_label(text: str, object_name: str = "GuideInfoLine") -> QLabel:
    raw = str(text or "")
    has_position = DOCUMENTARY_POSITION_RE.search(raw) is not None
    label = QLabel(linkify_travel_text(raw) if has_position else raw)
    label.setObjectName(object_name)
    label.setWordWrap(True)
    if has_position:
        label.setTextFormat(Qt.RichText)
        label.setTextInteractionFlags(Qt.TextBrowserInteraction)
        label.setOpenExternalLinks(False)
        label.linkActivated.connect(copy_travel_link)
    else:
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return label


def linkify_travel_text(text: str) -> str:
    escaped = escape(str(text or ""))

    def replace(match: re.Match[str]) -> str:
        if match.group(3):
            return f"<b>{match.group(0)}</b>"
        command = _vm_call("travel_command", match.group(0))
        if not command:
            return match.group(0)
        coordinates = command.removeprefix("/travel ")
        return entity_link_markup(
            f"[{coordinates}]", "position", f"atlas-travel:{coordinates}", PALETTE,
        )

    return DOCUMENTARY_POSITION_RE.sub(replace, escaped)


def copy_travel_link(href: str) -> None:
    command = travel_command_from_link(href)
    if command:
        QApplication.clipboard().setText(command)


def solution_block_widget(block: DisplaySolutionBlock) -> QWidget:
    if block.block_type == "image" and block.image_path and Path(block.image_path).exists():
        container = QFrame()
        container.setObjectName("QuestSolutionImageBlock")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 6, 0, 6)
        layout.setSpacing(4)
        layout.addWidget(SolutionImageLabel(block.image_path, block.caption), 0, Qt.AlignHCenter)
        return container
    if block.block_type == "image":
        # A path referenced by the source is not proof that the actual
        # image ships with this build. Never silently render a blank row.
        label = "Image locale indisponible"
        if block.caption:
            label += f" : {block.caption}"
        return text_label(label, "MutedLabel")
    if block.block_type == "heading":
        return text_label(block.content.rstrip(":"), "QuestSolutionStepTitle")
    object_name = "QuestSolutionCombat" if block.block_type == "combat" else "QuestSolutionDescription"
    return text_label(block.content, object_name)


def quest_solution_document_widgets(
    quest, *, omit_first_image_path: str = "",
    source_blocks: tuple[DisplaySolutionBlock, ...] | None = None,
    fallback_steps: tuple[SolutionStep, ...] | None = None,
) -> list[QWidget]:
    """Render a walkthrough as a small number of selectable document blocks."""

    # QuestDetailView already needs this snapshot to decide whether the
    # documentary fallback disclaimer is required. Reuse it instead of
    # applying the source filter twice during every detail repaint.
    blocks = list(source_blocks if source_blocks is not None else quest_solution_blocks(quest))
    if not _vm_call("quest_blocks_have_instructions", blocks):
        steps = (
            fallback_steps if fallback_steps is not None
            else _vm_call("quest_fallback_instruction_steps", quest)
        )
        for step in steps:
            if step.title:
                blocks.append(DisplaySolutionBlock("heading", step.title))
            if step.description:
                blocks.append(DisplaySolutionBlock("text", step.description))
            for objective in step.objectives:
                if objective.text:
                    blocks.append(
                        DisplaySolutionBlock(
                            "combat" if objective.combat else "text",
                            objective.text,
                            position=objective.position,
                        )
                    )
                # Gameplay-objective assets are not documentary proof.  Only
                # explicit ordered source blocks may place images in a quest.

    widgets: list[QWidget] = []
    text_blocks: list[DisplaySolutionBlock] = []

    def flush_text() -> None:
        if text_blocks:
            widgets.append(solution_text_document(tuple(text_blocks)))
            text_blocks.clear()

    omitted_start_image = False
    for block in blocks:
        if (
            block.block_type == "image"
            and omit_first_image_path
            and not omitted_start_image
            and Path(block.image_path) == Path(omit_first_image_path)
        ):
            omitted_start_image = True
            continue
        if block.block_type == "image":
            flush_text()
            widgets.append(solution_block_widget(block))
        else:
            text_blocks.append(block)
    flush_text()
    return widgets


def solution_text_document(blocks: tuple[DisplaySolutionBlock, ...]) -> QLabel:
    parts: list[str] = []
    for block in blocks:
        content = clean_text(block.content)
        if block.position and block.block_type not in {
            "image", "heading", "title", "subtitle", "section_heading",
        }:
            command = _vm_call("travel_command", block.position)
            if command and not any(
                _vm_call("travel_command", match.group(0)) == command
                for match in TRAVEL_COORD_RE.finditer(content)
            ):
                # Explicit source position is documentary metadata, not an
                # inferred quest start. Reuse the global link style and only
                # append it when the same map is not already present in text.
                position = f"[{command.removeprefix('/travel ')}]"
                content = (
                    f"{content} — Position source : {position}"
                    if content else f"Position source : {position}"
                )
        if not content:
            continue
        linked = linkify_travel_text(content)
        if block.block_type == "heading":
            parts.append(
                f'<p style="font-size:@FONT_CONTENT_H3;font-weight:700;color:@TEXT_SOFT;margin:10px 0 4px 0;">'
                f'{linked.rstrip(":")}</p>'
            )
        elif block.block_type == "combat":
            parts.append(f'<p style="color:@YELLOW;margin:6px 0;"><b>Combat :</b> {linked}</p>')
        else:
            parts.append(f'<p style="margin:3px 0;line-height:1.35;">{linked}</p>')
    label = QLabel(render_theme_template("".join(parts)))
    label.setObjectName("QuestSolutionDocument")
    label.setTextFormat(Qt.RichText)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextBrowserInteraction)
    label.setOpenExternalLinks(False)
    label.linkActivated.connect(copy_travel_link)
    label.setCursor(Qt.IBeamCursor)
    label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    return label


def quest_navigation_footer(
    previous_id: int | None,
    next_id: int | None,
    quests_by_id: dict[int, object],
    on_open: Callable[[int], object],
) -> QWidget | None:
    candidates = (("previous", "←", previous_id), ("next", "→", next_id))
    valid = [
        (kind, arrow, int(quest_id))
        for kind, arrow, quest_id in candidates
        if quest_id is not None and int(quest_id) in quests_by_id
    ]
    if not valid:
        return None
    footer = QFrame()
    footer.setObjectName("QuestNavigationFooter")
    layout = QHBoxLayout(footer)
    layout.setContentsMargins(0, 8, 0, 0)
    layout.setSpacing(6)
    for kind, arrow, quest_id in valid:
        if kind == "next":
            layout.addStretch(1)
        quest = quests_by_id[quest_id]
        button = AtlasButton(arrow)
        button.setObjectName("QuestPreviousButton" if kind == "previous" else "QuestNextButton")
        button.setFixedSize(32, 28)
        button.setToolTip(str(getattr(quest, "name", "")))
        prefix = "Quête précédente : " if kind == "previous" else "Quête suivante : "
        button.setAccessibleName(prefix + str(getattr(quest, "name", "")))
        button.clicked.connect(lambda _checked=False, qid=quest_id: on_open(qid))
        layout.addWidget(button)
    if not any(kind == "next" for kind, _arrow, _quest_id in valid):
        layout.addStretch(1)
    return footer


def copy_travel_position(position: str) -> None:
    command = _vm_call("travel_command", position)
    if command:
        QApplication.clipboard().setText(command)


def icon_label(icon: QIcon, object_name: str = "GuideInfoIcon", size: int = 22, icon_size: int = 18) -> QLabel:
    label = QLabel()
    label.setObjectName(object_name)
    label.setFixedSize(size, size)
    label.setAlignment(Qt.AlignCenter)
    pixmap = icon.pixmap(QSize(icon_size, icon_size))
    if not pixmap.isNull():
        label.setPixmap(pixmap)
    return label


def reward_row(reward: DisplayReward) -> QWidget:
    row = QFrame()
    row.setObjectName("GuideRewardRow")
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(7)
    if reward.image_path and Path(reward.image_path).exists():
        image = icon_label(QIcon(reward.image_path), "GuideItemIcon")
    else:
        image = icon_label(atlas_icon("item"), "GuideItemIcon")
    layout.addWidget(image, 0, Qt.AlignTop)
    layout.addWidget(text_label(reward_label(reward)), 1)
    return row


def activity_icon_key(label: str) -> str:
    key = normalize_text(label)
    if "tactique" in key or "tactical" in key:
        return "tactical"
    if "donjon" in key or "dungeon" in key or "boss" in key:
        return "dungeon"
    if "drop" in key or "farm" in key:
        return "drop"
    if "groupe" in key or "group" in key:
        return "group"
    if "solo" in key or key in {"solo_fight"}:
        return "solo"
    if "combat" in key:
        return "combat"
    if key in {"farm", "songes", "dreams", "dalle", "slab"}:
        return "step"
    return "quest"


# Primitives also read by QuestDetailView through one lazy import.
__all__ = [
    "SolutionImageLabel",
    "_display_quest_level_text",
    "activity_chip_grid",
    "clear_layout",
    "copy_travel_link",
    "copy_travel_position",
    "hidden_label",
    "icon_label",
    "info_section",
    "linkify_travel_text",
    "panel_title",
    "prerequisite_row",
    "progress_summary",
    "quest_navigation_footer",
    "quest_solution_blocks",
    "quest_solution_document_widgets",
    "reward_row",
    "section_title",
    "solution_block_widget",
    "solution_text_document",
    "text_label",
]
