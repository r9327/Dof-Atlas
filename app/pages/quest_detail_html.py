"""Quest detail ("fiche") HTML rendering and owned-item persistence helpers.

Extracted from ``app/pages/_quests_page_impl.py`` (Atlas V4-21) without any
behaviour change. ``_quests_page_impl`` re-imports every public name, so
existing imports keep working.
"""

from __future__ import annotations

import re
from html import escape
from pathlib import Path
from typing import Any

from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QVBoxLayout

from app.constants import CRAFT_SELECTION_FILE
from app.core.craft_selection import persist_selection_quantity, selection_quantities
from app.core.map_coordinates import (
    DOCUMENTARY_POSITION_RE, normalize_coordinate_pair, quest_launch_instruction, travel_command_from_link,
)
from app.core.numbers import format_grouped_int
from app.quest_catalog import QuestRecord, normalize_text
from app.storage import read_json
from app.ui.components import clear_unity_widget_layout
from app.ui.theme import PALETTE, render_theme_template


QUEST_PANEL_ITEM_OBJECTIVE_TYPES = {2, 3, 17}

_QUEST_VM = None


def _quest_vm():
    global _QUEST_VM
    if _QUEST_VM is None:
        from app.modules.encyclopedia.services import guide_quest_view_model

        _QUEST_VM = guide_quest_view_model
    return _QUEST_VM


def clean_requirement_line(*args, **kwargs):
    return _quest_vm().clean_requirement_line(*args, **kwargs)


def empty_detail_html(message: str) -> str:
    return render_theme_template(f"""
<html><body style="font-family: @FONT_FAMILY; color: @TEXT; background: @PANEL;">
<p style="color:@TEXT_MUTED;">{escape(message)}</p>
</body></html>
""")


def quest_detail_html(
    quest: QuestRecord,
    done: bool,
    owned_items: dict[int, int] | None = None,
    related_guides: list[Any] | None = None,
    related_achievements: list[Any] | None = None,
    achievement_state: Any = None,
) -> str:
    status = "Effectuée" if done else "À faire"
    status_color = PALETTE["GREEN"] if done else PALETTE["YELLOW"]
    zones = ", ".join(quest.zones[:4]) or "Zone non détectée"
    level = f"Niveau {quest.level_min}" if quest.level_min else "Niveau non indiqué"
    if quest.level_max and quest.level_max != quest.level_min:
        level = f"{level} - {quest.level_max}"
    launch_instruction = quest_launch_instruction(quest.source_info)
    launch_section = (
        f"<h2>Lancement</h2><p>{linkify_travel_coordinates(launch_instruction)}</p>"
        if launch_instruction else ""
    )
    sections = [
        achievement_context_section(related_achievements or [], achievement_state, quest.achievements),
        launch_section,
        list_section("Prérequis", quest.prerequisites, "Aucun prérequis détecté."),
        list_section("Info", quest.info, "Aucune information particulière."),
        rewards_section(quest),
        steps_section(quest),
        guides_section(related_guides or []),
    ]
    return render_theme_template(f"""
<html>
<head>
<style>
body {{
  font-family: @FONT_FAMILY;
  background: @PANEL;
  color: @TEXT;
  font-size: @FONT_BODY;
  margin: 0;
}}
h1 {{ font-size: @FONT_CONTENT_H1; margin: 0 0 6px 0; }}
h2 {{ font-size: @FONT_CONTENT_H2; margin: 18px 0 6px 0; color: @TEXT; }}
h3 {{ font-size: @FONT_CONTENT_H3; margin: 12px 0 4px 0; color: @TEXT_SOFT; }}
p {{ line-height: 1.35; margin: 0; padding: 0; }}
ul {{ margin: 0 0 0 14px; padding: 0; }}
li {{ line-height: 1.35; margin: 0; padding: 0; }}
a {{ color: @GREEN; }}
a.coord {{
  color: @GREEN;
  font-weight: 700;
  text-decoration: none;
}}
.muted {{ color: @TEXT_MUTED; }}
.badge {{
  display: inline-block;
  color: @BG;
  background: {status_color};
  border-radius: 4px;
  padding: 2px 6px;
  font-weight: 700;
}}
.meta {{
  color: @TEXT_SOFT;
  margin: 2px 0 10px 0;
}}
.reward img, .step-image {{
  vertical-align: middle;
  max-width: 42px;
  max-height: 42px;
  margin: 4px 6px 4px 0;
}}
.quest-item img {{
  vertical-align: middle;
  margin-right: 6px;
}}
.achievement-card {{
  background: @PANEL_2;
  border: 1px solid @BORDER;
  border-radius: 6px;
  margin: 6px 0;
  padding: 7px 8px;
}}
</style>
</head>
<body>
<h1>{escape(quest.name)}</h1>
<p><span class="badge">{status}</span></p>
<p class="meta">{escape(level)} | {escape(quest.category or "Catégorie inconnue")} | {escape(zones)}</p>
{''.join(sections)}
</body>
</html>
""")


def list_section(title: str, items: list[str], empty: str) -> str:
    clean_items = [clean_requirement_line(str(item)) for item in items]
    clean_items = [item for item in clean_items if item]
    if not clean_items:
        return f"<h2>{escape(title)}</h2><p class=\"muted\">{escape(empty)}</p>"
    rows = "".join(f"<li>{linkify_travel_coordinates(str(item))}</li>" for item in clean_items[:20])
    return f"<h2>{escape(title)}</h2><ul>{rows}</ul>"


def achievement_context_section(achievements: list[Any], achievement_state: Any, fallback_names: list[str]) -> str:
    if not achievements:
        return list_section("Succès associés", fallback_names, "Aucun succès détecté dans les données locales.")
    cards = []
    for achievement in achievements[:8]:
        aid = int(getattr(achievement, "id", 0) or 0)
        objectives = list(getattr(achievement, "objectives", ()) or ())
        from app.modules.encyclopedia.services.achievement_progress_logic import achievement_progress_snapshot
        done_objectives, total_objectives, _completed, percent = achievement_progress_snapshot(
            achievement, achievement_state,
        )
        objective_rows = []
        for objective in objectives[:12]:
            oid = int(getattr(objective, "id", 0) or 0)
            checked = bool(achievement_state.is_objective_completed(aid, oid)) if achievement_state is not None and aid else False
            status = "✓" if checked else "○"
            objective_type = str(getattr(objective, "objective_type", "") or "")
            meta = f" <span class=\"muted\">{escape(objective_type)}</span>" if objective_type else ""
            objective_rows.append(f"<li>{status} {escape(str(getattr(objective, 'text', '')))}{meta}</li>")
        reward_rows = []
        visible_rewards = [
            reward
            for reward in list(getattr(achievement, "rewards", ()) or ())
            if str(getattr(reward, "kind", "") or "") not in {"xp", "xp_ratio"}
        ]
        for reward in visible_rewards[:8]:
            reward_rows.append(f"<li>{escape(achievement_reward_label(reward))}</li>")
        cards.append(
            "<div class=\"achievement-card\">"
            f"<h3>{escape(str(getattr(achievement, 'name', 'Succès')))}</h3>"
            f"<p class=\"muted\">{escape(str(getattr(achievement, 'description', '') or ''))}</p>"
            f"<p class=\"meta\">{done_objectives} / {total_objectives} objectif(s) • {percent} %</p>"
            + ("<ul>" + "".join(objective_rows) + "</ul>" if objective_rows else "<p class=\"muted\">Objectifs non détaillés.</p>")
            + ("<p class=\"muted\">Récompenses utiles</p><ul>" + "".join(reward_rows) + "</ul>" if reward_rows else "")
            + "</div>"
        )
    return f"<h2>Succès associés</h2>{''.join(cards)}"


def achievement_reward_label(reward: Any) -> str:
    quantity = getattr(reward, "quantity", None)
    name = str(getattr(reward, "name", "") or "")
    kind = str(getattr(reward, "kind", "") or "")
    if kind == "achievement_points":
        return f"{quantity or 0} point(s) de succès"
    if kind == "xp_ratio":
        return f"Expérience • ratio {quantity}"
    if kind == "kamas_ratio":
        return f"Kamas • ratio {quantity}"
    if quantity and int(quantity) > 1:
        return f"x{quantity} {name}"
    return name


def guides_section(guides: list[Any]) -> str:
    if not guides:
        return ""
    rows = []
    for guide in guides[:12]:
        guide_id = escape(str(getattr(guide, "id", "")), quote=True)
        title = escape(str(getattr(guide, "title", guide_id)))
        if guide_id:
            rows.append(f'<li><a href="atlas-guide:{guide_id}">{title}</a></li>')
    return f"<h2>Guides associés</h2><ul>{''.join(rows)}</ul>" if rows else ""


def local_image_url(path: str) -> str:
    return escape(QUrl.fromLocalFile(str(path)).toString())


def normalize_owned_items(payload: Any) -> dict[int, int]:
    return selection_quantities(payload, allow_legacy=True)


def load_owned_items(path: Path = CRAFT_SELECTION_FILE) -> dict[int, int]:
    return normalize_owned_items(read_json(path, {"items": []}))


def save_owned_item_quantity(item: dict[str, Any], quantity: int, path: Path = CRAFT_SELECTION_FILE) -> None:
    persist_selection_quantity(
        path, int(item["item_id"]), str(item.get("name") or ""), int(quantity),
    )


def clear_layout(layout: QVBoxLayout) -> None:
    clear_unity_widget_layout(layout, detach_widgets=False)


def quest_required_items(quest: QuestRecord) -> list[dict[str, Any]]:
    merged: dict[int, dict[str, Any]] = {}
    for step in quest.steps:
        for objective in step.objectives:
            if objective.item_id is None:
                continue
            if int(getattr(objective, "type_id", 0) or 0) not in QUEST_PANEL_ITEM_OBJECTIVE_TYPES:
                continue
            if is_alteration_objective(objective):
                continue
            quantity = max(1, int(objective.item_quantity or 1))
            entry = merged.setdefault(
                int(objective.item_id),
                {
                    "item_id": int(objective.item_id),
                    "name": objective.image_label or objective.text,
                    "quantity": 0,
                    "image_path": objective.image_path,
                },
            )
            entry["quantity"] = int(entry["quantity"]) + quantity
            if objective.image_path and not entry.get("image_path"):
                entry["image_path"] = objective.image_path
            if objective.image_label:
                entry["name"] = objective.image_label
    return sorted(merged.values(), key=lambda item: normalize_text(item.get("name")))


def is_alteration_objective(objective: Any) -> bool:
    text = normalize_text(f"{getattr(objective, 'image_label', '')} {getattr(objective, 'text', '')}")
    return "alteration" in text or "alterations" in text


def rewards_section(quest: QuestRecord) -> str:
    rewards = [
        reward
        for reward in quest.rewards
        if str(getattr(reward, "kind", "item") or "item") not in {"xp", "xp_ratio"}
        and not (getattr(reward, "kind", "item") == "kamas" and int(getattr(reward, "quantity", 0) or 0) <= 0)
    ]
    if not rewards:
        return "<h2>Récompenses</h2><p class=\"muted\">Aucune récompense détaillée détectée.</p>"
    rows = []
    for reward in rewards[:24]:
        icon = ""
        if reward.image_path:
            icon = f'<img width="24" height="24" src="{local_image_url(reward.image_path)}"> '
        rows.append(f'<li class="reward">{icon}{escape(reward_label(reward))}</li>')
    return f"<h2>Récompenses</h2><ul>{''.join(rows)}</ul>"


def reward_label(reward: Any) -> str:
    if getattr(reward, "kind", "item") == "kamas":
        return f"{format_grouped_int(int(reward.quantity or 0))} Kamas"
    if getattr(reward, "kind", "item") == "job":
        return f"Métier : {reward.name}"
    if getattr(reward, "kind", "item") == "spell":
        return f"Sort : {reward.name}"
    if getattr(reward, "kind", "item") == "title":
        return f"Titre : {reward.name}"
    if getattr(reward, "kind", "item") == "emote":
        return f"Émote : {reward.name}"
    quantity = f"x{format_grouped_int(int(reward.quantity))} " if int(reward.quantity or 1) > 1 else ""
    return quantity + str(reward.name)


def steps_section(quest: QuestRecord) -> str:
    if not quest.steps:
        return "<h2>Étapes</h2><p class=\"muted\">Aucune étape locale détectée.</p>"
    blocks = []
    for step in quest.steps[:30]:
        objective_rows = [objective_html(objective) for objective in step.objectives[:20]]
        objectives = "".join(f"<li>{row}</li>" for row in objective_rows if row)
        clean_description = clean_requirement_line(step.description)
        description = f"<p>{linkify_travel_coordinates(clean_description)}</p>" if clean_description else ""
        blocks.append(
            f"<h3>{escape(step.name)}</h3>"
            + description
            + (f"<ul>{objectives}</ul>" if objectives else "")
        )
    return "<h2>Étapes</h2>" + "".join(blocks)


def objective_html(objective: Any) -> str:
    image = ""
    if getattr(objective, "image_path", ""):
        image = f'<img class="step-image" width="42" height="42" src="{local_image_url(objective.image_path)}"> '
    clean = clean_requirement_line(objective.text)
    if not clean:
        return ""
    text = linkify_travel_coordinates(clean)
    return image + text


def linkify_travel_coordinates(value: str) -> str:
    text = escape(str(value or ""))

    def replace(match: re.Match[str]) -> str:
        x, y, dimension = match.groups()
        if dimension:
            return f"<b>{match.group(0)}</b>"
        coordinates = normalize_coordinate_pair(x, y)
        if coordinates is None:
            return match.group(0)
        return f'<b><a class="coord" href="atlas-travel:{coordinates}">[{coordinates}]</a></b>'

    return DOCUMENTARY_POSITION_RE.sub(replace, text)


def travel_command_from_url(url: QUrl) -> str:
    text = url.toString()
    if url.scheme() != "atlas-travel":
        return ""
    return travel_command_from_link(text) or ""
