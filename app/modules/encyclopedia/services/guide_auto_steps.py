"""Steps of the Atlas guides ticked when the game itself confirms their quests.

A step is ticked once, for one character, when the network confirms the end of one
of its quests and all of them are finished. A step without a quest stays manual.
What was ticked, or taken back by hand, is kept beside the progress file, whose
format does not change: a step met here once is never ticked again alone.
"""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.core.file_stamp import mtime_size_stamp
from app.core.json_store import read_json_validated, write_json_atomic
from app.core.live_network import follow_confirmed_quests
from app.core.logger import get_runtime_logger
from app.core.progress_coordinator import complete_progress_root, empty_progress_payload, progress_characters_for_validation

if TYPE_CHECKING:
    from app.modules.encyclopedia.services.guide_atlas_library import AtlasGuideLibrary
    from app.modules.encyclopedia.services.guide_progress_service import GuideProgressService
    from app.modules.encyclopedia.services.quest_progress_service import QuestProgressService

MARKS_NAME = "guide_auto_steps.json"
AUTO, REFUSED = "auto", "refused"  # ticked by Atlas; unticked by hand
_HERE = re.compile(r"\b(?:commencer|terminer|finir|valider) (?:aussi )?(?:la quête )?(?:« ?)?$")


def _marks_error(payload: Any) -> str | None:
    characters, error = progress_characters_for_validation(payload)
    if error is not None:
        return error
    for guides in characters.values():
        for steps in guides.values():
            if not isinstance(steps, dict) or any(mark not in (AUTO, REFUSED) for mark in steps.values()):
                return "marques d'étapes inconnues"
    return None


class GuideStepMarks:
    """character -> guide -> step -> mark. Whoever writes holds the lock of the progress file."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._stamp: object = None
        self._payload: dict[str, Any] | None = None

    def _read(self) -> dict[str, Any]:
        stamp = mtime_size_stamp(self.path)
        if self._payload is None or stamp != self._stamp:
            self._payload = complete_progress_root(read_json_validated(self.path, empty_progress_payload(), _marks_error))
            self._stamp = stamp
        return self._payload

    def of(self, character_key: str, guide_id: str) -> Mapping[str, str]:
        return self._read()["characters"].get(character_key, {}).get(guide_id, {})

    def put(self, mark: str, character_keys: Iterable[str], guides: Mapping[str, Iterable[str]]) -> None:
        payload = self._read()
        try:
            for key in character_keys:
                own = payload["characters"].setdefault(key, {})
                for guide_id, steps in guides.items():
                    own.setdefault(guide_id, {}).update(dict.fromkeys(steps, mark))
            write_json_atomic(self.path, payload)
        finally:
            self._payload = None  # what is on disk is the only truth


def step_quests(step: Mapping[str, Any]) -> frozenset[int]:
    """The quests a step waits for; none when no quest starts, moves or ends there."""
    here = {int(quest) for quest in step["quests"]}
    named = set(here)
    for line in step["lines"]:
        before = ""
        for run in line["t"]:
            if len(run) > 2 and run[1] == "quest":
                named.add(int(run[2]))
                if _HERE.search(before) and not before.startswith("Conseil"):
                    here.add(int(run[2]))
            before += run[0]
    return frozenset(named) if here else frozenset()


class GuideAutoSteps:
    """Turns a confirmed end of quest into ticks, in every Atlas guide at once."""

    def __init__(self, progress: GuideProgressService | None = None, library: AtlasGuideLibrary | None = None) -> None:
        self._progress, self._library = progress, library
        self._steps: dict[int, list[tuple[str, str, frozenset[int]]]] | None = None

    def _by_quest(self) -> dict[int, list[tuple[str, str, frozenset[int]]]]:
        if self._steps is None:
            from app.modules.encyclopedia.services.guide_atlas_library import PREFIX, AtlasGuideLibrary

            library = self._library or AtlasGuideLibrary()
            found: dict[int, list[tuple[str, str, frozenset[int]]]] = defaultdict(list)
            for name in library.rows():
                try:
                    steps = library.load(name)["steps"]
                except (OSError, ValueError):
                    get_runtime_logger().exception("Guide %s illisible : pas de validation automatique.", name)
                    continue
                for step in steps:
                    quests = step_quests(step)
                    for quest in quests:
                        found[quest].append((f"{PREFIX}{name}", f"source:{name}:{step['id']}", quests))
            self._steps = dict(found)
        return self._steps

    def confirm(self, character_key: str, quest_ids: Collection[int], quests: QuestProgressService) -> bool:
        """The network says these quests are finished; true when a step was ticked."""
        by_quest = self._by_quest()
        finished = quests.completed_quest_ids(character_key)
        done: dict[str, set[str]] = defaultdict(set)
        for quest in quest_ids:
            for guide_id, step_id, needed in by_quest.get(quest, ()):
                if needed <= finished:
                    done[guide_id].add(step_id)
        if not done:
            return False
        if self._progress is None:
            from app.modules.encyclopedia.services.guide_progress_service import GuideProgressService

            self._progress = GuideProgressService()
        return self._progress.tick_confirmed_steps(character_key, done)


def follow_the_network() -> None:
    """Called once at startup: from then on, confirmed quests tick their steps."""
    follow_confirmed_quests(GuideAutoSteps().confirm)


__all__ = ["AUTO", "MARKS_NAME", "REFUSED", "GuideAutoSteps", "GuideStepMarks", "follow_the_network", "step_quests"]
