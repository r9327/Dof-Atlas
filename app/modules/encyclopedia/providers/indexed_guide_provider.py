from __future__ import annotations

import json
from pathlib import Path
from threading import Lock

from app.constants import ROOT_DIR
from app.modules.encyclopedia.models import Guide
from app.modules.encyclopedia.providers.guide_provider import GuideProvider


_ACHIEVEMENT_NAME_CACHE: dict[str, dict[int, str]] = {}
_ACHIEVEMENT_NAME_LOCK = Lock()
_ACHIEVEMENT_NAMES_FILE = (
    ROOT_DIR / ".cache" / "dofus_atlas" / "achievement_sources_v1" / "achievement_names.json"
)



def _achievement_name_index(data_dir: Path) -> dict[int, str]:
    """Read the compact name index prepared by preload; never start a runtime worker."""

    from app.constants import RAW_QUEST_DATA_DIR

    root = Path(data_dir)
    key = str(root.resolve(strict=False))
    cached = _ACHIEVEMENT_NAME_CACHE.get(key)
    if cached is not None:
        return cached

    with _ACHIEVEMENT_NAME_LOCK:
        cached = _ACHIEVEMENT_NAME_CACHE.get(key)
        if cached is not None:
            return cached
        if root.resolve(strict=False) != Path(RAW_QUEST_DATA_DIR).resolve(strict=False):
            return {}
        try:
            payload = json.loads(_ACHIEVEMENT_NAMES_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return {}
        if not isinstance(payload, dict):
            return {}
        names = {
            int(achievement_id): str(name)
            for achievement_id, name in payload.items()
            if str(achievement_id).lstrip("-").isdigit()
        }
        _ACHIEVEMENT_NAME_CACHE[key] = names
        return names


_TYPED_CHILDREN = frozenset({"sections", "parts", "chapters", "series", "steps"})


class IndexedGuideProvider(GuideProvider):
    """Guide provider with compact link indexes and non-duplicated raw trees."""

    def _load(self) -> None:
        super()._load()
        # Guide JSON already has typed models for every structural child. Keeping
        # those same child arrays inside each parent's raw dict pins the original
        # parsed JSON tree in memory a second time. Preserve scalar/metadata raw
        # fields used by compatibility code, but cut only structural duplicates.
        for guide in self._guides:
            self._compact_raw(guide)

    @staticmethod
    def _compact_raw(guide: Guide) -> None:
        """A part or chapter made from an old section also carries its steps."""
        chapters = [chapter for part in guide.parts for chapter in part.chapters]
        series = [row for chapter in chapters for row in chapter.series]
        for node in (guide, *guide.sections, *guide.parts, *chapters, *series):
            raw = node.raw if isinstance(node.raw, dict) else {}
            object.__setattr__(node, "raw", {
                key: value for key, value in raw.items() if key not in _TYPED_CHILDREN
            })

    def _achievement_name(self, achievement_id: int) -> str | None:
        provider = self.achievement_provider
        if getattr(provider, "_loaded", False):
            achievement = provider.get_by_id(int(achievement_id))
            if achievement is not None:
                return achievement.name
        return _achievement_name_index(provider.data_dir).get(int(achievement_id))


__all__ = ["IndexedGuideProvider"]
