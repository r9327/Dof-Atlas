"""Build one rich Success without converting the catalogue (Atlas V4-23).

Used by the disposable detail worker and, in the packaged app, in process.
``AchievementProvider._load`` stays the only converter: it simply receives the
rows of the requested Success and of the Successes it references. Any doubt
returns ``None`` and the caller keeps the complete catalogue load.
"""

from __future__ import annotations

import logging
import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Mapping
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.constants import ROOT_DIR
from app.core.numbers import optional_int as safe_int
from app.modules.encyclopedia.providers.achievement_provider import AchievementProvider
from app.modules.encyclopedia.providers.achievement_source_rows import (
    ACHIEVEMENT_CRITERION_RE,
    MONSTER_CRITERION_RE,
    QUEST_CRITERION_RE,
)
from app.quest_source_index import QuestSources, QuestSourceError

if TYPE_CHECKING:
    import re

    from app.modules.encyclopedia.models.achievement import Achievement
    from app.modules.encyclopedia.providers.memory_bound_achievement_provider import (
        MemoryBoundAchievementProvider,
    )

LOGGER = logging.getLogger(__name__)
Rows = dict[int, dict[str, Any]]


class _SelectedRowSources(QuestSources):
    """Disk-backed sources whose catalogue files expose only the selected rows."""

    def __init__(self, cache_root: Path, selected: Mapping[Path, Rows]) -> None:
        super().__init__(cache_root, disk_backed=True)
        self._selected = dict(selected)

    def rows(self, path: Path) -> Any:
        selected = self._selected.get(Path(path))
        return super().rows(path) if selected is None else selected


def _criterion_ids(pattern: re.Pattern[str], rows: Iterable[dict[str, Any]]) -> set[int]:
    return {
        int(match.group(1))
        for row in rows
        for match in pattern.finditer(str(row.get("criterion") or ""))
    }


def _pick(rows: Mapping[int, dict[str, Any]], idents: Iterable[int]) -> Rows:
    """Existing rows only, in source ID order like the complete catalogue."""
    picked: Rows = {}
    for ident in sorted(idents):
        row = rows.get(ident)
        if isinstance(row, dict):
            picked[ident] = row
    return picked


def _select_rows(data_dir: Path, cache_root: Path, achievement_id: int) -> dict[Path, Rows] | None:
    sources = QuestSources(cache_root)
    try:
        achievements = sources.rows(data_dir / "achievements.json")
        if achievement_id not in achievements:
            return None
        # ``achievementId`` owns an objective, not the declared ID list: read
        # every objective so an undeclared one can never disappear.
        objectives: Rows = dict(sources.rows(data_dir / "achievement_objectives.json").items())
        by_achievement: dict[int, list[int]] = defaultdict(list)
        for objective_id, row in objectives.items():
            owner = safe_int(row.get("achievementId"))
            if owner is not None:
                by_achievement[owner].append(objective_id)

        links: dict[int, set[int]] = {}
        pending = [achievement_id]
        while pending:
            current = pending.pop()
            if current in links:
                continue
            links[current] = _criterion_ids(
                ACHIEVEMENT_CRITERION_RE,
                (objectives[ident] for ident in by_achievement.get(current, ())),
            )
            pending.extend(links[current])
        # Links resolved across a cycle depend on the catalogue order.
        TopologicalSorter(links).prepare()

        selected_objectives = {
            ident: row for ident, row in objectives.items()
            if safe_int(row.get("achievementId")) in links
        }
        criteria = selected_objectives.values()
        return {
            data_dir / "achievements.json": _pick(achievements, links),
            data_dir / "achievement_objectives.json": selected_objectives,
            data_dir / "quests.json": _pick(
                sources.rows(data_dir / "quests.json"),
                _criterion_ids(QUEST_CRITERION_RE, criteria),
            ),
            data_dir / "monsters.json": _pick(
                sources.rows(data_dir / "monsters.json"),
                _criterion_ids(MONSTER_CRITERION_RE, criteria),
            ),
            # Small files, complete and in source order: categories give the
            # labels, dungeons point to their Successes.
            data_dir / "achievement_categories.json": dict(
                sources.rows(data_dir / "achievement_categories.json").items()
            ),
            data_dir / "dungeons.json": dict(sources.rows(data_dir / "dungeons.json").items()),
        }
    finally:
        sources.close()


def _convert_selected(
    provider: MemoryBoundAchievementProvider, sources: QuestSources, achievement_id: int,
) -> Achievement | None:
    """Run the canonical converter, then the canonical detail, on ``sources``."""
    provider._sources.close()
    provider._sources = sources
    provider._entries = None
    provider._catalog_loading = True
    try:
        AchievementProvider._load(provider)
    finally:
        provider._catalog_loading = False
    provider._finish_in_process_catalogue()
    provider._loaded = True
    # Finishing the catalogue reset the sources: rewards need the same ones.
    provider._sources = sources
    provider._detail_sources_ready = True
    return provider._get_detail_in_process(achievement_id)


def load_single_detail(
    provider: MemoryBoundAchievementProvider, achievement_id: int,
) -> Achievement | None:
    """Return the same detail as a complete load, or ``None`` to request one.

    ``provider`` must be a throwaway one: it then holds a partial catalogue.
    """
    # Offsets already prepared by the Quest/Guide warmup.
    cache_root = ROOT_DIR / ".cache" / "dofus_atlas" / "quest_details_v1" / "source_offsets"
    selected_sources: _SelectedRowSources | None = None
    try:
        selected = _select_rows(provider.data_dir, cache_root, achievement_id)
        if selected is None:
            return None
        selected_sources = _SelectedRowSources(cache_root, selected)
        return _convert_selected(provider, selected_sources, achievement_id)
    except (OSError, ValueError, TypeError, KeyError, CycleError, sqlite3.Error, QuestSourceError):
        LOGGER.warning(
            "Success %s: targeted detail unavailable, loading the complete catalogue",
            achievement_id, exc_info=True,
        )
        return None
    finally:
        if selected_sources is not None:
            selected_sources.close()


def load_rich_detail(
    provider_class: type[MemoryBoundAchievementProvider], data_dir: Path, achievement_id: int,
) -> Achievement | None:
    """One rich Success from throwaway providers: targeted, else complete."""
    detail = load_single_detail(provider_class(data_dir=data_dir), achievement_id)
    if detail is None:
        # Indexed one-pass loader, like the compact-cache builder; the detail
        # still comes from the canonical source-backed renderer.
        provider = provider_class(data_dir=data_dir)
        provider._load_disposable_worker_fast()
        provider._loaded = True
        provider.prepare_detail_sources()
        detail = provider._get_detail_in_process(achievement_id)
    return detail


__all__ = ["load_rich_detail", "load_single_detail"]
