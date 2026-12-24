from __future__ import annotations

import errno
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.core.json_store import InvalidPersistentJsonError, read_json_resilient
from app.modules.encyclopedia.services.quest_progress_service import QuestProgressService
from app.modules.encyclopedia.views.related_preload_state import RelatedPreloadGate, RelatedPreloadState


_ENDLESS_WRITER = """
import sys
from pathlib import Path
from app.modules.encyclopedia.services.quest_progress_service import QuestProgressService
service = QuestProgressService(Path(sys.argv[1]))
for quest_id in range(1000, 100000):
    service.set_quest_completed("character:1", quest_id, True)
    print(quest_id, flush=True)
"""


class ProgressIncidentTests(unittest.TestCase):
    """V4-34: an incident may cost the last click, never earlier progress."""

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "quest_progress.json"
        self.service = QuestProgressService(self.path)
        self.service.set_quest_completed("character:1", 7, True)

    def _completed(self) -> set[int]:
        return set(QuestProgressService(self.path).completed_quest_ids("character:1"))

    def test_process_killed_while_writing_keeps_every_confirmed_quest(self) -> None:
        for confirmed_before_kill in (1, 5, 12):
            with self.subTest(confirmed_before_kill=confirmed_before_kill):
                before = self._completed()
                writer = subprocess.Popen(
                    [sys.executable, "-c", _ENDLESS_WRITER, str(self.path)],
                    stdout=subprocess.PIPE, text=True,
                    cwd=Path(__file__).resolve().parents[1],
                )
                try:
                    confirmed = {int(writer.stdout.readline()) for _ in range(confirmed_before_kill)}
                finally:
                    writer.kill()
                    confirmed_late = writer.stdout.read()
                    writer.stdout.close()
                    writer.wait(10)
                confirmed.update(int(line) for line in confirmed_late.splitlines(True) if line.endswith("\n"))
                self.assertLessEqual(before | confirmed, self._completed())
                # The dead writer must not leave the file locked.
                self.service.set_quest_completed("character:1", 8, True)
                self.assertIn(8, self._completed())

    def test_disk_full_in_the_middle_of_a_write_keeps_the_previous_file(self) -> None:
        saved = self.path.read_bytes()
        real_fdopen = os.fdopen

        def full_disk(descriptor, *args, **kwargs):
            handle = real_fdopen(descriptor, *args, **kwargs)
            real_write = handle.write

            def write(text):
                real_write(text[: len(text) // 2])
                handle.flush()
                raise OSError(errno.ENOSPC, "No space left on device")

            handle.write = write
            return handle

        with patch("local_dofus_data.utils.os.fdopen", side_effect=full_disk):
            with self.assertRaises(OSError):
                self.service.set_quest_completed("character:1", 9, True)
        self.assertEqual(self.path.read_bytes(), saved)
        self.assertEqual(list(self.path.parent.glob("*.tmp")), [])
        self.assertEqual(self._completed(), {7})
        self.service.set_quest_completed("character:1", 9, True)
        self.assertEqual(self._completed(), {7, 9})

    def test_truncated_file_is_refused_kept_aside_and_restorable(self) -> None:
        backup = self.path.with_name("sauvegarde.json")
        shutil.copy2(self.path, backup)
        truncated = self.path.read_bytes()[:-9]
        self.path.write_bytes(truncated)
        with self.assertRaises(InvalidPersistentJsonError):
            QuestProgressService(self.path).set_quest_completed("character:1", 9, True)
        self.assertEqual(self.path.read_bytes(), truncated)
        kept = list(self.path.parent.glob("*.corrupt.*.bak"))
        self.assertTrue(kept)
        self.assertEqual(kept[0].read_bytes(), truncated)
        os.replace(backup, self.path)
        self.assertEqual(self._completed(), {7})


class FaultInjectionContractsTests(unittest.TestCase):
    def test_missing_json_returns_isolated_empty_state_without_creating_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing.json"
            default = {"completed": []}
            result = read_json_resilient(path, default)
            result["completed"].append(1)
            self.assertEqual(default, {"completed": []})
            self.assertFalse(path.exists())

    def test_unavailable_provider_reaches_explicit_terminal_failure(self) -> None:
        gate = RelatedPreloadGate()
        self.assertTrue(gate.begin())
        gate.mark_failed()
        self.assertEqual(gate.state, RelatedPreloadState.FAILED)
        self.assertFalse(gate.begin())
        self.assertEqual(gate.attempts, 1)


if __name__ == "__main__":
    unittest.main()
