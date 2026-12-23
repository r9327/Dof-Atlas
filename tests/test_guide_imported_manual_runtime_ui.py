from __future__ import annotations

import hashlib
import json
import os
import unittest
from unittest.mock import patch
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QProgressBar, QToolButton

from app.modules.encyclopedia.models.guide import Guide
from app.modules.encyclopedia.widgets.guide_card import GUIDE_ID_ROLE
from app.modules.encyclopedia.services.guide_imported_manual_runtime_service import (
    ImportedSourceManualRuntimeService,
)
from app.modules.encyclopedia.services.guide_trusted_source_package import (
    GuidePackageEntry, GuideTrustedSourcePackage,
)
from app.modules.encyclopedia.views.manual_route_guides_view import (
    ManualRouteGuidesView,
)
from app.modules.encyclopedia.views.shared_manual_guide_view import SharedGuideManualView
from tests.test_guide_imported_manual_runtime_service import _source_route
from tests.test_guide_trusted_source_package import TEST_HEAD, TEST_SOURCE
from tests.test_guide_ultime_manual_ui_navigation import _FakeParticipantService
from tests.imported_source_reader_case import ImportedSourceReaderCase


class ImportedSourceRouterQtTests(ImportedSourceReaderCase):
    def test_metadata_only_source_catalog_reuses_both_home_columns(self):
        # No source factory runs merely to list a title or search by it.
        source_id = self.service.guide_id
        catalog = Guide(
            id=source_id, title="Fictional island route",
            category="iles", category_label="Îles", total_steps=2,
        )
        self.view._imported_source_catalog_provider = (
            lambda: (catalog,) if self.approved else ()
        )
        self.view._runtime_ready = True
        self.approved = True
        with patch.object(self.provider, "search", return_value=[]):
            self.view.refresh_home()
            row = self.view.home_dofus_model.row_for_guide(source_id)
            self.assertGreaterEqual(row, 0)
            self.assertEqual(
                self.view.home_dofus_model.index(row, 0).data(GUIDE_ID_ROLE),
                source_id,
            )
            self.assertNotIn(source_id, self.view._catalog_manual_views)
            self.assertNotIn(source_id, self.view._loaded_imported_source_services)
            self.assertFalse(self.progress_path.exists())
            self.view.search_text = "not-found"
            self.view.refresh_home()
            self.assertEqual(self.view.home_dofus_model.row_for_guide(source_id), -1)
            self.view.search_text = "fictional"
            self.view.refresh_home()
            self.assertGreaterEqual(self.view.home_dofus_model.row_for_guide(source_id), 0)
            self.approved = False
            self.view.refresh_home()
            self.assertEqual(self.view.home_dofus_model.row_for_guide(source_id), -1)

    def test_catalog_refresh_recounts_changed_source_ids_without_hydrating_route(self):
        from dataclasses import replace
        source_id = self.service.guide_id
        summary = Guide(
            id=source_id, title="Fictional island route", category="iles",
            category_label="Îles", total_steps=2, source_step_ids=("first", "second"),
        )
        summaries = [summary]
        self.view._imported_source_catalog_provider = lambda: tuple(summaries)
        self.view._runtime_ready = True
        self.approved = True
        prefix = "source:" + source_id.removeprefix("source_guide:") + ":"
        self.progress.set_manual_step_completed("character:1", source_id, prefix + "first", True)
        self.progress.set_manual_step_completed("character:1", source_id, prefix + "retired", True)
        before = self.progress_path.read_bytes()
        with patch.object(self.provider, "search", return_value=[]):
            self.view.refresh_home()
            self.assertEqual(self.view.home_dofus_model.progress_by_guide[source_id], (1, 2, "En cours"))
            summaries[0] = replace(summary, source_step_ids=("second", "new"))
            self.view.refresh_home()
            self.assertEqual(self.view.home_dofus_model.progress_by_guide[source_id], (0, 2, "Non commencé"))
            self.assertNotIn(source_id, self.view._loaded_imported_source_services)
            self.assertNotIn(source_id, self.view._catalog_manual_views)
        self.assertEqual(self.progress_path.read_bytes(), before)

    def test_source_catalog_must_be_trusted_before_encyclopedia_initialization(self):
        from app.modules.encyclopedia.views.encyclopedia_page import EncyclopediaPage
        with self.assertRaisesRegex(ValueError, "Trusted source catalogue"):
            EncyclopediaPage(
                self.messages.append,
                imported_source_catalog_provider=lambda: (),
            )
        with self.assertRaisesRegex(ValueError, "Trusted source catalogue"):
            EncyclopediaPage(
                self.messages.append,
                imported_source_services={self.service.guide_id: self.service},
                imported_source_authorizer=lambda *_: True,
                imported_source_catalog_provider=[],
            )

    def test_unregistered_source_catalog_never_enters_home(self):
        catalog = Guide(
            id="source_guide:unregistered", title="Fake Guide",
            category="dofus", category_label="Dofus", total_steps=1,
        )
        self.view._imported_source_catalog_provider = lambda: (catalog,)
        self.view._runtime_ready = True
        with patch.object(self.provider, "search", return_value=[]):
            self.view.refresh_home()
            self.assertEqual(self.view.home_dofus_model.row_for_guide(catalog.id), -1)
            self.assertEqual(self.view.result_model.row_for_guide(catalog.id), -1)
            self.assertFalse(self.progress_path.exists())

    def test_encyclopedia_shell_forwards_authorized_sources_only_on_guide_open(self):
        from app.modules.encyclopedia.views.encyclopedia_page import (
            EncyclopediaPage,
        )
        from app.modules.encyclopedia.constants import DUNGEONS_TAB

        root = Path(self.tmp.name)
        with self.assertRaisesRegex(ValueError, "independent authorizer"):
            orphan = EncyclopediaPage(
                self.messages.append,
                quest_provider=self.quests,
                achievement_provider=self.achievements,
                guide_provider=self.provider,
                progress_path=root / "quest_progress.json",
                achievement_progress_path=root / "achievements.json",
                guide_progress_path=self.progress_path,
                profile_path=root / "profiles.json",
                client_index_path=root / "clients.json",
                imported_source_services={self.service.guide_id: self.service},
            )
            orphan.close()

        shell = EncyclopediaPage(
            self.messages.append,
            quest_provider=self.quests,
            achievement_provider=self.achievements,
            guide_provider=self.provider,
            progress_path=root / "quest_progress.json",
            achievement_progress_path=root / "achievements.json",
            guide_progress_path=self.progress_path,
            profile_path=root / "profiles.json",
            client_index_path=root / "clients.json",
            imported_source_services={self.service.guide_id: self.service},
            imported_source_authorizer=lambda _key, _route: self.approved,
            quest_graph=object(),  # Synthetic: no Doduda quest data in Phase 0.
            initial_tab=DUNGEONS_TAB,  # Lazy slot; do not load the Quest catalogue.
        )
        try:
            # No Guide source service is constructed or fetched at Home.
            self.assertIsNone(shell.guides_view)
            self.assertFalse(self.progress_path.exists())
            shell.current_character_key = "character:1"
            reader = shell.ensure_full_guides_view()
            self.assertIs(reader._imported_source_services[self.service.guide_id], self.service)
            self.assertFalse(reader.select_guide(self.service.guide_id))
            self.assertIsNone(reader.current_guide_id)
            self.approved = True
            self.assertTrue(reader.select_guide(self.service.guide_id))
            self.assertIsInstance(reader.stack.currentWidget(), SharedGuideManualView)
            self.assertFalse(self.progress_path.exists())
        finally:
            shell.close()
            shell.deleteLater()
            QApplication.processEvents()

    def test_encyclopedia_forwards_lazy_factory_without_home_hydration(self):
        from app.modules.encyclopedia.views.encyclopedia_page import EncyclopediaPage
        from app.modules.encyclopedia.constants import DUNGEONS_TAB
        root = Path(self.tmp.name)
        factory_calls = []
        source_catalog = lambda: ()

        def build_source():
            factory_calls.append("selected")
            return ImportedSourceManualRuntimeService(
                self.quest_progress, self.achievement_progress, self.progress,
                route=_source_route("fictional-shell"),
            )

        guide_id = "source_guide:fictional-shell"
        with self.assertRaisesRegex(ValueError, "independent authorizer"):
            EncyclopediaPage(
                self.messages.append,
                imported_source_factories={guide_id: build_source},
            )
        self.assertFalse(factory_calls)
        shell = EncyclopediaPage(
            self.messages.append,
            quest_provider=self.quests,
            achievement_provider=self.achievements,
            guide_provider=self.provider,
            progress_path=root / "quest_progress.json",
            achievement_progress_path=root / "achievements.json",
            guide_progress_path=self.progress_path,
            profile_path=root / "profiles.json",
            client_index_path=root / "clients.json",
            imported_source_factories={guide_id: build_source},
            imported_source_authorizer=lambda _id, _route: self.approved,
            imported_source_catalog_provider=source_catalog,
            quest_graph=object(),
            initial_tab=DUNGEONS_TAB,
        )
        try:
            self.assertFalse(factory_calls)
            self.assertIsNone(shell.guides_view)
            reader = shell.ensure_full_guides_view()
            self.assertFalse(factory_calls)
            self.assertIn(guide_id, reader._imported_source_factories)
            self.assertIs(reader._imported_source_catalog_provider, source_catalog)
            reader.current_character_key = "character:1"
            self.approved = True
            self.assertTrue(reader.select_guide(guide_id))
            self.assertEqual(factory_calls, ["selected"])
            old_service = reader._loaded_imported_source_services[guide_id]
            old_card = old_service.cards[0]
            shell.release_runtime()
            self.assertNotIn(guide_id, reader._loaded_imported_source_services)
            self.assertFalse(old_service.can_write_progress())
            old_service.set_page_checked("character:1", old_card, 0, True)
            self.assertFalse(self.progress_path.exists())
            shell.release_runtime()  # Idempotent when the Qt owner closes.
            self.assertEqual(factory_calls, ["selected"])
        finally:
            shell.close()
            shell.deleteLater()
            QApplication.processEvents()

    def test_compact_catalog_dispatches_only_authorized_source_on_click(self):
        from app.modules.encyclopedia.views.encyclopedia_page import EncyclopediaPage
        from app.modules.encyclopedia.views.guide_catalog_view import GuideCatalogView
        from app.modules.encyclopedia.constants import DUNGEONS_TAB
        root = Path(self.tmp.name)
        calls = []
        key = "source_guide:fictional-home"
        other_key = "source_guide:fictional-other-island"
        summary = Guide(id=key, title="Fictional island", category="iles",
                        category_label="Îles", total_steps=2)
        other_summary = Guide(id=other_key, title="Second fictional island",
                              category="iles", category_label="Îles", total_steps=2)
        legacy = Guide(id="legacy-fixture", title="Legacy", category="dofus")

        def factory(guide_key):
            calls.append(guide_key)
            return ImportedSourceManualRuntimeService(
                self.quest_progress, self.achievement_progress, self.progress,
                route=_source_route(guide_key.removeprefix("source_guide:")),
            )

        shell = EncyclopediaPage(
            self.messages.append, quest_provider=self.quests,
            achievement_provider=self.achievements, guide_provider=self.provider,
            progress_path=root / "quest_progress.json",
            achievement_progress_path=root / "achievements.json",
            guide_progress_path=self.progress_path,
            profile_path=root / "profiles.json", client_index_path=root / "clients.json",
            imported_source_factories={
                key: lambda: factory(key),
                other_key: lambda: factory(other_key),
            },
            imported_source_authorizer=lambda _id, _route: self.approved,
            imported_source_catalog_provider=lambda: (
                (summary, other_summary) if self.approved else ()
            ),
            quest_graph=object(), initial_tab=DUNGEONS_TAB,
        )
        try:
            self.approved = True
            shell.current_character_key = "character:1"
            shell._guide_runtime_ready = True
            shell._achievement_ready = False
            with patch.object(self.provider, "load_all", return_value=[legacy]), patch.object(
                self.provider, "search", return_value=[],
            ):
                catalog = shell.ensure_guides_view()
                catalog.hydrate_runtime()
                catalog.library_category = "islands"
                catalog.refresh_home()
                self.assertCountEqual([g.id for g in catalog.visible_guides], [key, other_key])
                self.assertFalse(calls)
                self.assertFalse(shell.navigate_to_guide("source_guide:unknown"))
                self.assertTrue(catalog.select_guide(key))
                reader = shell.guides_view
                self.assertIsNot(reader, catalog)
                self.assertEqual(calls, [key])
                self.assertEqual(reader.current_guide_id, key)

                old_service = reader._loaded_imported_source_services[key]
                first_card = old_service.cards[0]
                old_service.set_page_checked("character:1", first_card, 0, True)
                self.assertTrue(old_service.page_checked("character:1", first_card))

                # Return with authorization still valid. Keeping the route in
                # Home would otherwise hide a leak behind revocation.
                reader.show_home()
                catalog = shell.guides_view
                self.assertIsInstance(catalog, GuideCatalogView)
                self.assertFalse(reader._loaded_imported_source_services)
                self.assertFalse(old_service.can_write_progress())
                old_service.set_page_checked("character:1", first_card, 0, False)
                self.assertTrue(old_service.page_checked("character:1", first_card))
                self.assertEqual(calls, [key])

                catalog.library_category = "islands"
                catalog.refresh_home()
                self.assertTrue(catalog.select_guide(key))
                reader = shell.guides_view
                reopened_service = reader._loaded_imported_source_services[key]
                self.assertIsNot(reopened_service, old_service)
                self.assertTrue(reopened_service.page_checked("character:1", reopened_service.cards[0]))
                self.assertFalse(reopened_service.page_checked("character:2", reopened_service.cards[0]))
                self.assertEqual(calls, [key, key])

                self.approved = False
                reader.show_home()
                catalog = shell.guides_view
                self.assertIsInstance(catalog, GuideCatalogView)
                catalog.library_category = "islands"
                catalog.refresh_home()
                self.assertFalse(catalog.select_guide(key))
                self.assertEqual(calls, [key, key])
        finally:
            shell.close()
            shell.deleteLater()
            QApplication.processEvents()

    def test_hibernation_retires_source_service_before_deferred_widget_deletion(self):
        from app.modules.encyclopedia.views.memory_bound_encyclopedia_page import (
            MemoryBoundEncyclopediaPage,
        )
        from app.modules.encyclopedia.constants import GUIDES_TAB
        key = "source_guide:fictional-hibernate"
        self.view._imported_source_factories[key] = lambda: ImportedSourceManualRuntimeService(
            self.quest_progress, self.achievement_progress, self.progress,
            route=_source_route("fictional-hibernate"),
        )
        self.approved = True
        self.assertTrue(self.view.select_guide(key))
        old_service = self.view._loaded_imported_source_services[key]
        old_card = old_service.cards[0]
        # Exercise the production hibernation method with the actual reader;
        # isolate only the Qt tab replacement and unrelated provider I/O.
        from types import SimpleNamespace
        from unittest.mock import Mock
        owner = SimpleNamespace(
            _guide_runtime_ready=True, guides_view=self.view,
            _replace_with_lazy_slot=Mock(), service=None,
        )
        MemoryBoundEncyclopediaPage._hibernate_guides(owner)
        owner._replace_with_lazy_slot.assert_called_once_with(GUIDES_TAB, self.view)
        self.assertEqual(owner._memory_restore_guide_id, key)
        self.assertIsNone(owner.guides_view)
        self.assertFalse(old_service.can_write_progress())
        self.assertNotIn(key, self.view._loaded_imported_source_services)
        old_service.set_page_checked("character:1", old_card, 0, True)
        self.assertFalse(self.progress_path.exists())

    def test_missing_registry_and_untrusted_registration_never_select_source(self):
        with self.assertRaisesRegex(ValueError, "independent authorizer"):
            ManualRouteGuidesView(
                self.messages.append,
                imported_source_services={self.service.guide_id: self.service},
            )
        with self.assertRaisesRegex(ValueError, "Mismatched"):
            ManualRouteGuidesView(
                self.messages.append,
                imported_source_services={
                    "source_guide:another-fictitious-guide": self.service,
                },
                imported_source_authorizer=lambda *_: True,
            )
        self.approved = True
        self.view._imported_source_services.clear()
        self.assertFalse(self.view.select_guide(self.service.guide_id))
        self.assertEqual(self.view.state, self.view.CATALOG)
        self.assertEqual(self.view.stack.currentWidget(), self.view.home_page)
        self.assertFalse(self.progress_path.exists())

    def test_denied_source_cannot_fall_through_to_legacy_or_load_cached_route(self):
        self.assertFalse(self.view.select_guide(self.service.guide_id))
        self.assertEqual(self.view.state, self.view.CATALOG)
        self.assertIsNone(self.view.current_guide_id)
        self.assertEqual(self.view.stack.currentWidget(), self.view.home_page)
        self.assertFalse(self.view._catalog_manual_services)
        self.assertFalse(self.view._catalog_manual_views)
        self.assertIsNone(self.view.guide_ultime_view)
        self.assertFalse(self.progress_path.exists())
        self.assertTrue(any("non certifié" in text for text in self.messages))

    def test_authorized_source_uses_same_shared_reader_and_is_lazy(self):
        self.assertFalse(self.view._catalog_manual_views)
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        reader = self.view.stack.currentWidget()
        self.assertIsInstance(reader, SharedGuideManualView)
        self.assertIs(self.view._catalog_manual_views[self.service.guide_id], reader)
        # Every certified Ganymède source inherits the shared header, not
        # a per-guide copy of buttons or a second stylesheet.
        self.assertEqual(reader.global_progress_bar.objectName(), "GuideGlobalProgress")
        self.assertEqual(reader.preparation_button.objectName(), "GuideMetricDropdown")
        self.assertEqual(reader.participants_button.objectName(), "GuideParticipantsButton")
        self.assertEqual(reader.preparation_button.width(), 18)
        self.assertGreaterEqual(reader.participants_button.width(), reader.preparation_button.width())
        # Personnages stays on the title row; its drawer opens above progress.
        self.assertIs(
            reader._compact_title_row.itemAt(
                reader._compact_title_row.count() - 1
            ).widget(), reader.participants_button,
        )
        self.assertIs(reader._header_content_layout.itemAt(1).widget(),
                      reader.participants_panel)
        # Preparation is nested under the global progress disclosure.
        self.assertIsNotNone(reader.global_details_panel.findChild(
            QProgressBar, "GuideCompactPreparationProgress"
        ))
        self.assertIsNotNone(reader.global_details_panel.findChild(
            QToolButton, "GuideMetricDropdown"
        ))
        self.assertFalse(hasattr(reader, "header_actions_row"))
        self.assertEqual(self.view.current_guide_id, self.service.guide_id)
        self.assertEqual(self.view.state, self.view.GUIDE_OVERVIEW)
        self.assertIsNone(self.view.guide_ultime_view)
        self.assertNotIn("dofus_sylvestre", self.view._catalog_manual_services)
        self.assertEqual(reader.nav_page_label.text(), "1/2")
        self.assertEqual(self.service.route_sheet_progress("character:1"), (0, 2))
        self.assertFalse(self.progress_path.exists())
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        self.assertIs(self.view.stack.currentWidget(), reader)

    def test_switching_source_guides_releases_old_qt_reader_without_progress_write(self):
        next_service = ImportedSourceManualRuntimeService(
            self.quest_progress,
            self.achievement_progress,
            self.progress,
            route=_source_route("fictional-next"),
        )
        next_service.set_authorization_guard(self.view._imported_source_authorizer)
        self.view._imported_source_services[next_service.guide_id] = next_service
        self.approved = True
        baseline = self.view.stack.count()

        self.assertTrue(self.view.select_guide(self.service.guide_id))
        first = self.view.stack.currentWidget()
        self.assertEqual(self.view.stack.count(), baseline + 1)

        self.assertTrue(self.view.select_guide(next_service.guide_id))
        second = self.view.stack.currentWidget()
        self.assertIsInstance(second, SharedGuideManualView)
        self.assertIsNot(second, first)
        self.assertEqual(self.view.stack.count(), baseline + 1)
        self.assertEqual(self.view.stack.indexOf(first), -1)
        self.assertNotIn(self.service.guide_id, self.view._catalog_manual_views)
        self.assertNotIn(self.service.guide_id, self.view._catalog_manual_services)
        self.assertIs(self.view._catalog_manual_views[next_service.guide_id], second)

        self.assertTrue(self.view.select_guide(self.service.guide_id))
        self.assertEqual(self.view.stack.count(), baseline + 1)
        self.assertIsNot(self.view.stack.currentWidget(), first)
        self.assertEqual(self.view.stack.indexOf(second), -1)
        self.assertFalse(self.progress_path.exists())

        # This lifecycle test does not require the separately shipped
        # Quest catalogue; keep the real Home state transition and cache
        # release while isolating only the unrelated catalogue data load.
        with patch.object(self.view, "refresh_home") as refresh_home:
            self.view.show_home()
        refresh_home.assert_called_once_with()
        self.assertEqual(self.view.stack.count(), baseline)
        self.assertFalse(any(
            key.startswith("source_guide:") for key in self.view._catalog_manual_views
        ))
        self.assertFalse(self.progress_path.exists())

    def test_lazy_source_factory_only_loads_on_select_and_releases_on_home(self):
        calls = []

        def make_source():
            calls.append("load")
            return ImportedSourceManualRuntimeService(
                self.quest_progress, self.achievement_progress, self.progress,
                route=_source_route("fictional-lazy"),
            )

        lazy_key = "source_guide:fictional-lazy"
        self.view._imported_source_factories[lazy_key] = make_source
        self.assertEqual(calls, [])
        self.assertFalse(self.view.select_guide(lazy_key))
        self.assertEqual(calls, ["load"])
        self.assertFalse(self.view._loaded_imported_source_services)
        self.assertFalse(self.progress_path.exists())

        self.approved = True
        self.assertTrue(self.view.select_guide(lazy_key))
        self.assertEqual(calls, ["load", "load"])
        self.assertIsInstance(self.view.stack.currentWidget(), SharedGuideManualView)
        self.assertTrue(self.view.select_guide(lazy_key))
        self.assertEqual(calls, ["load", "load"])
        # This lifecycle test does not require the separately shipped
        # Quest catalogue; keep the real Home state transition and cache
        # release while isolating only the unrelated catalogue data load.
        with patch.object(self.view, "refresh_home") as refresh_home:
            self.view.show_home()
        refresh_home.assert_called_once_with()
        self.assertNotIn(lazy_key, self.view._loaded_imported_source_services)
        self.assertNotIn(lazy_key, self.view._catalog_manual_views)
        self.assertFalse(self.progress_path.exists())
        self.assertTrue(self.view.select_guide(lazy_key))
        self.assertEqual(calls, ["load", "load", "load"])

    def test_factory_owned_runtime_cannot_write_after_home_disposal(self):
        guide_id = "source_guide:fictional-retired"
        self.view._imported_source_factories[guide_id] = (
            lambda: ImportedSourceManualRuntimeService(
                self.quest_progress, self.achievement_progress, self.progress,
                route=_source_route("fictional-retired"),
            )
        )
        self.approved = True
        self.assertTrue(self.view.select_guide(guide_id))
        old_service = self.view._loaded_imported_source_services[guide_id]
        self.assertTrue(old_service.can_write_progress())
        # This lifecycle test does not require the separately shipped
        # Quest catalogue; keep the real Home state transition and cache
        # release while isolating only the unrelated catalogue data load.
        with patch.object(self.view, "refresh_home") as refresh_home:
            self.view.show_home()
        refresh_home.assert_called_once_with()
        self.assertNotIn(guide_id, self.view._loaded_imported_source_services)
        self.assertFalse(old_service.can_write_progress())
        with self.assertRaisesRegex(RuntimeError, "retired"):
            old_service.set_authorization_guard(self.view._imported_source_authorizer)
        old_service.set_page_checked("character:1", old_service.cards[0], 0, True)
        self.assertFalse(self.progress_path.exists())
        self.assertTrue(self.view.select_guide(guide_id))
        new_service = self.view._loaded_imported_source_services[guide_id]
        self.assertIsNot(new_service, old_service)
        self.assertTrue(new_service.can_write_progress())

    def test_failed_source_factory_is_invoked_only_once_per_selection(self):
        key = "source_guide:fictional-unavailable"
        attempted = []

        def broken():
            attempted.append(key)
            raise RuntimeError("Synthetic source bundle unavailable")

        self.view._imported_source_factories[key] = broken
        baseline = self.view.stack.count()
        self.assertFalse(self.view.select_guide(key))
        self.assertEqual(attempted, [key])
        self.assertEqual(self.view.stack.count(), baseline)
        self.assertNotIn(key, self.view._catalog_manual_views)
        self.assertNotIn(key, self.view._loaded_imported_source_services)
        self.assertFalse(self.progress_path.exists())

    def test_revocation_between_reader_creation_and_selection_evicts_reader(self):
        self.approved = True
        guide_id = self.service.guide_id
        original_ensure = self.view.ensure_imported_source_manual_view

        def revoke_after_creation(candidate_id):
            reader = original_ensure(candidate_id)
            self.assertIsNotNone(reader)
            self.approved = False
            return reader

        baseline = self.view.stack.count()
        self.view.ensure_imported_source_manual_view = revoke_after_creation
        self.assertFalse(self.view.select_guide(guide_id))
        self.assertIsNone(self.view.current_guide_id)
        self.assertIs(self.view.stack.currentWidget(), self.view.home_page)
        self.assertEqual(self.view.stack.count(), baseline)
        self.assertNotIn(guide_id, self.view._catalog_manual_views)
        self.assertNotIn(guide_id, self.view._catalog_manual_services)
        self.assertFalse(self.progress_path.exists())

    def test_denied_other_source_leaves_current_reader_untouched(self):
        next_service = ImportedSourceManualRuntimeService(
            self.quest_progress, self.achievement_progress, self.progress,
            route=_source_route("fictional-denied"),
        )
        next_service.set_authorization_guard(lambda *_: False)
        self.view._imported_source_services[next_service.guide_id] = next_service
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        original = self.view.stack.currentWidget()
        baseline = self.view.stack.count()

        self.assertFalse(self.view.select_guide(next_service.guide_id))
        self.assertEqual(self.view.current_guide_id, self.service.guide_id)
        self.assertIs(self.view.stack.currentWidget(), original)
        self.assertEqual(self.view.stack.count(), baseline)
        self.assertNotIn(next_service.guide_id, self.view._catalog_manual_views)
        self.assertFalse(self.progress_path.exists())

    def test_lazy_factory_invalid_service_and_source_id_fail_closed(self):
        key = "source_guide:fictional-wrong"
        self.view._imported_source_factories[key] = lambda: self.service
        self.approved = True
        self.assertFalse(self.view.select_guide(key))
        self.assertNotIn(key, self.view._loaded_imported_source_services)
        self.assertFalse(self.progress_path.exists())

        with self.assertRaisesRegex(ValueError, "independent authorizer"):
            ManualRouteGuidesView(
                self.messages.append,
                imported_source_factories={"source_guide:fictional-lazy": lambda: self.service},
            )
        with self.assertRaisesRegex(ValueError, "exactly one runtime owner"):
            ManualRouteGuidesView(
                self.messages.append,
                imported_source_services={self.service.guide_id: self.service},
                imported_source_factories={self.service.guide_id: lambda: self.service},
                imported_source_authorizer=lambda *_: True,
            )

    def test_attested_package_witness_revocation_closes_shared_source_reader(self):
        key = "source_guide:fictional-packaged"
        route = _source_route("fictional-packaged")
        root = Path(self.tmp.name)
        payload = json.dumps(route, sort_keys=True).encode("utf-8")
        (root / "fictional-packaged.json").write_bytes(payload)
        digest = hashlib.sha256(payload).hexdigest()
        valid = {"allowed": True}
        witness_calls = []

        def witness(guide_id, file_sha, source_sha, head_sha, receipt):
            witness_calls.append((guide_id, file_sha, source_sha, head_sha, receipt))
            return (valid["allowed"] and guide_id == key
                    and file_sha == digest and source_sha == TEST_SOURCE
                    and head_sha == TEST_HEAD and receipt == "synthetic-only")

        from dataclasses import asdict
        registry = json.dumps({
            "schema_version": 1, "head_sha": TEST_HEAD,
            "guides": [{
                "entry": asdict(GuidePackageEntry(
                    key, "fictional-packaged.json", digest,
                    TEST_SOURCE, TEST_HEAD, "synthetic-only",
                )),
                "summary": {"title": "Fictional package", "category": "iles", "total_steps": 2},
            }],
        }).encode("utf-8")
        package = GuideTrustedSourcePackage.from_pinned_registry(
            root, registry, expected_registry_sha256=hashlib.sha256(registry).hexdigest(),
            build_head_sha=TEST_HEAD, witness=witness,
        )
        arguments = package.encyclopedia_arguments(
            self.quest_progress, self.achievement_progress, self.progress,
        )
        self._close_view()
        with patch.object(package, "load_route", side_effect=AssertionError("eager route load")):
            self.view = ManualRouteGuidesView(
                self.messages.append, provider=self.provider, quest_provider=self.quests,
                achievement_provider=self.achievements,
                achievement_progress_service=self.achievement_progress,
                guide_progress_service=self.progress, quest_progress_path=root / "quest_progress.json",
                profile_path=root / "profiles.json", client_index_path=root / "clients.json",
                character_key="character:1", defer_runtime=True, **arguments,
            )
        self.view.guide_participant_service = _FakeParticipantService()
        self.assertFalse(package._loaded)
        self.assertFalse(self.progress_path.exists())

        self.assertTrue(self.view.select_guide(key))
        self.assertIsInstance(self.view.stack.currentWidget(), SharedGuideManualView)
        self.assertGreaterEqual(len(witness_calls), 2)
        self.assertFalse(self.progress_path.exists())

        valid["allowed"] = False
        self.view.refresh_external_progress()
        self.assertIsNone(self.view.current_guide_id)
        self.assertEqual(self.view.stack.currentWidget(), self.view.home_page)
        self.assertNotIn(key, self.view._catalog_manual_views)
        self.assertNotIn(key, self.view._loaded_imported_source_services)
        self.assertFalse(self.progress_path.exists())

        # Reauthorize a fresh reader, then mutate its installed bytes:
        # refresh must also evict the now-invalid reader without any writes.
        valid["allowed"] = True
        self.assertTrue(self.view.select_guide(key))
        packaged = root / "fictional-packaged.json"
        packaged.write_bytes(payload + b" ")
        self.view.refresh_external_progress()
        self.assertIsNone(self.view.current_guide_id)
        self.assertIs(self.view.stack.currentWidget(), self.view.home_page)
        self.assertNotIn(key, self.view._catalog_manual_views)
        self.assertNotIn(key, self.view._loaded_imported_source_services)
        self.assertFalse(self.progress_path.exists())

    def test_revoked_authorization_blocks_reopen_and_exits_on_refresh(self):
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        reader = self.view.stack.currentWidget()
        self.approved = False
        self.assertFalse(self.view.select_guide(self.service.guide_id))
        # An immediately revoked route is also hidden, not left on screen.
        self.assertEqual(self.view.stack.currentWidget(), self.view.home_page)
        self.assertIsNone(self.view.current_guide_id)
        # Revocation also disposes the cached source reader; no stale Qt route.
        self.assertNotIn(self.service.guide_id, self.view._catalog_manual_views)
        self.assertEqual(self.view.stack.indexOf(reader), -1)
        self.view.refresh_external_progress()
        self.assertEqual(self.view.state, self.view.CATALOG)
        self.assertIsNone(self.view.current_guide_id)
        self.assertEqual(self.view.stack.currentWidget(), self.view.home_page)
        self.assertFalse(self.progress_path.exists())


if __name__ == "__main__":
    unittest.main()
