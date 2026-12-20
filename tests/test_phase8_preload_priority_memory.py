from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import app.background_work as background_work
import app.modules.encyclopedia.services.related_data_service as related_data_service


class PreloadPriorityBridgeTests(unittest.TestCase):
    def setUp(self) -> None:
        with background_work._PRELOAD_PRIORITY_LOCK:
            background_work._PRELOAD_THREAD_IDS.clear()
            background_work._USER_PRIORITY_TASKS.clear()

    def tearDown(self) -> None:
        with background_work._PRELOAD_PRIORITY_LOCK:
            background_work._PRELOAD_THREAD_IDS.clear()
            background_work._USER_PRIORITY_TASKS.clear()

    def test_user_click_promotes_already_running_preload_without_restarting_it(self) -> None:
        owner = SimpleNamespace(preload_user_tasks=set())
        self.assertTrue(background_work.install_preload_priority_bridge(owner))
        self.assertIsInstance(owner.preload_user_tasks, background_work.PreloadUserTaskSet)

        with background_work._PRELOAD_PRIORITY_LOCK:
            background_work._PRELOAD_THREAD_IDS["craft"] = 4242

        with patch.object(
            background_work,
            "promote_background_thread",
            return_value=True,
        ) as promote:
            owner.preload_user_tasks.add("craft")

        promote.assert_called_once_with(4242)
        self.assertIn("craft", owner.preload_user_tasks)
        with background_work._PRELOAD_PRIORITY_LOCK:
            self.assertIn("craft", background_work._USER_PRIORITY_TASKS)

        owner.preload_user_tasks.discard("craft")
        with background_work._PRELOAD_PRIORITY_LOCK:
            self.assertNotIn("craft", background_work._USER_PRIORITY_TASKS)

    def test_click_before_worker_registration_makes_worker_start_foreground(self) -> None:
        owner = SimpleNamespace(preload_user_tasks=set())
        background_work.install_preload_priority_bridge(owner)
        owner.preload_user_tasks.add("encyclopedia")

        fake_thread = SimpleNamespace(name="DofusAtlasPreload-encyclopedia")
        with (
            patch.object(background_work, "current_thread", return_value=fake_thread),
            patch.object(background_work, "get_native_id", return_value=5151),
        ):
            task = background_work._current_preload_task()
            native_id, foreground = background_work._register_current_preload_worker(task)

        self.assertEqual(task, "encyclopedia")
        self.assertEqual(native_id, 5151)
        self.assertTrue(foreground)
        background_work._unregister_preload_worker(task, native_id)


    def test_leaving_the_page_demotes_the_abandoned_worker(self) -> None:
        owner = SimpleNamespace(preload_user_tasks=set())
        background_work.install_preload_priority_bridge(owner)
        with background_work._PRELOAD_PRIORITY_LOCK:
            background_work._PRELOAD_THREAD_IDS["craft"] = 4242
        with (
            patch.object(background_work, "promote_background_thread", return_value=True),
            patch.object(background_work, "demote_background_thread", return_value=True) as demote,
        ):
            owner.preload_user_tasks.add("craft")
            owner.preload_user_tasks.discard("craft")
        demote.assert_called_once_with(4242)

    def test_names_queued_before_the_bridge_can_be_removed(self) -> None:
        owner = SimpleNamespace(preload_user_tasks={" Craft ", ""})
        self.assertTrue(background_work.install_preload_priority_bridge(owner))
        self.assertEqual(set(owner.preload_user_tasks), {"craft"})
        owner.preload_user_tasks.remove(" CRAFT ")
        self.assertNotIn("craft", background_work._USER_PRIORITY_TASKS)

    def test_finished_worker_is_not_demoted(self) -> None:
        with background_work._PRELOAD_PRIORITY_LOCK:
            background_work._PRELOAD_THREAD_IDS["craft"] = 4242
            background_work._USER_PRIORITY_TASKS.add("craft")
        background_work._unregister_preload_worker("craft", 4242)
        with patch.object(background_work, "demote_background_thread") as demote:
            self.assertFalse(background_work.release_preload_user_priority("craft"))
        demote.assert_not_called()
        self.assertNotIn("craft", background_work._USER_PRIORITY_TASKS)

    def test_user_started_worker_registers_without_lowering_priority(self) -> None:
        fake_thread = SimpleNamespace(name="DofusAtlasPreload-craft")
        with (
            patch.object(background_work, "current_thread", return_value=fake_thread),
            patch.object(background_work, "get_native_id", return_value=6262),
            patch.object(background_work.os, "name", "nt"),
            patch.object(background_work.ctypes, "windll", create=True) as windll,
        ):
            # A real priority value, so only foreground=True can skip lowering.
            windll.kernel32.GetThreadPriority.return_value = 0
            with background_work.background_io_priority(foreground=True):
                with background_work._PRELOAD_PRIORITY_LOCK:
                    self.assertEqual(background_work._PRELOAD_THREAD_IDS["craft"], 6262)
            windll.kernel32.SetThreadPriority.assert_not_called()
        with background_work._PRELOAD_PRIORITY_LOCK:
            self.assertNotIn("craft", background_work._PRELOAD_THREAD_IDS)


    def test_remove_and_pop_also_release_the_user_priority(self) -> None:
        owner = SimpleNamespace(preload_user_tasks=set())
        background_work.install_preload_priority_bridge(owner)
        with background_work._PRELOAD_PRIORITY_LOCK:
            background_work._PRELOAD_THREAD_IDS.update({"craft": 1, "quests": 2})
        with (
            patch.object(background_work, "promote_background_thread", return_value=True),
            patch.object(background_work, "demote_background_thread", return_value=True) as demote,
        ):
            owner.preload_user_tasks.add("craft")
            owner.preload_user_tasks.add("quests")
            owner.preload_user_tasks.remove("craft")
            popped = owner.preload_user_tasks.pop()
        self.assertEqual(popped, "quests")
        self.assertEqual(sorted(call.args[0] for call in demote.call_args_list), [1, 2])
        with background_work._PRELOAD_PRIORITY_LOCK:
            self.assertEqual(background_work._USER_PRIORITY_TASKS, set())

    def test_promotion_racing_the_lowering_is_not_overwritten(self) -> None:
        fake_thread = SimpleNamespace(name="DofusAtlasPreload-quests")

        def set_priority(_handle, priority):
            if priority == background_work._THREAD_PRIORITY_BELOW_NORMAL:
                # The user clicks while the worker is lowering itself.
                with background_work._PRELOAD_PRIORITY_LOCK:
                    background_work._USER_PRIORITY_TASKS.add("quests")
            return True

        with (
            patch.object(background_work, "current_thread", return_value=fake_thread),
            patch.object(background_work, "get_native_id", return_value=7373),
            patch.object(background_work.os, "name", "nt"),
            patch.object(background_work.ctypes, "windll", create=True) as windll,
        ):
            windll.kernel32.GetThreadPriority.return_value = 0
            windll.kernel32.SetThreadPriority.side_effect = set_priority
            with background_work.background_io_priority():
                priorities = [call.args[1] for call in
                              windll.kernel32.SetThreadPriority.call_args_list]
        self.assertEqual(priorities, [background_work._THREAD_PRIORITY_BELOW_NORMAL,
                                      background_work._THREAD_PRIORITY_NORMAL])
        self.assertIn("quests", background_work._USER_PRIORITY_TASKS)


    def test_page_leave_after_the_recheck_is_not_undone(self) -> None:
        import threading

        fake_thread = SimpleNamespace(name="DofusAtlasPreload-quests")
        order: list[str] = []
        leaver: list[threading.Thread] = []

        def set_priority(_handle, priority):
            if priority == background_work._THREAD_PRIORITY_BELOW_NORMAL:
                order.append("lower")
                with background_work._PRELOAD_PRIORITY_LOCK:
                    background_work._USER_PRIORITY_TASKS.add("quests")
            elif priority == background_work._THREAD_PRIORITY_NORMAL and not leaver:
                # The user leaves the page right after the foreground re-check.
                thread = threading.Thread(
                    target=background_work.release_preload_user_priority,
                    args=("quests",),
                )
                leaver.append(thread)
                thread.start()
                thread.join(0.2)
                order.append("raise")
            return True

        def demote(_native_id):
            order.append("demote")
            return True

        try:
            with (
                patch.object(background_work, "current_thread", return_value=fake_thread),
                patch.object(background_work, "get_native_id", return_value=7474),
                patch.object(background_work, "demote_background_thread", side_effect=demote),
                patch.object(background_work.os, "name", "nt"),
                patch.object(background_work.ctypes, "windll", create=True) as windll,
            ):
                windll.kernel32.GetThreadPriority.return_value = 0
                windll.kernel32.SetThreadPriority.side_effect = set_priority
                with background_work.background_io_priority():
                    leaver[0].join(2)
        finally:
            background_work.release_preload_user_priority("quests")
        # The demotion lands after the stale raise, so the worker ends below normal.
        self.assertEqual(order, ["lower", "raise", "demote"])


class LightweightRelatedPreloadTests(unittest.TestCase):
    def setUp(self) -> None:
        with related_data_service._CACHE_LOCK:
            related_data_service._CACHED_CATALOG = None
            related_data_service._CACHED_DATA = None
            related_data_service._BUILD_COUNT = 0

    def tearDown(self) -> None:
        with related_data_service._CACHE_LOCK:
            related_data_service._CACHED_CATALOG = None
            related_data_service._CACHED_DATA = None
            related_data_service._BUILD_COUNT = 0

    def test_zero_guide_progress_preload_returns_before_progress_imports(self) -> None:
        import sys
        import main

        class EmptyGuideProvider:
            @staticmethod
            def load_all():
                return []

        watched = (
            "app.modules.encyclopedia.services.guide_progress_calculator",
            "app.modules.encyclopedia.services.memory_bound_achievement_progress_service",
        )
        before = {name: sys.modules.get(name) for name in watched}
        self.assertEqual(
            main.build_guide_progress_preload(object(), EmptyGuideProvider()),
            ({}, ""),
        )
        for name in watched:
            self.assertIs(sys.modules.get(name), before[name])


    def test_related_preload_keeps_all_rich_runtime_graphs_cold(self) -> None:
        catalog = object()
        with (
            patch.object(related_data_service, "_warm_achievement_source_indexes", return_value=7) as warm_source,
            patch.object(related_data_service, "_warm_achievement_catalogue", return_value=1418) as warm_success,
            patch.object(related_data_service, "_warm_guide_files", return_value=23) as warm_files,
            patch.object(related_data_service, "_warm_guide_catalogue", return_value=20) as warm_guides,
            patch.object(related_data_service, "_warm_guide_items_index", return_value=6) as warm_items,
        ):
            first = related_data_service.build_related_encyclopedia_data(catalog)
            second = related_data_service.build_related_encyclopedia_data(catalog)

        self.assertIs(first, second)
        self.assertIsNone(first.achievement_provider)
        self.assertEqual(first.guide_provider.load_all(), [])
        self.assertIsNone(first.quest_graph)
        self.assertEqual(first.warmed_source_count, 7)
        self.assertEqual(first.warmed_achievement_count, 1418)
        self.assertEqual(first.warmed_guide_file_count, 23)
        self.assertEqual(first.warmed_guide_count, 20)
        self.assertEqual(first.warmed_guide_item_count, 6)
        warm_source.assert_called_once_with()
        warm_success.assert_called_once_with()
        warm_files.assert_called_once_with()
        warm_guides.assert_called_once_with()
        warm_items.assert_called_once_with()
        self.assertEqual(related_data_service.related_data_build_count(), 1)


if __name__ == "__main__":
    unittest.main()
