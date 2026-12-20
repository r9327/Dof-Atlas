"""Sourced Almanax data and visible calendar/Home interactions."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from time import time
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QDate
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication

from app.services.almanax_service import (
    AlmanaxDataService, AlmanaxDay, parse_almanax_day,
)


def _source_day(key: str = "2026-11-18") -> dict:
    # Synthetic fixture matching documented Dofusdude Dofus 3 API fields.
    # No assertion below claims these are actual Dofus offerings/bonuses.
    return {
        "date": key,
        "tribute": {
            "item": {
                "name": "Objet de test",
                "image_urls": {"icon": "https://api.dofusdu.de/dofus3/v1/img/item/test-64.png"},
            },
            "quantity": 5,
        },
        "reward_kamas": 2500,
        "bonus": {
            "description": "Bonus de test.",
            "type": {"name": "Catégorie de test"},
        },
    }


class AlmanaxSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_parse_real_dofus3_schema(self):
        day = parse_almanax_day(_source_day(), "2026-11-18")
        self.assertEqual(
            day,
            AlmanaxDay(
                "2026-11-18", "Objet de test", 5,
                "Bonus de test.", "Catégorie de test",
                reward_kamas=2500, item_icon_url="https://api.dofusdu.de/dofus3/v1/img/item/test-64.png",
            ),
        )

    def test_never_invent_offering_on_wrong_or_empty_source(self):
        self.assertIsNone(parse_almanax_day(_source_day(), "2026-11-19"))
        self.assertIsNone(parse_almanax_day({"date": "2026-11-18"}, "2026-11-18"))
        self.assertIsNone(parse_almanax_day([], "2026-11-18"))
        self.assertIsNone(parse_almanax_day(_source_day(), "invalid-day"))
        partial = _source_day()
        del partial["tribute"]
        day = parse_almanax_day(partial, "2026-11-18")
        self.assertEqual(day.offering, "")
        self.assertEqual(day.quantity, 0)
        self.assertEqual(day.bonus, "Bonus de test.")

    def test_source_reward_and_image_are_source_bound(self):
        supplied = _source_day()
        supplied["reward_kamas"] = -500
        supplied["tribute"]["item"]["image_urls"]["icon"] = (
            "https://invalid.example/pretend-offering.png"
        )
        day = parse_almanax_day(supplied, "2026-11-18")
        self.assertEqual(day.reward_kamas, 0)
        self.assertEqual(day.item_icon_url, "")
        self.assertEqual(day.offering, "Objet de test")
        self.assertEqual(day.quantity, 5)

    def test_cached_item_image_is_emitted_for_requested_date(self):
        with tempfile.TemporaryDirectory() as folder:
            service = AlmanaxDataService(
                cache_path=Path(folder) / "almanax.json",
            )
            source = parse_almanax_day(_source_day(), "2026-11-18")
            self.assertIsNotNone(source)
            image = QPixmap(16, 16)
            service._icon_cache[source.item_icon_url] = image
            found = []
            service.itemIconAvailable.connect(
                lambda key, icon: found.append((key, icon))
            )
            try:
                service._request_item_icon(source)
                self.assertEqual(len(found), 1)
                self.assertEqual(found[0][0], "2026-11-18")
                self.assertEqual(found[0][1].size(), image.size())
                self.assertFalse(service._icon_pending)
            finally:
                service.deleteLater()

    def test_almanax_disk_and_memory_cache_keep_only_newest_days(self):
        import json
        from datetime import date, timedelta
        from app.services.almanax_service import MAX_CACHE_DAYS

        with tempfile.TemporaryDirectory() as folder:
            cache_path = Path(folder) / "almanax.json"
            days = {}
            total = MAX_CACHE_DAYS + 6
            now = time()
            # Deliberately store newest days first: slicing the last keys
            # would retain the six oldest records instead.
            for index in reversed(range(total)):
                key = (date(2026, 1, 1) + timedelta(days=index)).isoformat()
                days[key] = {
                    "payload": _source_day(key),
                    "fetched_at": now - (total - index),
                }
            cache_path.write_text(
                json.dumps({"days": days}), encoding="utf-8",
            )
            service = AlmanaxDataService(cache_path=cache_path)
            try:
                latest = (date(2026, 1, 1)
                          + timedelta(days=total - 1)).isoformat()
                oldest = date(2026, 1, 1).isoformat()
                self.assertEqual(len(service._cache), MAX_CACHE_DAYS)
                self.assertIn(latest, service._cache)
                self.assertNotIn(oldest, service._cache)

                extra_key = "2026-07-01"
                extra_day = parse_almanax_day(
                    _source_day(extra_key), extra_key,
                )
                service._cache[extra_key] = (extra_day, now)
                service._persist_cache()
                self.assertEqual(len(service._cache), MAX_CACHE_DAYS)
                self.assertIn(extra_key, service._cache)
                stored = json.loads(cache_path.read_text(encoding="utf-8"))
                self.assertEqual(len(stored["days"]), MAX_CACHE_DAYS)
            finally:
                service.deleteLater()

    def test_old_icon_reply_cannot_discard_new_pending_reply(self):
        with tempfile.TemporaryDirectory() as folder:
            service = AlmanaxDataService(
                cache_path=Path(folder) / "almanax.json",
            )
            url = "https://api.dofusdu.de/dofus3/v1/img/item/test.png"
            current_reply = Mock()
            old_reply = Mock()
            service._icon_pending[url] = (
                current_reply, {"2026-11-18"},
            )
            try:
                service._finish_item_icon(url, old_reply)
                self.assertIn(url, service._icon_pending)
                self.assertIs(service._icon_pending[url][0], current_reply)
                old_reply.deleteLater.assert_called_once_with()
                current_reply.deleteLater.assert_not_called()
            finally:
                service._icon_pending.clear()
                service.deleteLater()

    def test_offline_cache_survives_service_recreation_and_skips_http(self):
        with tempfile.TemporaryDirectory() as folder:
            cache_path = Path(folder) / "almanax.json"
            first = AlmanaxDataService(cache_path=cache_path)
            day = parse_almanax_day(_source_day(), "2026-11-18")
            first._cache[day.date] = (day, time())
            first._persist_cache()
            second = AlmanaxDataService(cache_path=cache_path)
            seen = []
            second.dayAvailable.connect(
                lambda key, value, cached: seen.append((key, value, cached))
            )
            try:
                from unittest.mock import patch

                with patch.object(second, "_request_item_icon") as image_request:
                    self.assertTrue(second.request_day("2026-11-18"))
                    image_request.assert_called_once_with(day)
                self.assertEqual(seen, [("2026-11-18", day, True)])
                self.assertEqual(second._pending, {})
                self.assertFalse(second.request_day("not-a-day"))
            finally:
                first.deleteLater()
                second.deleteLater()
                self.app.processEvents()


class AlmanaxUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_home_card_displays_sourced_offering_and_cache_provenance(self):
        from app.pages.home_page import HomePage

        page = HomePage()
        day = AlmanaxDay(
            "2026-11-18", "Objet de test", 5,
            "Bonus de test.", "Catégorie de test",
        )
        try:
            page.set_almanax_day(day)
            self.assertIn("5 × Objet de test", page.almanax_text.text())
            self.assertIn("Bonus de test.", page.almanax_text.text())
            self.assertIn("Dofusdude", page.almanax_badge.text())
            image = QPixmap(24, 24)
            page.set_almanax_item_icon("2026-11-19", image)
            self.assertTrue(page.almanax_item_icon.pixmap().isNull())
            page.set_almanax_item_icon("2026-11-18", image)
            self.assertFalse(page.almanax_item_icon.pixmap().isNull())
            page.set_almanax_day(day, cached=True)
            self.assertIn("cache", page.almanax_badge.text())
            page.set_almanax_unavailable("2026-11-18")
            self.assertIn("5 × Objet de test", page.almanax_text.text())
            page.set_almanax_loading("2026-11-19")
            self.assertNotIn("Objet de test", page.almanax_text.text())
            page.set_almanax_unavailable("2026-11-19")
            self.assertIn("Données indisponibles", page.almanax_badge.text())
        finally:
            page.deleteLater()
            self.app.processEvents()

    def test_home_almanax_rearms_single_midnight_refresh(self):
        from main import AtlasWindow

        shell = Mock()
        shell.quit_requested = False
        AtlasWindow._refresh_almanax_today(shell)
        today = QDate.currentDate().toString("yyyy-MM-dd")
        shell.home_page.set_almanax_loading.assert_called_once_with(today)
        shell._request_almanax_day.assert_called_once_with(today)
        shell._almanax_rollover_timer.start.assert_called_once()
        delay = shell._almanax_rollover_timer.start.call_args.args[0]
        self.assertGreater(delay, 0)
        self.assertLessEqual(delay, 26 * 60 * 60 * 1000)

        shell.quit_requested = True
        AtlasWindow._refresh_almanax_today(shell)
        shell._request_almanax_day.assert_called_once_with(today)
        shell._almanax_rollover_timer.start.assert_called_once()

    def test_calendar_selects_future_date_and_offers_manual_refresh(self):
        from main import AtlasWindow

        shell = Mock()
        page = AtlasWindow.create_almanax_page(shell)
        try:
            selected = page.calendar.selectedDate()
            shell._request_almanax_day.assert_called_with(
                selected.toString("yyyy-MM-dd")
            )
            # Always exercise a real selection change, including on December 1.
            future = selected.addDays(2)
            future_key = future.toString("yyyy-MM-dd")
            shell._request_almanax_day.reset_mock()
            page.calendar.setSelectedDate(future)
            self.app.processEvents()
            shell._request_almanax_day.assert_called_with(future_key)
            from app.ui.components import AtlasButton

            previous = page.findChild(AtlasButton, "AlmanaxPreviousDayButton")
            following = page.findChild(AtlasButton, "AlmanaxNextDayButton")
            today = page.findChild(AtlasButton, "AlmanaxTodayButton")
            self.assertIsNotNone(previous)
            self.assertIsNotNone(following)
            self.assertIsNotNone(today)
            previous.click()
            self.assertEqual(page.calendar.selectedDate(), future.addDays(-1))
            following.click()
            self.assertEqual(page.calendar.selectedDate(), future)
            today.click()
            self.assertEqual(page.calendar.selectedDate(), QDate.currentDate())
            page.calendar.setSelectedDate(future)
            shell._request_almanax_day.reset_mock()
            button = page.findChild(AtlasButton, "AlmanaxRefreshButton")
            self.assertIsNotNone(button)
            button.click()
            shell._request_almanax_day.assert_called_once_with(
                future_key, refresh=True,
            )
        finally:
            page.deleteLater()
            self.app.processEvents()

    def test_calendar_displays_sourced_kamas_and_actual_item_artwork(self):
        from main import AtlasWindow

        shell = Mock()
        shell.quit_requested = False
        page = AtlasWindow.create_almanax_page(shell)
        day = parse_almanax_day(_source_day(), "2026-11-18")
        try:
            page.calendar.setSelectedDate(QDate(2026, 11, 18))
            AtlasWindow._on_almanax_day_available(
                shell, "2026-11-18", day, False,
            )
            self.assertIn("2 500 kamas", page.day_detail.text())
            image = QPixmap(32, 32)
            AtlasWindow._on_almanax_item_icon_available(
                shell, "2026-11-18", image,
            )
            self.assertFalse(page.offering_icon.pixmap().isNull())
            page.calendar.setSelectedDate(QDate(2026, 11, 19))
            self.assertTrue(page.offering_icon.pixmap().isNull())
        finally:
            page.deleteLater()
            self.app.processEvents()

    def test_late_day_response_cannot_replace_other_selected_date(self):
        from main import AtlasWindow

        shell = Mock()
        shell.quit_requested = False
        page = AtlasWindow.create_almanax_page(shell)
        day = AlmanaxDay(
            "2026-11-18", "Objet", 3, "Bonus réel de test", "Divers",
        )
        try:
            page.calendar.setSelectedDate(QDate(2026, 12, 1))
            before = page.day_detail.text()
            AtlasWindow._on_almanax_day_available(shell, "2026-11-18", day, False)
            self.assertEqual(page.day_detail.text(), before)
            # A delayed response for today still updates Home, not the page.
            today = QDate.currentDate().toString("yyyy-MM-dd")
            today_day = AlmanaxDay(today, "Objet", 3, "Bonus réel de test", "Divers")
            AtlasWindow._on_almanax_day_available(shell, today, today_day, False)
            shell.home_page.set_almanax_day.assert_called_once_with(
                today_day, cached=False,
            )
            self.assertEqual(page.day_detail.text(), before)
        finally:
            page.deleteLater()
            self.app.processEvents()


    def test_cached_day_answering_synchronously_reaches_the_new_page(self):
        from main import AtlasWindow

        shell = Mock()
        shell.quit_requested = False

        def cached_reply(day_key, refresh=False):
            # AlmanaxDataService.request_day emits a cached day inline.
            AtlasWindow._on_almanax_day_available(
                shell, day_key, AlmanaxDay(day_key, "Objet", 3, "Bonus", "Divers"), True,
            )

        shell._request_almanax_day.side_effect = cached_reply
        page = AtlasWindow.create_almanax_page(shell)
        try:
            self.assertIn("Offrande : 3 × Objet", page.day_detail.text())
            self.assertEqual(page.status_badge.text(), "Dofusdude · cache local")
        finally:
            page.deleteLater()
            self.app.processEvents()


class AlmanaxPageIsolationTests(unittest.TestCase):
    """The page opens, works offline and closes without the shell."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def _page(self):
        from app.pages.almanax_page import AlmanaxPage

        request_day, go_home = Mock(), Mock()
        page = AlmanaxPage(request_day=request_day, go_home=go_home)
        page.load_selected_day()
        self.addCleanup(self.app.processEvents)
        self.addCleanup(page.deleteLater)
        return page, request_day, go_home

    def test_opening_requests_today_and_breadcrumb_goes_home(self):
        from app.ui.components import AtlasButton

        page, request_day, go_home = self._page()
        today = QDate.currentDate().toString("yyyy-MM-dd")
        request_day.assert_called_once_with(today)
        self.assertEqual(page.selected_day_key(), today)
        home = [b for b in page.findChildren(AtlasButton) if b.text() == "Accueil"]
        self.assertEqual(len(home), 1)
        home[0].click()
        go_home.assert_called_once_with()

    def test_offline_day_shows_unavailable_and_hides_stale_artwork(self):
        page, _request_day, _go_home = self._page()
        key = page.selected_day_key()
        page.show_item_icon(key, QPixmap(32, 32))
        self.assertFalse(page.offering_icon.isHidden())
        page.show_unavailable(key)
        self.assertEqual(page.status_badge.text(), "Données indisponibles")
        self.assertIn("Vérifiez la connexion", page.day_detail.text())
        self.assertTrue(page.offering_icon.isHidden())
        self.assertTrue(page.offering_icon.pixmap().isNull())

    def test_cached_day_is_labelled_as_local_cache(self):
        page, _request_day, _go_home = self._page()
        key = page.selected_day_key()
        page.show_day(key, AlmanaxDay(key, "Objet", 3, "Bonus", "Divers"), True)
        self.assertEqual(page.status_badge.text(), "Dofusdude · cache local")
        self.assertIn("Offrande : 3 × Objet", page.day_detail.text())
        page.show_day("1999-01-01", AlmanaxDay("1999-01-01", "Autre", 1, "B", ""), False)
        self.assertIn("Offrande : 3 × Objet", page.day_detail.text())

    def test_closing_the_page_sends_no_further_request(self):
        from shiboken6 import isValid

        from app.pages.almanax_page import AlmanaxPage

        request_day = Mock()
        page = AlmanaxPage(request_day=request_day, go_home=Mock())
        page.load_selected_day()
        page.close()
        page.deleteLater()
        self.app.sendPostedEvents(None, 52)  # QEvent.DeferredDelete
        self.assertFalse(isValid(page))
        request_day.assert_called_once()

    def test_shell_import_does_not_load_the_almanax_page(self):
        import subprocess
        import sys

        code = ("import sys, main; "
                "print('app.pages.almanax_page' in sys.modules)")
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
        out = subprocess.run([sys.executable, "-c", code], capture_output=True,
                             text=True, env=env, timeout=120,
                             cwd=Path(__file__).resolve().parents[1])
        self.assertEqual(out.returncode, 0, out.stderr[-2000:])
        self.assertEqual(out.stdout.strip().splitlines()[-1], "False")


if __name__ == "__main__":
    unittest.main()
