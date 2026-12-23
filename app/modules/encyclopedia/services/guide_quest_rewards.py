"""Rewards shown for a Quest, an Achievement or a whole Guide."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable
from app.core.numbers import format_grouped_int
from app.modules.encyclopedia.models import (
    Achievement,
    Guide,
)
from app.modules.encyclopedia.providers import AchievementProvider
from app.quest_catalog import (
    QuestRecord,
    QuestReward,
    normalize_text,
    safe_int,
)
from app.modules.encyclopedia.services.guide_quest_text import _looks_technical, clean_text

KAMAS_REWARD_RE = re.compile(r"^(\d[\d\s]*)\s*(?:k|kamas)\b", re.IGNORECASE)
SOURCE_QUANTITY_REWARD_RE = re.compile(r"^(?:x\s*)?\d+\s*x?\s+.+", re.IGNORECASE)
SOURCE_REWARD_SENTENCE_RE = re.compile(
    r"^(?:note\b|la qu[eê]te\b|vous pouvez\b|la prochaine\b|rendez-vous\b|retournez\b|parlez\b|allez\b|pour obtenir\b)",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class DisplayReward:
    kind: str
    name: str
    quantity: int | None = None
    image_path: str = ""


def guide_rewards(
    guide: Guide,
    achievement_provider: AchievementProvider | None = None,
    quests: Iterable[QuestRecord] = (),
) -> tuple[DisplayReward, ...]:
    rows: list[DisplayReward] = []
    if guide.reward_item is not None:
        rows.append(
            DisplayReward(
                kind="item",
                name=guide.reward_item.name,
                quantity=1,
                image_path=guide.reward_item.image_path,
            )
        )
    if achievement_provider is not None:
        for achievement in guide_achievements(guide, achievement_provider):
            rows.extend(display_rewards_from_achievement(achievement))
    guide_rows = list(_dedupe_rewards(rows))
    quest_rows: list[DisplayReward] = []
    for quest in quests:
        quest_rows.extend(quest_rewards(quest))
        xp = sum(
            int(reward.quantity or 0)
            for reward in quest.rewards
            if str(getattr(reward, "kind", "") or "") in {"xp", "xp_ratio"}
        )
        if xp > 0:
            quest_rows.append(DisplayReward(kind="xp", name="Expérience", quantity=xp))
    aggregated = _aggregate_global_rewards(guide_rows, quest_rows)
    primary_name = normalize_text(guide.reward_item.name) if guide.reward_item is not None else ""
    kind_order = {
        "xp": 1,
        "kamas": 2,
        "achievement_points": 3,
        "title": 4,
        "ornament": 4,
        "emote": 4,
        "spell": 4,
        "job": 4,
        "alteration": 4,
        "item": 5,
        "source": 6,
    }
    return tuple(
        sorted(
            aggregated,
            key=lambda reward: (
                0
                if primary_name and normalize_text(reward.name) == primary_name
                else kind_order.get(reward.kind, 7),
                normalize_text(reward.name),
            ),
        )
    )


def quest_rewards(
    quest: QuestRecord,
    achievements: Iterable[Achievement] = (),
) -> tuple[DisplayReward, ...]:
    # Linked achievements describe the surrounding guide/success context. Their
    # rewards are not quest rewards and must not be injected into every quest.
    _ = achievements
    rows = [display_reward_from_quest(reward) for reward in quest.rewards]
    rows = [row for row in rows if row is not None]
    source_info = getattr(quest, "source_info", {}) or {}
    if isinstance(source_info, dict):
        required_names = {
            normalize_text(str(item.get("name") or ""))
            for item in source_info.get("required_items", []) or []
            if isinstance(item, dict)
        }
        resolved_reward_names = {normalize_text(row.name) for row in rows if row.name}
        has_resolved_kamas = any(row.kind == "kamas" for row in rows)
        for reward in source_info.get("rewards", []) or []:
            text = clean_text(reward)
            source_reward = display_reward_from_source_text(text)
            if source_reward is None:
                continue
            key = normalize_text(reward_label(source_reward))
            if any(name and name in key for name in required_names):
                continue
            if has_resolved_kamas and source_reward.kind == "kamas":
                continue
            if any(name and name in key for name in resolved_reward_names):
                continue
            rows.append(source_reward)
    return _dedupe_rewards(rows)


def guide_achievements(
    guide: Guide,
    achievement_provider: AchievementProvider,
) -> tuple[Achievement, ...]:
    ids: list[int] = []
    for ref in guide.context_entities:
        if ref.entity_type == "achievement":
            ids.append(int(ref.entity_id))
    for part in guide.parts:
        for chapter in part.chapters:
            for series in chapter.series:
                if series.achievement_id is not None:
                    ids.append(int(series.achievement_id))
    achievements: list[Achievement] = []
    seen: set[int] = set()
    for achievement_id in ids:
        if achievement_id in seen:
            continue
        seen.add(achievement_id)
        achievement = achievement_provider.get_by_id(achievement_id)
        if achievement is not None:
            achievements.append(achievement)
    return tuple(achievements)


def display_reward_from_quest(reward: QuestReward) -> DisplayReward | None:
    kind = str(getattr(reward, "kind", "") or "item")
    if kind in {"xp", "xp_ratio"}:
        return None
    name = clean_text(getattr(reward, "name", "") or "")
    if _looks_technical(name):
        return None
    if kind == "kamas" and int(getattr(reward, "quantity", 0) or 0) <= 0:
        return None
    return DisplayReward(
        kind=kind,
        name=name,
        quantity=getattr(reward, "quantity", None),
        image_path=str(getattr(reward, "image_path", "") or ""),
    )


def display_reward_from_source_text(text: str) -> DisplayReward | None:
    text = clean_text(text)
    key = normalize_text(text)
    if not text or _looks_technical(text) or "xp" in key or "experience" in key:
        return None
    kamas_match = KAMAS_REWARD_RE.match(text)
    if kamas_match:
        quantity = safe_int(kamas_match.group(1).replace(" ", ""))
        return DisplayReward(kind="kamas", name="Kamas", quantity=quantity) if quantity is not None else None
    if len(text) > 90 or SOURCE_REWARD_SENTENCE_RE.match(text) or "." in text:
        return None
    if SOURCE_QUANTITY_REWARD_RE.match(text):
        return DisplayReward(kind="source", name=text)
    if len(text.split()) <= 5:
        return DisplayReward(kind="source", name=text)
    return None


def display_rewards_from_achievement(achievement: Achievement) -> list[DisplayReward]:
    rows: list[DisplayReward] = []
    for reward in achievement.rewards:
        kind = str(getattr(reward, "kind", "") or "")
        if kind in {"xp", "xp_ratio", "kamas_ratio", "guild_points"}:
            continue
        quantity = getattr(reward, "quantity", None)
        if kind == "achievement_points" and int(quantity or 0) <= 0:
            continue
        rows.append(
            DisplayReward(
                kind=kind,
                name=str(getattr(reward, "name", "") or ""),
                quantity=quantity,
                image_path=str(getattr(reward, "image_path", "") or ""),
            )
        )
    return rows


def reward_label(reward: DisplayReward) -> str:
    quantity = int(reward.quantity or 0)
    if reward.kind == "xp":
        return f"{format_grouped_int(quantity)} XP"
    if reward.kind == "kamas":
        return f"{format_grouped_int(quantity)} Kamas"
    if reward.kind == "achievement_points":
        return f"{quantity} points de succès"
    prefixes = {
        "job": "Métier",
        "spell": "Sort",
        "title": "Titre",
        "emote": "Émote",
        "ornament": "Ornement",
        "alteration": "Altération",
    }
    prefix = prefixes.get(reward.kind)
    if prefix:
        return f"{prefix} : {reward.name}"
    if quantity > 1:
        return f"x{format_grouped_int(quantity)} {reward.name}"
    return reward.name


def _aggregate_global_rewards(
    guide_rows: Iterable[DisplayReward],
    quest_rows: Iterable[DisplayReward],
) -> tuple[DisplayReward, ...]:
    """Aggregate every guide reward while keeping the primary rewards first."""
    merged: dict[tuple[str, str], DisplayReward] = {}
    order: list[tuple[str, str]] = []

    def add(reward: DisplayReward, *, aggregate: bool) -> None:
        name = clean_text(reward.name)
        if not name:
            return
        key = (reward.kind, normalize_text(name))
        previous = merged.get(key)
        if previous is None:
            order.append(key)
            merged[key] = DisplayReward(
                kind=reward.kind,
                name=name,
                quantity=reward.quantity,
                image_path=reward.image_path,
            )
            return
        quantity = previous.quantity
        if aggregate and (previous.quantity is not None or reward.quantity is not None):
            quantity = int(previous.quantity or 0) + int(reward.quantity or 0)
        merged[key] = DisplayReward(
            kind=previous.kind,
            name=previous.name,
            quantity=quantity,
            image_path=_preferred_reward_image(previous.image_path, reward.image_path),
        )

    for reward in guide_rows:
        add(reward, aggregate=False)
    for reward in quest_rows:
        add(reward, aggregate=True)
    return tuple(merged[key] for key in order)


# Historical public/internal callers all share one owned index in app.core.


def _dedupe_rewards(rewards: Iterable[DisplayReward]) -> tuple[DisplayReward, ...]:
    merged: dict[tuple[str, str], DisplayReward] = {}
    for reward in rewards:
        name = clean_text(reward.name)
        if not name:
            continue
        key = (reward.kind, normalize_text(name))
        if key in merged:
            previous = merged[key]
            quantity = previous.quantity
            if reward.kind in {"kamas", "achievement_points"}:
                quantity = int(previous.quantity or 0) + int(reward.quantity or 0)
            elif previous.quantity is not None or reward.quantity is not None:
                quantity = max(int(previous.quantity or 0), int(reward.quantity or 0)) or None
            merged[key] = DisplayReward(
                kind=previous.kind,
                name=previous.name,
                quantity=quantity,
                image_path=_preferred_reward_image(previous.image_path, reward.image_path),
            )
        else:
            merged.setdefault(
                key,
                DisplayReward(
                    kind=reward.kind,
                    name=name,
                    quantity=reward.quantity,
                    image_path=reward.image_path,
                ),
            )
    return tuple(sorted(merged.values(), key=lambda reward: normalize_text(reward.name)))


def _preferred_reward_image(first: str, second: str) -> str:
    first = str(first or "")
    second = str(second or "")
    if not first:
        return second
    if not second:
        return first
    if "\\archive\\unmatched\\" in first.replace("/", "\\") and "\\archive\\unmatched\\" not in second.replace("/", "\\"):
        return second
    return first
