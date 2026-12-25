"""Which quests and achievements named by a guide have a sheet in Atlas.

A guide always opens: when the game data cannot be read, nothing has a sheet, so no
arrow is drawn, and the reason goes to the log. The files are looked at again on each
page, so the arrows come back once the data does; an unchanged file is not read twice.
"""
from __future__ import annotations

import logging
from typing import Any

from app.quest_catalog import quest_catalog_cache_signature

_LOGGER = logging.getLogger(__name__)


class GuideSheets:
    def __init__(self, quests: Any, achievements: Any) -> None:
        self._quests, self._achievements = quests, achievements
        self._unread: dict[str, tuple] = {}

    def __call__(self, kind: str, number: int) -> bool:
        """Whether Atlas can open it: a monster has no sheet yet."""
        if kind not in ("quest", "achievement"):
            return False
        files = quest_catalog_cache_signature(self._quests.data_dir) if kind in self._unread else None
        if files is not None and self._unread[kind] == files:
            return False
        try:
            found = self._quests.get_quest(number) is not None if kind == "quest" else self._achievements.is_retained(number)
        except Exception:  # whatever is wrong with the data, the guide stays readable
            self._unread[kind] = quest_catalog_cache_signature(self._quests.data_dir)
            _LOGGER.warning("Données du jeu illisibles : le guide s'ouvre sans flèche vers les fiches.", exc_info=True)
            return False
        self._unread.pop(kind, None)
        return bool(found)


__all__ = ["GuideSheets"]
