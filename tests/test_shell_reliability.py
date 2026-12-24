from __future__ import annotations

import inspect
import linecache
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from queue import Queue
from threading import Lock
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

import main
from app.preload import StartupPreloader
from main import AtlasWindow


class AbandonedPreloadPriorityTests(unittest.TestCase):
    """V4-09: a page the user left must not keep its preload in the foreground."""

    def _shell(self, *tasks: str, pending: str = ""):
        return type("Shell", (), {
            "preload_user_tasks": set(tasks),
            "preload_state_lock": Lock(),
            "pending_page_name": pending,
            "preload_retry_priority": {task: True for task in tasks},
        })()

    def test_leaving_craft_or_quests_drops_their_user_priority(self) -> None:
        shell = self._shell("craft", "quests", "encyclopedia")
        main.release_abandoned_preload_priority(shell, "Home")
        self.assertEqual(shell.preload_user_tasks, set())
        self.assertEqual(shell.preload_retry_priority,
                         {"craft": False, "quests": False, "encyclopedia": False})

    def test_visible_or_pending_owner_and_unknown_tasks_keep_priority(self) -> None:
        shell = self._shell("craft", "quests", "encyclopedia", "other")
        main.release_abandoned_preload_priority(shell, "Craft")
        self.assertEqual(shell.preload_user_tasks, {"craft", "other"})
        shell = self._shell("craft", pending="Craft")
        main.release_abandoned_preload_priority(shell, "Home")
        self.assertEqual(shell.preload_user_tasks, {"craft"})

    def test_runtime_starts_once_the_abandoned_craft_page_is_left(self) -> None:
        started: list[str] = []
        deferred: list[object] = []
        shell = self._shell("craft")
        shell.quit_requested = False
        shell._background_services_stopped = False
        shell.start_runtime = lambda: None
        shell._schedule_owned_callback = lambda _delay, callback: deferred.append(callback)
        shell._runtime_client_mapping_signature = lambda: "client"
        shell._ensure_runtime = lambda: type("Runtime", (), {
            "start": lambda _self: started.append("runtime")})()
        AtlasWindow.start_runtime(shell)
        self.assertEqual((started, len(deferred)), ([], 1))
        main.release_abandoned_preload_priority(shell, "Home")
        AtlasWindow.start_runtime(shell)
        self.assertEqual(started, ["runtime"])


    def test_bridged_user_start_lets_the_live_mark_decide_priority(self) -> None:
        from app import background_work
        from app.background_work import PreloadUserTaskSet

        # Cleanup even if an assertion fails: the mark is process-wide.
        self.addCleanup(background_work.release_preload_user_priority, "craft")

        class ImmediateThread:
            def __init__(self, *, target, name: str, daemon: bool) -> None:
                self.target = target

            def start(self) -> None:
                self.target()

        class Timer:
            def start(self) -> None:
                return None

        seen: list[dict] = []

        @contextmanager
        def priority(**kwargs):
            seen.append(kwargs)
            yield

        for tasks in (PreloadUserTaskSet(), set()):
            shell = type("Shell", (), {
                "preload_started": False,
                "preload_finished": True,
                "preload_states": {"craft": main.PRELOAD_IDLE},
                "preload_state_lock": Lock(),
                "preload_user_tasks": tasks,
                "preload_queue": Queue(),
                "preload_poll_timer": Timer(),
                "refresh_preload_popup": lambda self: None,
            })()
            with (
                patch.object(main, "Thread", ImmediateThread),
                patch.object(main, "background_io_priority", priority),
                patch.object(main, "build_craft_preload", return_value={"items": [1]}),
                patch("app.background_work.promote_background_thread", return_value=False),
            ):
                AtlasWindow.start_preload(shell, "craft", user_requested=True)
        # Bridged: the registry mark (cleared if the page was left first)
        # decides; a plain set keeps the historical forced foreground.
        self.assertEqual(seen, [{"foreground": False}, {"foreground": True}])


class ShellReliabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.runtime_patch = patch.object(AtlasWindow, "start_runtime", return_value=None)
        self.tray_patch = patch.object(AtlasWindow, "setup_tray", return_value=None)
        self.runtime_patch.start()
        self.tray_patch.start()

    def tearDown(self) -> None:
        self.tray_patch.stop()
        self.runtime_patch.stop()

    def test_set_status_keeps_last_message_instead_of_discarding_it(self) -> None:
        window = AtlasWindow(initial_preload={})
        window.set_status("Runtime Python actif.")
        self.assertEqual(window.last_status_text, "Runtime Python actif.")
        window.deleteLater()

    def test_preload_worker_has_fatal_completion_path(self) -> None:
        source = inspect.getsource(AtlasWindow.start_preload)
        self.assertIn("_fatal_error", source)
        self.assertIn('"_complete": True', source)
        self.assertIn("LOGGER.exception", source)

    def test_craft_preload_skips_expensive_adapter_when_catalogue_is_empty(self) -> None:
        import app.craft_preload as craft_preload

        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = Path(temp_dir) / "custom-user" / "data" / "local" / "dofus_data.sqlite"
            database_path.parent.mkdir(parents=True)
            connection = sqlite3.connect(database_path)
            try:
                connection.execute("CREATE TABLE items (id INTEGER PRIMARY KEY)")
                connection.commit()
            finally:
                connection.close()

            # The launcher selects the persistent user database through the
            # canonical config; bundled data is immutable after installation.
            config = replace(craft_preload.DEFAULT_CONFIG, sqlite_path=database_path)
            with (
                patch.object(craft_preload, "DEFAULT_CONFIG", config),
                patch("local_dofus_data.compatibility_adapter.LocalCompatibilityAdapter") as adapter,
            ):
                payload = craft_preload.build_compact_craft_preload()
                adapter.assert_not_called()

        self.assertEqual(payload["items"], [])
        # An existing but empty SQLite catalogue must not report Craft ready.
        self.assertFalse(payload["_prepared"])
        self.assertTrue(payload["_lazy_items"])
        self.assertEqual(payload.get("_skipped_reason"), "catalogue Craft local vide")

    def test_default_preload_request_schedules_quest_index_once(self) -> None:
        class Timer:
            started = False

            def start(self) -> None:
                self.started = True

        shell = type(
            "Shell",
            (),
            {
                "preload_started": False,
                "preload_finished": False,
                "preload_states": {"quests": main.PRELOAD_IDLE, "craft": main.PRELOAD_IDLE},
                "preload_state_lock": Lock(),
                "preload_user_tasks": set(),
                "preload_queue": Queue(),
                "preload_poll_timer": Timer(),
                "refresh_preload_popup": lambda self: None,
            },
        )()
        with (
            patch.object(main, "Thread") as thread,
            patch.object(main, "build_craft_preload") as craft,
            patch.object(main, "build_quest_preload") as quests,
        ):
            AtlasWindow.start_preload(shell)

        thread.assert_called_once()
        craft.assert_not_called()
        quests.assert_not_called()
        self.assertTrue(shell.preload_started)
        self.assertTrue(shell.preload_poll_timer.started)
        self.assertEqual(shell.preload_states["quests"], main.PRELOAD_LOADING)

    def test_craft_preload_runs_once_in_background_priority_and_queues_result(self) -> None:
        events: list[str] = []

        @contextmanager
        def priority():
            events.append("priority-enter")
            try:
                yield
            finally:
                events.append("priority-exit")

        class ImmediateThread:
            created = 0

            def __init__(self, *, target, name: str, daemon: bool) -> None:
                self.target = target
                self.name = name
                self.daemon = daemon
                self.__class__.created += 1

            def start(self) -> None:
                events.append("worker-start")
                self.target()

        class Timer:
            starts = 0

            def start(self) -> None:
                self.starts += 1

        shell = type(
            "Shell",
            (),
            {
                "preload_started": False,
                "preload_finished": True,
                "preload_states": {"quests": main.PRELOAD_IDLE, "craft": main.PRELOAD_IDLE},
                "preload_state_lock": Lock(),
                "preload_user_tasks": set(),
                "preload_queue": Queue(),
                "preload_poll_timer": Timer(),
                "refresh_preload_popup": lambda self: None,
            },
        )()
        with (
            patch.object(main, "Thread", ImmediateThread),
            patch.object(main, "background_io_priority", priority),
            patch.object(
                main,
                "build_craft_preload",
                side_effect=lambda: events.append("craft") or {"items": [42]},
            ) as craft,
            patch.object(main, "build_quest_preload") as quests,
        ):
            AtlasWindow.start_preload(shell, prefer_quests=False)
            AtlasWindow.start_preload(shell, prefer_quests=False)

        self.assertEqual(ImmediateThread.created, 1)
        self.assertEqual(craft.call_count, 1)
        quests.assert_not_called()
        self.assertEqual(shell.preload_poll_timer.starts, 1)
        self.assertEqual(
            shell.preload_queue.get_nowait(),
            {
                "craft": {"items": [42]},
                "_preload_task": "craft",
                "_complete": True,
            },
        )
        self.assertEqual(events, ["worker-start", "priority-enter", "craft", "priority-exit"])

    def test_craft_preload_error_keeps_the_existing_queue_contract(self) -> None:
        class ImmediateThread:
            def __init__(self, *, target, name: str, daemon: bool) -> None:
                self.target = target

            def start(self) -> None:
                self.target()

        class Timer:
            def start(self) -> None:
                return None

        shell = type(
            "Shell",
            (),
            {
                "preload_started": False,
                "preload_finished": True,
                "preload_states": {"quests": main.PRELOAD_IDLE, "craft": main.PRELOAD_IDLE},
                "preload_state_lock": Lock(),
                "preload_user_tasks": set(),
                "preload_queue": Queue(),
                "preload_poll_timer": Timer(),
                "refresh_preload_popup": lambda self: None,
            },
        )()
        with (
            patch.object(main, "Thread", ImmediateThread),
            patch.object(
                main,
                "build_craft_preload",
                side_effect=RuntimeError("craft indisponible"),
            ),
            patch.object(main.LOGGER, "exception") as logged,
        ):
            AtlasWindow.start_preload(shell, prefer_quests=False)

        logged.assert_called_once()
        self.assertEqual(
            shell.preload_queue.get_nowait(),
            {
                "craft": {"errors": ["craft indisponible"]},
                "_preload_task": "craft",
                "_fatal_error": "craft indisponible",
                "_complete": True,
            },
        )

    def test_background_preload_defers_while_a_user_requested_task_is_loading(self) -> None:
        scheduled: list[tuple[str, bool, int]] = []
        shell = type(
            "Shell",
            (),
            {
                "preload_started": True,
                "preload_finished": False,
                "preload_states": {
                    "quests": main.PRELOAD_IDLE,
                    "craft": main.PRELOAD_LOADING,
                },
                "preload_state_lock": Lock(),
                "preload_user_tasks": {"craft"},
                "_schedule_preload_retry": lambda self, task, *, user_requested, delay_ms: scheduled.append(
                    (task, user_requested, delay_ms)
                ),
            },
        )()

        with patch.object(main, "Thread") as thread:
            AtlasWindow.start_preload(shell, "quests")

        thread.assert_not_called()
        self.assertEqual(scheduled, [("quests", False, 180)])
        self.assertEqual(shell.preload_states["quests"], main.PRELOAD_IDLE)

    def test_startup_preload_has_timeout_guard(self) -> None:
        entrypoint_source = inspect.getsource(main.run_startup_preload)
        runner_source = inspect.getsource(StartupPreloader.run)
        self.assertIn("STARTUP_PRELOAD_TIMEOUT_SECONDS", entrypoint_source)
        self.assertIn("monotonic() - started_at", runner_source)

    def test_start_drops_the_module_sources_kept_by_pyside(self) -> None:
        class Stop(Exception):
            pass

        self.assertTrue(linecache.getlines(main.__file__))
        with (patch.object(main, "SingleInstanceGuard") as guard,
              patch.object(main, "configure_logging"),
              patch.object(main, "enable_dpi_awareness", side_effect=Stop),
              patch.object(sys, "excepthook", sys.excepthook)):
            guard.return_value.acquire.return_value = True
            with self.assertRaises(Stop):
                main.main()
        self.assertNotIn(main.__file__, linecache.cache)
        # A traceback still finds its source line afterwards.
        self.assertTrue(linecache.getlines(main.__file__))

    def test_startup_preload_keeps_heavy_modules_lazy(self) -> None:
        entrypoint_source = inspect.getsource(main.run_startup_preload)
        main_source = inspect.getsource(main.main)
        self.assertIn("Index des quêtes", entrypoint_source)
        self.assertNotIn("build_craft_preload", entrypoint_source)
        self.assertNotIn("build_quest_related_preload", entrypoint_source)
        self.assertNotIn("finish_startup_preload", main_source)

    def test_shell_source_no_longer_contains_known_mojibake_labels(self) -> None:
        source = inspect.getsource(main.AtlasWindow)
        for broken in ("Encyclop?die", "Qu?tes", "Succ?s", "Chasse au tr?sor", "int?gr?"):
            self.assertNotIn(broken, source)


if __name__ == "__main__":
    unittest.main()
