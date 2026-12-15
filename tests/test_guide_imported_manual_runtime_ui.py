from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QCheckBox, QGridLayout, QLabel, QProgressBar, QSpinBox, QToolButton

from app.modules.encyclopedia.providers import (
    AchievementProvider, GuideProvider, QuestProvider,
)
from app.modules.encyclopedia.services.guide_progress_service import (
    GuideProgressService,
)
from app.modules.encyclopedia.models.guide import Guide
from app.modules.encyclopedia.widgets.guide_card import GUIDE_ID_ROLE
from app.modules.encyclopedia.services.serialized_achievement_progress_service import (
    AchievementProgressService,
)
from app.modules.encyclopedia.services.guide_imported_manual_runtime_service import (
    ImportedSourceManualRuntimeService,
)
from app.modules.encyclopedia.services.guide_trusted_source_package import (
    GuidePackageEntry, GuideTrustedSourcePackage,
)
from app.modules.encyclopedia.views.manual_route_guides_view import (
    ManualRouteGuidesView,
)
from app.modules.encyclopedia.views.shared_manual_guide_view import (
    SharedGuideManualCard, SharedGuideManualView, _GuideContinuousSourcePage, _PreparationNeed,
)
from app.modules.encyclopedia.services.guide_shared_route_contract import (
    project_authorized_guide,
)
from tests.helpers import drain_qt_deferred_deletes
from tests.test_guide_imported_manual_runtime_service import _source_route
from tests.test_guide_trusted_source_package import TEST_HEAD, TEST_SOURCE
from tests.test_guide_ultime_manual_ui_navigation import _FakeParticipantService


class ImportedSourceRouterQtTests(unittest.TestCase):
    """Existing Guide router and shared Qt reader; never a live guide export."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.quests = QuestProvider()
        cls.achievements = AchievementProvider(quest_provider=cls.quests)
        cls.provider = GuideProvider(
            quest_provider=cls.quests, achievement_provider=cls.achievements,
        )

    def setUp(self) -> None:
        self.addCleanup(drain_qt_deferred_deletes)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.progress_path = root / "guide_progress.json"
        self.progress = GuideProgressService(self.progress_path)
        self.achievement_progress = AchievementProgressService(
            root / "achievement_progress.json"
        )
        from app.modules.encyclopedia.services.quest_progress_service import (
            QuestProgressService,
        )
        self.quest_progress = QuestProgressService(root / "quest_progress.json")
        self.service = ImportedSourceManualRuntimeService(
            self.quest_progress,
            self.achievement_progress,
            self.progress,
            route=_source_route(),
        )
        self.approved = False
        self.authorization_calls: list[str] = []
        self.messages: list[str] = []

        def approve(guide_id: str, route: dict) -> bool:
            self.authorization_calls.append(guide_id)
            self.assertEqual(route["id"], guide_id)
            return self.approved

        self.view = ManualRouteGuidesView(
            self.messages.append,
            provider=self.provider,
            quest_provider=self.quests,
            achievement_provider=self.achievements,
            achievement_progress_service=self.achievement_progress,
            guide_progress_service=self.progress,
            quest_progress_path=root / "quest_progress.json",
            profile_path=root / "profiles.json",
            client_index_path=root / "clients.json",
            character_key="character:1",
            defer_runtime=True,
            imported_source_services={self.service.guide_id: self.service},
            imported_source_authorizer=approve,
        )
        self.view.guide_participant_service = _FakeParticipantService()
        self.addCleanup(self._close_view)

    def _close_view(self) -> None:
        self.view.close()
        self.view.deleteLater()
        from PySide6.QtCore import QCoreApplication, QEvent
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QApplication.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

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

    def test_source_checklist_widgets_persist_and_reject_stale_writes(self):
        from tests.test_guide_imported_manual_runtime_service import _checklist_route

        route = _checklist_route()
        service = ImportedSourceManualRuntimeService(
            self.quest_progress, self.achievement_progress, self.progress, route=route,
        )
        self.approved = True
        service.set_authorization_guard(lambda *_: self.approved)

        def card_for(character, runtime=service):
            card = SharedGuideManualCard(runtime, character, runtime.cards[0], 0)
            self.addCleanup(card.deleteLater)
            return card

        first = card_for("character:1")
        stale = card_for("character:1")
        second = card_for("character:2")
        def boxes(card):
            return card.findChildren(QCheckBox, "GuideManualSourceChecklist")

        checks = boxes(first)
        self.assertEqual(len(checks), 2)
        self.assertEqual([box.accessibleName() for box in checks], [
            "Choisir la réponse", "Reparler au PNJ",
        ])
        self.assertTrue(all(not box.isChecked() for box in checks))
        self.assertEqual(len(first.findChildren(QCheckBox, "GuideManualCombatCheck")), 1)
        self.assertEqual(len(first.findChildren(QLabel, "GuideManualSourceChecklistText")), 2)
        checks[0].click()
        self.assertTrue(checks[0].isChecked())
        self.assertFalse(boxes(second)[0].isChecked())
        # Both views started from False. The stale attempt to check it
        # cannot change other state and must reread the saved value.
        boxes(stale)[0].click()
        self.assertTrue(boxes(stale)[0].isChecked())
        self.assertEqual(service.route_sheet_progress("character:1"), (0, 2))

        reopened = ImportedSourceManualRuntimeService(
            self.quest_progress, self.achievement_progress,
            GuideProgressService(self.progress_path), route=route,
        )
        reopened.set_authorization_guard(lambda *_: self.approved)
        opened = card_for("character:1", reopened)
        self.assertTrue(boxes(opened)[0].isChecked())
        self.assertFalse(boxes(opened)[1].isChecked())
        boxes(opened)[1].click()
        self.assertTrue(boxes(opened)[1].isChecked())
        before = self.progress_path.read_bytes()
        self.approved = False
        boxes(opened)[0].click()
        self.assertTrue(boxes(opened)[0].isChecked())
        self.assertEqual(self.progress_path.read_bytes(), before)
        self.assertFalse(boxes(card_for("character:1")))
        self.assertFalse(self.quest_progress.is_quest_completed("character:1", 123))

    def test_stale_source_objective_controls_restore_state_and_refuse_changed_targets(self):
        for operation in ("checklist", "monster", "dungeon"):
            for timing in ("before", "during", "rekey"):
                with self.subTest(operation=operation, timing=timing):
                    document = {
                        "guide_id": "stale-objectives", "title": "Guide fictif",
                        "steps": [{
                            "source_step_id": "one", "title": "Objectifs fictifs",
                            "actions": [{
                                "action_id": "a", "kind": "dungeon",
                                "text": "Effectuez le donjon Donjon fictif",
                                "rich_blocks": [
                                    {"type": "paragraph", "runs": [
                                        {"text": "Effectuez le donjon "},
                                        {"text": "Donjon fictif", "role": "dungeon", "entity_id": 42},
                                    ]},
                                    {"type": "checklist", "items": [
                                        {"id": "talk", "text": "Parler au PNJ", "checked": False},
                                        {"id": "monster", "text": "2 Monstre fictif", "checked": False,
                                         "runs": [{"text": "2 "}, {"text": "Monstre fictif",
                                                  "role": "monster", "entity_id": 731}]},
                                    ]},
                                ],
                            }],
                        }],
                    }
                    if timing == "rekey":
                        from copy import deepcopy
                        second = deepcopy(document["steps"][0])
                        second["source_step_id"] = "two"
                        document["steps"].append(second)
                    route = project_authorized_guide(document)
                    service = ImportedSourceManualRuntimeService(
                        self.quest_progress, self.achievement_progress, self.progress, route=route,
                    )
                    service.set_authorization_guard(lambda *_: True)
                    card = service.cards[0]
                    rich = card["manual_runtime_metadata"]["source_step"]["actions"][0]["rich_blocks"]

                    def change():
                        if operation == "checklist":
                            rich[1]["items"][0]["id"] = "different"
                        elif operation == "monster":
                            # Same action/item ID, different native monster.
                            rich[1]["items"][1]["runs"][1]["entity_id"] = 732
                        else:
                            rich[0]["runs"][1]["entity_id"] = 43

                    labels = ((9, "Donjon fictif"),)
                    with (
                        patch("app.modules.encyclopedia.views.shared_manual_guide_view."
                              "dungeon_achievement_labels", return_value=labels),
                        patch("app.modules.encyclopedia.services.guide_imported_manual_runtime_service."
                              "dungeon_achievement_labels", return_value=labels),
                    ):
                        widget = SharedGuideManualCard(service, "character:1", card, 0)
                        self.addCleanup(widget.deleteLater)
                        names = {"checklist": "GuideManualSourceChecklist",
                                 "monster": "GuideManualCombatCheck",
                                 "dungeon": "GuideManualDungeonAchievement"}
                        check = widget.findChild(QCheckBox, names[operation])
                        self.assertIsNotNone(check)
                        self.assertTrue(check.isEnabled())
                        self.assertFalse(check.isChecked())
                        if timing == "before":
                            change()
                        elif timing == "rekey":
                            card["manual_stage_id"] = service.cards[1]["manual_stage_id"]
                        else:
                            def authorize(*_args):
                                change()
                                return True
                            service.set_authorization_guard(authorize)
                        check.click()
                        self.assertFalse(check.isChecked())
                        self.assertFalse(check.isEnabled())
                        self.assertIn("rouvrez la fiche", check.toolTip())
                        if operation == "monster":
                            count = widget.findChild(QSpinBox, "GuideManualMonsterCount")
                            self.assertEqual(count.value(), 0)
                            self.assertFalse(count.isEnabled())
                        self.assertFalse(self.progress_path.exists())
                        self.assertFalse(self.achievement_progress.is_achievement_completed(
                            "character:1", 9,
                        ))

    def test_source_checklist_widgets_keep_explicit_preparation_read_only(self):
        route = project_authorized_guide({
            "guide_id": "explicit-preparation", "title": "Guide fictif",
            "steps": [{
                "source_step_id": "one", "title": "Préparation",
                "actions": [{
                    "action_id": "prepare", "kind": "prepare", "text": "Préparer un objet",
                    "items": [{"name": "Objet fictif", "quantity": 1}],
                    "rich_blocks": [
                        {"type": "paragraph", "runs": [{"text": "Préparer un objet"}]},
                        {"type": "checklist", "items": [{
                            "id": "material", "text": "Vérifier le stock", "checked": False,
                        }]},
                    ],
                }],
            }],
        })
        service = ImportedSourceManualRuntimeService(
            self.quest_progress, self.achievement_progress, self.progress, route=route,
        )
        service.set_authorization_guard(lambda *_: True)
        card = SharedGuideManualCard(service, "character:1", service.cards[0], 0)
        self.addCleanup(card.deleteLater)
        self.assertFalse(card.findChildren(QCheckBox, "GuideManualSourceChecklist"))
        self.assertEqual(len(card.findChildren(QLabel, "GuideManualSourceChecklistText")), 1)
        self.assertFalse(self.progress_path.exists())

    def test_source_combat_and_dungeon_controls_use_character_progress(self):
        title = "Effectuez le donjon Donjon fictif"
        route = project_authorized_guide({
            "guide_id": "combat-dungeon", "title": "Guide fictif",
            "steps": [{
                "source_step_id": "step-1", "title": "Combat",
                "preparation_block_indexes": [2],
                "actions": [{
                    "action_id": "action-1", "kind": "dungeon", "text": title,
                    "rich_blocks": [
                        {"type": "paragraph", "runs": [
                            {"text": "Effectuez le donjon "},
                            {"text": "Donjon fictif", "role": "dungeon", "entity_id": 42},
                        ]},
                        {"type": "checklist", "items": [{
                            "id": "monster-1", "text": "5 Monstre fictif", "checked": False,
                            "runs": [{"text": "5 "}, {
                                "text": "Monstre fictif", "role": "monster", "entity_id": 731,
                            }],
                        }, {
                            "id": "dungeon-2", "checked": False,
                            "text": "Parlez au Gardien fictif pour effectuer le donjon Autre donjon fictif",
                            "runs": [
                                {"text": "Parlez au Gardien fictif pour effectuer le donjon "},
                                {"text": "Autre donjon fictif", "role": "dungeon", "entity_id": 43},
                            ],
                        }]},
                        {"type": "checklist", "items": [{
                            "id": "prep-monster", "text": "2 Monstre à préparer", "checked": False,
                            "runs": [{"text": "2 "}, {
                                "text": "Monstre à préparer", "role": "monster", "entity_id": 732,
                            }],
                        }, {
                            "id": "prep-dungeon", "checked": False,
                            "text": "Effectuez le donjon Donjon à préparer",
                            "runs": [
                                {"text": "Effectuez le donjon "},
                                {"text": "Donjon à préparer", "role": "dungeon", "entity_id": 44},
                            ],
                        }]},
                    ],
                }],
            }],
        })
        service = ImportedSourceManualRuntimeService(
            self.quest_progress, self.achievement_progress, self.progress, route=route,
        )
        self.approved = True
        service.set_authorization_guard(lambda *_: self.approved)
        lookup = (
            (9, "Boss fictif (Nomade)"), (10, "Boss fictif (Duo)"),
            (8, "Donjon fictif"), (11, "Boss fictif (Spécial)"),
            (12, "Autre boss (Spécial)"),
        )
        view_provider = "app.modules.encyclopedia.views.shared_manual_guide_view.dungeon_achievement_labels"
        runtime_provider = (
            "app.modules.encyclopedia.services.guide_imported_manual_runtime_service.dungeon_achievement_labels"
        )
        labels = {42: lookup, 43: ((13, "Autre donjon fictif"),), 44: ((14, "Donjon à préparer"),)}
        with patch(view_provider, side_effect=labels.__getitem__), patch(
            runtime_provider, side_effect=labels.__getitem__,
        ):
            card = service.cards[0]
            widget = SharedGuideManualCard(service, "character:1", card, 0)
            self.addCleanup(widget.deleteLater)
            counter = widget.findChild(QSpinBox, "GuideManualMonsterCount")
            check = widget.findChild(QCheckBox, "GuideManualCombatCheck")
            rewards = widget.findChildren(QCheckBox, "GuideManualDungeonAchievement")
            self.assertEqual([box.text() for box in rewards], [
                "Donjon fictif", "Nomade", "Duo", "Boss fictif (Spécial)", "Autre boss (Spécial)",
                "Autre donjon fictif",
            ])
            self.assertEqual(rewards[1].toolTip(), "Boss fictif (Nomade)")
            self.assertEqual(counter.text(), "0/5")
            counter.setValue(2)
            self.assertEqual(counter.text(), "2/5")
            self.assertFalse(check.isChecked())
            key = card["manual_stage_id"], "action-1", "monster-1"
            self.assertFalse(service.set_source_monster_count("character:1", *key, 3, expected=0))
            check.click()
            self.assertEqual(counter.text(), "5/5")
            self.assertTrue(check.isChecked())
            rewards[1].click()
            self.assertTrue(self.achievement_progress.is_achievement_completed("character:1", 9))
            self.assertFalse(self.achievement_progress.is_achievement_completed("character:2", 9))
            rewards[-1].click()
            self.assertTrue(self.achievement_progress.is_achievement_completed("character:1", 13))
            self.assertFalse(self.achievement_progress.is_achievement_completed("character:2", 13))
            self.assertEqual(service.source_monster_count("character:2", *key), 0)
            reloaded = ImportedSourceManualRuntimeService(
                self.quest_progress, self.achievement_progress,
                GuideProgressService(self.progress_path), route=route,
            )
            self.assertEqual(reloaded.source_monster_count("character:1", *key), 5)
            with self.assertRaisesRegex(ValueError, "does not belong"):
                service.set_source_dungeon_achievement("character:1", *key[:2], 42, 99, True)
            with self.assertRaisesRegex(ValueError, "does not belong"):
                service.set_source_dungeon_achievement("character:1", *key[:2], 43, 9, True)
            with self.subTest(objective="preparation monster"), self.assertRaisesRegex(
                ValueError, "Unknown source monster objective",
            ):
                service.set_source_monster_count("character:1", *key[:2], "prep-monster", 2, expected=0)
            with self.subTest(objective="preparation dungeon"), self.assertRaisesRegex(
                ValueError, "Unknown source dungeon objective",
            ):
                service.set_source_dungeon_achievement("character:1", *key[:2], 44, 14, True)
            self.approved = False
            counter.setValue(1)
            rewards[1].click()
            rewards[-1].click()
            self.assertEqual(counter.text(), "5/5")
            self.assertTrue(rewards[1].isChecked())
            self.assertTrue(rewards[-1].isChecked())

    def test_shared_qt_reader_displays_exact_rich_source_blocks(self):
        """No second renderer or source-text summary for original rich actions."""
        import base64
        import hashlib
        import struct
        import zlib
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QCheckBox

        def chunk(tag, data):
            return (
                struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data))
            )
        png = (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes((0, 255, 0, 0, 255))))
            + chunk(b"IEND", b"")
        )
        action = {
            "action_id": "source-rich", "kind": "talk",
            "text": "Parler au PNJ fictif",
            "rich_blocks": [
                {"type": "paragraph", "runs": [
                    {"text": "Parler au "},
                    {"text": "PNJ fictif", "role": "npc"},
                ]},
                {"type": "checklist", "items": [{
                    "id": "source-check",
                    "text": "[ -5, 2 ] Objectif de l'auteur [-2147483648,0]",
                    "checked": False,
                }]},
                {"type": "image", "alt": "Image source",
                 "mime": "image/png", "sha256": hashlib.sha256(png).hexdigest(),
                 "data_base64": base64.b64encode(png).decode("ascii")},
            ],
        }
        route = project_authorized_guide({
            "guide_id": "fictional-rich", "title": "Authorized fixture",
            "steps": [{
                "source_step_id": "step-1", "title": "Étape originale",
                "actions": [action],
            }],
        })
        service = ImportedSourceManualRuntimeService(
            self.quest_progress, self.achievement_progress, self.progress,
            route=route,
        )
        widget = SharedGuideManualCard(
            service, "character:1", service.cards[0], 0,
        )
        self.addCleanup(widget.deleteLater)
        # Without authorization, the original source checklist remains text
        # rather than gaining a player-progress control.
        self.assertIsNone(widget.findChild(QCheckBox, "GuideManualSourceChecklist"))
        source_lines = widget.findChildren(QLabel, "GuideManualSourceChecklistText")
        self.assertEqual(len(source_lines), 1)
        from html import unescape
        self.assertIn("Objectif de l'auteur", unescape(source_lines[0].text()))
        line = source_lines[0]
        self.assertIn('href="travel-copy:-5,2"', line.text())
        self.assertNotIn('href="travel-copy:-2147483648,0"', line.text())
        widget.resize(600, 400)
        widget.show()
        self.app.processEvents()
        with patch.object(QApplication, "clipboard") as clipboard:
            QTest.mouseClick(line, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                             QPoint(10, line.height() // 2))
            clipboard.return_value.setText.assert_called_once_with("/travel -5,2")
        picture = widget.findChild(QLabel, "GuideManualSourceImage")
        self.assertIsNotNone(picture)
        self.assertIsNotNone(picture.pixmap())
        self.assertFalse(picture.pixmap().isNull())
        self.assertTrue(any(
            "PNJ fictif" in label.text() and "<span" in label.text()
            for label in widget.findChildren(QLabel, "GuideManualLine")
        ))
        self.assertEqual(
            widget.card["manual_runtime_metadata"]["source_step"]["actions"][0],
            action,
        )

    def test_rich_text_retains_authored_line_breaks_and_link_labels(self):
        from PySide6.QtGui import QTextDocument
        from copy import deepcopy

        runs = [
            {"text": "Première ligne & <test>\nDeuxième ligne\n"},
            {"text": "PNJ fictif\nSuite", "role": "npc"},
            {"text": "\nQuête fictive", "role": "quest", "entity_id": 44},
        ]
        before = deepcopy(runs)
        markup = SharedGuideManualCard._source_rich_markup(runs)
        self.assertIn('href="atlas-entity:quest:44"', markup)
        self.assertEqual(markup.count("<br/>"), 4)
        document = QTextDocument()
        document.setHtml(markup)
        self.assertEqual(document.toPlainText(), "".join(run["text"] for run in runs))
        self.assertEqual(runs, before)

    def test_rich_typed_links_use_local_entities_and_classic_copy(self):
        from app.ui.entity_link_roles import GUIDE_SOURCE_HIGHLIGHT_COLOR_ROLES
        from app.ui.theme import PALETTE

        runs = [
            {"text": "Aller en [ -5, 2 ] puis "},
            {"text": "[ 6, -7 ] [-2147483648,0] puis ", "role": "source-blue"},
            {"text": "[2,3]", "role": "source-blue", "href": "https://example.org/map"},
            {"text": "Attention en [ 7,-8 ] et [2147483648,0].", "role": "warning"},
            {"text": "Objet fictif", "role": "item", "entity_id": 44,
             "href": "https://example.org/item/44"},
            {"text": "Monstre fictif", "role": "monster", "entity_id": 44},
            {"text": "Boss fictif", "role": "boss", "entity_id": 45},
            {"text": "Donjon fictif", "role": "dungeon", "entity_id": 44},
            {"text": "Quête fictive", "role": "quest", "entity_id": 44},
            {"text": "Succès fictif", "role": "achievement", "entity_id": 44},
            {"text": "Référence non identifiée", "role": "quest",
             "href": "https://example.org/quest"},
            {"text": "Guide prérequis fictif", "role": "plain",
             "href": "https://ganymede-app.com/guides/3?page=1&stepsPerPage=1"},
        ]
        from copy import deepcopy
        before = deepcopy(runs)
        markup = SharedGuideManualCard._source_rich_markup(runs)
        for href in ("travel-copy:-5,2", "item-copy:Objet%20fictif",
                     "atlas-entity:monster:44", "atlas-entity:boss:45",
                     "atlas-entity:quest:44", "atlas-entity:achievement:44",
                     "travel-copy:2,3"):
            self.assertIn(f'href="{href}"', markup)
        color = PALETTE[GUIDE_SOURCE_HIGHLIGHT_COLOR_ROLES["source-blue"]]
        self.assertIn(f'href="travel-copy:6,-7" style="color:{color};', markup)
        self.assertIn("[ 6, -7 ]", markup)
        warning_color = PALETTE["DANGER_TEXT"]
        self.assertIn(f'<span style="color:{warning_color};">Attention en ', markup)
        self.assertIn(f'href="travel-copy:7,-8" style="color:{warning_color};', markup)
        self.assertNotIn("travel-copy:2147483648,0", markup)
        self.assertIn(f'href="travel-copy:2,3" style="color:{color};', markup)
        self.assertIn("Guide prérequis fictif", markup)
        self.assertIn("Référence non identifiée", markup)
        self.assertNotIn('href="https://', markup)
        self.assertNotIn("travel-copy:-2147483648,0", markup)
        self.assertIn("<b>Donjon fictif</b>", markup)
        self.assertNotIn("atlas-entity:dungeon:", markup)
        self.assertEqual(runs, before)

        source = project_authorized_guide({
            "guide_id": "typed-link-fixture", "title": "Fixture",
            "steps": [{"source_step_id": "first", "title": "Fixture",
                       "actions": [{"action_id": "a", "kind": "quest",
                                    "text": "".join(run["text"] for run in runs),
                                    "rich_blocks": [{"type": "paragraph", "runs": runs}]}]}],
        })
        service = ImportedSourceManualRuntimeService(
            self.quest_progress, self.achievement_progress, self.progress, route=source,
        )
        card = SharedGuideManualCard(service, "character:1", service.cards[0], 0)
        self.addCleanup(card.deleteLater)
        entities, quests = [], []
        card.entityRequested.connect(lambda *args: entities.append(args))
        card.questRequested.connect(lambda *args: quests.append(args))
        with patch("app.modules.encyclopedia.views.shared_manual_guide_view.QDesktopServices") as desktop:
            for href in ("https://ganymede-app.com/guides/3", "https://example.org/quest"):
                card._copy_link_target(href)
                _GuideContinuousSourcePage._open_source_link(href)
            desktop.openUrl.assert_not_called()
        card._copy_link_target("atlas-entity:monster:44")
        card._copy_link_target("atlas-entity:boss:45")
        card._copy_link_target("atlas-entity:quest:44")
        card._copy_link_target("atlas-entity:achievement:44")
        self.assertEqual(entities, [("monster", 44), ("boss", 45), ("achievement", 44)])
        self.assertEqual(quests, [(44, service.cards[0]["manual_stage_id"], 0)])
        card._copy_link_target("travel-copy:-5,2")
        self.assertEqual(QApplication.clipboard().text(), "/travel -5,2")
        card._copy_link_target("travel-copy:6,-7")
        self.assertEqual(QApplication.clipboard().text(), "/travel 6,-7")
        card._copy_link_target("travel-copy:-2147483648,0")
        self.assertEqual(QApplication.clipboard().text(), "/travel 6,-7")
        card._copy_link_target("travel-copy:7,-8")
        self.assertEqual(QApplication.clipboard().text(), "/travel 7,-8")
        card._copy_link_target("item-copy:Objet%20fictif")
        self.assertEqual(QApplication.clipboard().text(), "Objet fictif")

    def test_generated_profiles_render_in_the_real_read_only_source_page(self):
        from app.modules.encyclopedia.services.guide_source_reading_pages import (
            generated_route_review_cards, native_action_review_cards, review_candidate_reading_blocks,
        )
        from app.ui.theme import PALETTE
        from tests.test_guide_source_reading_pages import OriginalReadingPagesTests

        for profile in ("succes", "dofus"):
            with self.subTest(profile=profile):
                plan = OriginalReadingPagesTests._generated_fixture(profile)
                block = plan["blocs_actions_ordonnes"][0]
                actions = block["actions"]
                actions["stock_à_préparer"] = True
                actions["inventaire"] = {"stock_initial": {"50": 6}}
                actions["actions_detail"]["101:prise"].update(
                    objet=50, nom_objet="Ressource",
                    contexte_source=["Contexte témoin"], préalables_affichables=["Prérequis témoin"],
                )
                actions["actions_detail"]["101:objectif:301"]["contexte_source"] = ["Contexte combat A"]
                actions["actions_detail"]["102:objectif:302"]["contexte_source"] = ["Contexte combat B"]
                actions["raccord_sortie"] = {"carte": 3, "position": [3, 0], "nécessaire": True}
                block["lecture"] = list(native_action_review_cards(actions))
                blocks = review_candidate_reading_blocks(generated_route_review_cards(plan))
                widget = _GuideContinuousSourcePage(blocks)
                self.addCleanup(widget.deleteLater)
                labels = widget.findChildren(QLabel, "GuideManualLine")
                markup = "\n".join(label.text() for label in labels)
                self.assertIn(f'<span style="color:{PALETTE["DANGER_TEXT"]};">Bloc conditionnel', markup)
                self.assertIn("Carte 1", markup)
                self.assertIn("Carte 2", markup)
                self.assertIn("Combat partagé", markup)
                self.assertIn("au moins 2", markup)
                self.assertLess(markup.index("Contexte combat A"), markup.index("Contexte combat B"))
                self.assertLess(markup.index("Contexte combat B"), markup.index("Combat commun possible"))
                self.assertIn("6 × Ressource", markup)
                self.assertIn("Contexte témoin", markup)
                self.assertIn(f'<span style="color:{PALETTE["DANGER_TEXT"]};">Prérequis · Prérequis témoin', markup)
                self.assertIn("Raccord au parcours de référence", markup)
                self.assertIn("[3, 0]", markup)
                self.assertNotIn("Original 101", markup)
                self.assertFalse(widget.findChildren(QCheckBox))
                self.assertTrue(all(not label.openExternalLinks() for label in labels))
                target = next(label for label in labels if 'href="travel-copy:2,0"' in label.text())
                with patch("app.modules.encyclopedia.views.shared_manual_guide_view.QDesktopServices") as desktop:
                    target.linkActivated.emit("travel-copy:2,0")
                    self.assertEqual(QApplication.clipboard().text(), "/travel 2,0")
                    target.linkActivated.emit("https://example.org/quest")
                    desktop.openUrl.assert_not_called()
                # A changed archived quantity must never reach the optimized page.
                block["lecture"][0]["manual_sections"]["now"][1]["text"] = "1 × Ressource"
                with self.assertRaises(ValueError):
                    generated_route_review_cards(plan)
                fallback_blocks = review_candidate_reading_blocks(generated_route_review_cards(
                    plan, reference_block_starts=(101,),
                ))
                fallback_widget = _GuideContinuousSourcePage(fallback_blocks)
                self.addCleanup(fallback_widget.deleteLater)
                fallback_markup = "\n".join(label.text() for label in
                                            fallback_widget.findChildren(QLabel, "GuideManualLine"))
                self.assertIn("Original 101", fallback_markup)
                self.assertIn("Original 102", fallback_markup)
                self.assertNotIn("1 × Ressource", fallback_markup)
                self.assertFalse(fallback_widget.findChildren(QCheckBox))
                self.assertFalse(self.progress_path.exists())

    def test_source_rewards_use_existing_header_and_leave_route_in_place(self):
        from tools.atlas_guide_html_capture import extract_saved_html
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content">
        <p>Instruction de route.</p>
        <p>Récompenses : 2 <span data-type="custom-tag" type="item"
        dofusdbid="44">Objet récompense</span>.</p>
        <p>Continuez.</p></div></article>"""
        step = extract_saved_html(page)[0]["step"]
        route = project_authorized_guide({
            "guide_id": "reward-fixture", "title": "Fixture", "steps": [step],
        })
        service = ImportedSourceManualRuntimeService(
            self.quest_progress, self.achievement_progress, self.progress, route=route,
        )
        service.set_authorization_guard(lambda *_: True)
        reader = SharedGuideManualView(
            service, character_key="character:1",
            participant_service=_FakeParticipantService(),
        )
        self.addCleanup(reader.deleteLater)
        reader.show()
        reader._show_index(0)
        self.app.processEvents()
        button = reader.reading_header.optional_section_buttons["Récompenses"]
        self.assertFalse(button.isChecked())
        self.assertFalse(any("Objet récompense" in label.text()
                             for label in reader.reading_header.findChildren(QLabel)))
        button.click()
        self.app.processEvents()
        self.assertTrue(button.isChecked())
        reward_labels = [label for label in reader.reading_header.findChildren(QLabel)
                         if "Objet récompense" in label.text()]
        self.assertEqual(len(reward_labels), 1)
        button.click()
        button.click()
        self.app.processEvents()
        self.assertEqual([label for label in reader.reading_header.findChildren(QLabel)
                          if "Objet récompense" in label.text()], reward_labels)
        card = reader.cards_layout.itemAt(0).widget()
        route_text = " ".join(label.text() for label in card.findChildren(QLabel))
        self.assertIn("Instruction de route.", route_text)
        self.assertNotIn("Objet récompense", route_text)
        reader.close()

    def test_source_header_uses_one_completion_snapshot_per_selected_character(self):
        route = project_authorized_guide({
            "guide_id": "fixture-progress-bulk", "title": "Fixture",
            "steps": [
                {"source_step_id": f"step-{i}", "title": f"Fiche {i}",
                 "actions": [{"action_id": "a", "kind": "quest",
                              "text": f"Instruction {i}",
                              "rich_blocks": [{"type": "paragraph",
                                               "runs": [{"text": f"Instruction {i}"}]}]}]}
                for i in (1, 2)
            ],
        })
        service = ImportedSourceManualRuntimeService(
            self.quest_progress, self.achievement_progress, self.progress, route=route,
        )
        service.set_authorization_guard(lambda *_: True)
        service.set_page_checked("character:1", service.cards[0], 0, True)
        service.set_page_checked("character:2", service.cards[1], 1, True)
        participants = _FakeParticipantService()
        participants.save_selected_keys(("character:1", "character:2"))
        reader = SharedGuideManualView(
            service, character_key="character:1", participant_service=participants,
        )
        self.addCleanup(reader.deleteLater)
        self.addCleanup(reader.close)
        self.assertTrue(reader._is_imported_source_guide())
        reader.global_details_button.setChecked(False)
        with patch.object(service, "route_completion_flags",
                          wraps=service.route_completion_flags) as flags, patch.object(
            service, "route_sheet_progress",
            side_effect=AssertionError("bulk header must not reread progression"),
        ):
            reader._refresh_header()
            self.assertEqual(flags.call_count, 2)
        self.assertEqual(reader.global_progress_bar.value(), 0)
        self.assertEqual(reader.global_progress_bar.maximum(), 2)
        self.assertEqual(reader.preparation_progress_label.text(), "—")

    def test_source_summary_uses_one_number_and_authored_labels(self):
        title = SharedGuideManualView._summary_card_title
        source = {"manual_source": True, "source_step_id": "step-1"}
        self.assertEqual(title(dict(source, manual_title="Step 1 : PNJ fictif")), "PNJ fictif")
        self.assertEqual(title(dict(source, manual_title="Étape 2", manual_sections={
            "now": [{"text": "Parler au PNJ fictif"}],
        })), "Parler au PNJ fictif")
        self.assertEqual(title(dict(source, manual_title="Étape 3",
                                    manual_review_position="[1, 2]")), "[1, 2]")
        self.assertEqual(title(dict(source, manual_title="Une étape 4")), "Une étape 4")
        self.assertEqual(title({"manual_title": "Étape 5 : guide optimisé"}), "Étape 5 : guide optimisé")

    def test_authorized_rich_steps_use_one_source_identity_per_validation(self):
        route = project_authorized_guide({
            "guide_id": "fictional-rich-validation", "title": "Fixture",
            "steps": [
                {"source_step_id": f"step-{i}", "title": f"Step {i}",
                 "actions": [{"action_id": "a", "kind": "quest",
                              "text": f"Instruction {i}",
                              "rich_blocks": [{"type": "paragraph",
                                               "runs": [{"text": f"Instruction {i}"}]}]}]}
                for i in (1, 2)
            ],
        })
        service = ImportedSourceManualRuntimeService(
            self.quest_progress, self.achievement_progress, self.progress,
            route=route,
        )
        service.set_authorization_guard(lambda *_: self.approved)
        self.approved = True
        participants = _FakeParticipantService()
        participants.save_selected_keys(("character:1",))
        reader = SharedGuideManualView(
            service, character_key="character:1",
            participant_service=participants,
        )
        self.addCleanup(reader.deleteLater)
        reader.show()
        reader._show_index(0)
        self.app.processEvents()
        self.assertFalse(reader._is_continuous_source_reading())
        self.assertEqual(reader.rendered_card_count, 1)
        self.assertEqual(reader.page_jump.maximum(), 2)
        self.assertEqual(reader.cards_layout.itemAt(0).widget().card["source_step_id"], "step-1")
        self.assertEqual(reader.validation_layout.count(), 1)
        self.assertTrue(reader.validation_host.isVisibleTo(reader))
        button = reader.validation_layout.itemAt(0).widget()
        self.assertTrue(button.isEnabled())
        button.click()
        self.app.processEvents()
        self.assertTrue(service.page_checked("character:1", service.cards[0]))
        self.assertFalse(service.page_checked("character:1", service.cards[1]))
        self.assertFalse(service.page_checked("character:2", service.cards[0]))
        reader._show_index(1)
        self.assertEqual(reader.cards_layout.itemAt(0).widget().card["source_step_id"], "step-2")
        self.assertEqual(reader.validation_layout.count(), 1)
        self.assertEqual(reader.page_jump.value(), 2)
        second = reader.validation_layout.itemAt(0).widget()
        self.assertTrue(second.isEnabled())
        self.approved = False
        second.click()
        self.app.processEvents()
        self.assertFalse(service.page_checked("character:1", service.cards[1]))

    def test_authorized_rich_later_paragraph_refits_without_replacing_validation(self):
        long_text = "Instruction fictive détaillée. " * 120
        route = project_authorized_guide({
            "guide_id": "fictional-rich-resize", "title": "Fixture",
            "steps": [{"source_step_id": "one", "title": "Fiche",
                       "actions": [{"action_id": "a", "kind": "quest",
                                    "text": "Introduction.",
                                    "rich_blocks": [
                                        {"type": "paragraph", "runs": [{"text": "Introduction."}]},
                                        {"type": "paragraph", "runs": [{"text": long_text}]},
                                    ]}]}],
        })
        service = ImportedSourceManualRuntimeService(
            self.quest_progress, self.achievement_progress, self.progress, route=route,
        )
        self.approved = True
        service.set_authorization_guard(lambda *_: self.approved)
        participants = _FakeParticipantService()
        participants.save_selected_keys(("character:1",))
        reader = SharedGuideManualView(
            service, character_key="character:1", participant_service=participants,
        )
        self.addCleanup(reader.deleteLater)
        self.addCleanup(reader.close)
        reader.resize(1200, 800)
        reader.show()
        reader._show_index(0)
        self.app.processEvents()
        reader._source_resize_reflow()
        sheet = reader.cards_layout.itemAt(0).widget()
        validation = reader.validation_layout.itemAt(0).widget()
        wide_height = sheet.minimumHeight()
        self.assertGreater(wide_height, 0)
        reader.resize(640, 500)
        self.app.processEvents()
        reader._source_resize_reflow()
        self.assertIs(reader.cards_layout.itemAt(0).widget(), sheet)
        self.assertIs(reader.validation_layout.itemAt(0).widget(), validation)
        self.assertGreaterEqual(sheet.minimumHeight(), wide_height)
        self.assertEqual(reader.view_index, 0)
        self.assertEqual(reader.rendered_card_count, 1)
        self.assertFalse(service.page_checked("character:1", service.cards[0]))
        self.assertTrue(any(long_text.strip() in label.text()
                            for label in sheet.findChildren(QLabel)))

    def test_source_highlights_and_checklist_links_use_unity_tokens(self):
        """Author color spans + linked checks use ONE indexed shared renderer."""
        from PySide6.QtWidgets import QCheckBox
        from app.ui.theme import PALETTE
        from app.ui.entity_link_roles import GUIDE_SOURCE_HIGHLIGHT_COLOR_ROLES

        colored = [
            {"text": f"Rôle {role}", "role": role}
            for role in GUIDE_SOURCE_HIGHLIGHT_COLOR_ROLES
        ]
        action = {
            "action_id": "rich-colors", "kind": "quest", "text": "Début fictif.",
            "rich_blocks": [
                {"type": "paragraph", "runs": [{"text": "Début fictif."}]},
                {"type": "paragraph", "runs": colored},
                {"type": "checklist", "items": [{
                    "id": "link-check", "text": "Objet lié fictif",
                    "checked": False,
                    "runs": [{
                        "text": "Objet lié fictif", "role": "item",
                        "href": "https://example.org/object/2",
                    }],
                }]},
            ],
        }
        route = project_authorized_guide({
            "guide_id": "fictional-colors", "title": "Test coloré",
            "steps": [{"source_step_id": "one", "title": "Test",
                       "actions": [action]}],
        })
        service = ImportedSourceManualRuntimeService(
            self.quest_progress, self.achievement_progress, self.progress,
            route=route,
        )
        widget = SharedGuideManualCard(
            service, "character:1", service.cards[0], 0,
        )
        self.addCleanup(widget.deleteLater)
        # Checklists now own a distinct transparent Dev UI selector.
        # The source label remains visible, but does not open a website.
        text = "\\n".join(
            child.text() for child in widget.findChildren(QLabel)
            if child.objectName() in {
                "GuideManualLine", "GuideManualSourceChecklistText",
            }
        )
        for role, palette_key in GUIDE_SOURCE_HIGHLIGHT_COLOR_ROLES.items():
            self.assertIn(
                f'<span style="color:{PALETTE[palette_key]};">Rôle {role}</span>',
                text,
            )
        self.assertIn("Objet lié fictif", text)
        self.assertNotIn('href="https://example.org/object/2"', text)
        self.assertIn(f'color:{PALETTE["GREEN"]}', text)
        checks = widget.findChildren(QCheckBox, "GuideManualSourceChecklist")
        self.assertFalse(checks)
        self.assertEqual(len(
            widget.findChildren(QLabel, "GuideManualSourceChecklistText")
        ), 1)
        self.assertEqual(
            widget.card["manual_runtime_metadata"]["source_step"]["actions"][0],
            action,
        )

    def test_source_preparation_stays_in_original_sheet_beside_atlas_overlay(self):
        """The source's own instruction must not vanish into global inventory."""
        route = project_authorized_guide({
            "guide_id": "fictional-preparation",
            "title": "Fictional source",
            "steps": [{
                "source_step_id": "one",
                "title": "Original sheet",
                "actions": [
                    {
                        "action_id": "prepare-first", "kind": "prepare",
                        "text": "Préparer exactement deux objets fictifs",
                        "items": [{"name": "Objet fictif", "quantity": 2}],
                    },
                    {
                        "action_id": "talk-next", "kind": "talk",
                        "text": "Parler au PNJ fictif sans résumer",
                    },
                ],
            }],
        })
        card = route["steps"][0]
        # The shared runtime checks the active route's stable identities.
        # Never test a foreign source card with another guide's service.
        source_service = ImportedSourceManualRuntimeService(
            self.quest_progress, self.achievement_progress, self.progress,
            route=route,
        )
        widget = SharedGuideManualCard(source_service, "character:1", card, 0)
        self.addCleanup(widget.deleteLater)
        self.assertEqual(card["a_preparer"][0]["quantity"], 2)
        headings = [
            label.text() for label in widget.findChildren(QLabel, "GuideManualSectionTitle")
        ]
        # Source content stays in one authored sheet, with newline-separated
        # actions and no fabricated UI subsections/headings.
        self.assertEqual(headings, [])
        from PySide6.QtWidgets import QFrame
        rows = widget.findChildren(QFrame, "GuideManualLineRow")
        self.assertEqual(
            [str(row.property("sourceActionId")) for row in rows],
            ["prepare-first", "talk-next"],
        )
        self.assertEqual(
            widget.findChildren(QFrame, "GuideManualSourceReadingSection"), [],
        )
        self.assertEqual(
            widget.findChildren(QFrame, "GuideManualActionSection"), [],
        )
        self.assertTrue(widget.property("continuousGuideReading"))
        # Qt labels contain inline Unity markup: compare the user-visible
        # text after removing tags, not the raw rich-text fragments.
        import re
        from html import unescape
        visible = unescape(re.sub(
            r"<[^>]+>", "",
            " ".join(label.text() for label in widget.findChildren(QLabel)),
        ))
        self.assertIn("Préparer exactement deux objets fictifs", visible)
        self.assertIn("Parler au PNJ fictif sans résumer", visible)

    def test_authorized_source_one_ganymede_sheet_is_one_atlas_page(self):
        """Do not mount the next source page inside the current Atlas page."""
        from PySide6.QtWidgets import QFrame

        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        reader = self.view.stack.currentWidget()
        self.assertIsInstance(reader, SharedGuideManualView)
        self.assertEqual(len(reader.service.cards), 2)
        self.assertEqual(reader.rendered_card_count, 1)
        self.assertEqual(list(reader._reading_step_range(0)), [0])
        first = reader.cards_layout.itemAt(0).widget()
        self.assertEqual(first.card["source_step_id"], "first")
        self.assertTrue(first.property("continuousGuideReading"))
        self.assertFalse(first.findChildren(QLabel, "GuideManualSectionTitle"))
        self.assertEqual(
            [row.property("sourceActionId") for row in first.findChildren(
                QFrame, "GuideManualLineRow",
            )], ["talk"],
        )
        reader.next_button.click()
        QApplication.processEvents()
        self.assertEqual(reader.view_index, 1)
        self.assertEqual(reader.rendered_card_count, 1)
        second = reader.cards_layout.itemAt(0).widget()
        self.assertEqual(second.card["source_step_id"], "second")
        self.assertEqual(
            [row.property("sourceActionId") for row in second.findChildren(
                QFrame, "GuideManualLineRow",
            )], ["travel"],
        )
        self.assertFalse(second.findChildren(QLabel, "GuideManualStageTitle"))
        self.assertFalse(self.progress_path.exists())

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

    def test_shared_validation_uses_source_id_and_does_not_touch_other_guides(self):
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        reader = self.view.stack.currentWidget()
        reader._show_index(0)
        QApplication.processEvents()
        reader.validation_layout.itemAt(0).widget().click()
        QApplication.processEvents()
        self.assertTrue(self.service.page_checked("character:1", self.service.cards[0]))
        self.assertFalse(self.service.page_checked("character:2", self.service.cards[0]))
        self.assertEqual(self.service.route_sheet_progress("character:1"), (1, 2))
        self.assertFalse(self.progress.manual_steps("character:1", "guide_ultime_v5"))
        self.assertFalse(self.progress.manual_steps(
            "character:1", "catalog_manual:dofus_sylvestre"
        ))
        self.view.set_character_key("character:2")
        reader._show_index(0)
        # The header intentionally describes the selected participant team,
        # not the character merely browsing the guide.
        self.assertEqual(reader.global_progress_label.text(), "50 %")
        self.view.guide_participant_service.save_selected_keys(("character:2",))
        reader.refresh(reset_to_active=True)
        reader._show_index(0)
        self.assertEqual(reader.global_progress_label.text(), "0 %")
        self.assertFalse(self.service.page_checked("character:2", self.service.cards[0]))
        self.assertTrue(reader._participant_buttons["character:1"].step_completed)
        self.assertFalse(reader._participant_buttons["character:2"].step_completed)

    def test_source_portrait_hides_saved_completion_on_preview_or_revocation(self):
        self.approved = True
        self.service.set_page_checked("character:1", self.service.cards[0], 0, True)
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        reader = self.view.stack.currentWidget()
        reader._show_index(0)
        portrait = reader._participant_buttons["character:1"]
        self.assertTrue(portrait.step_completed)

        self.approved = False
        reader._show_index(0)
        self.assertFalse(portrait.step_completed)
        self.assertTrue(self.service.page_checked("character:1", self.service.cards[0]))

        self.approved = True
        reader._show_index(0)
        self.assertTrue(portrait.step_completed)
        self.service.cards[0]["manual_review_only"] = True
        reader.refresh()
        self.assertFalse(portrait.step_completed)

    def test_authorized_source_uses_atomic_shared_team_progress_and_undo(self):
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        self.view.guide_participant_service.save_selected_keys(
            ("character:1", "character:2")
        )
        reader = self.view.stack.currentWidget()
        reader.refresh(reset_to_active=True)
        reader._show_index(0)
        QApplication.processEvents()
        reader.validation_layout.itemAt(0).widget().click()
        QApplication.processEvents()
        self.assertTrue(self.service.page_checked("character:1", self.service.cards[0]))
        self.assertTrue(self.service.page_checked("character:2", self.service.cards[0]))
        self.assertEqual(self.service.route_sheet_progress("character:1"), (1, 2))
        self.assertEqual(self.service.route_sheet_progress("character:2"), (1, 2))
        self.assertFalse(self.progress.manual_steps("character:1", "guide_ultime_v5"))
        # Undo only the selected second participant, preserving first.
        self.view.guide_participant_service.save_selected_keys(("character:2",))
        reader.refresh(reset_to_active=True)
        reader._show_index(0)
        QApplication.processEvents()
        undo = reader.validation_layout.itemAt(0).widget()
        self.assertEqual(undo.text(), "Valider")
        undo.click()
        QApplication.processEvents()
        self.assertTrue(self.service.page_checked("character:1", self.service.cards[0]))
        self.assertFalse(self.service.page_checked("character:2", self.service.cards[0]))

    def test_guide_specific_prerequisite_disables_validation_without_order_prompt(self):
        self.service.cards[0]["hard_runtime_gates"] = [
            {"kind": "alignment", "expected": "Bonta"}
        ]
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        reader = self.view.stack.currentWidget()
        reader._show_index(0)
        QApplication.processEvents()
        button = reader.validation_layout.itemAt(0).widget()
        self.assertFalse(button.isEnabled())
        self.assertEqual(button.text(), "Prérequis à vérifier")
        self.assertIn("prérequis", button.toolTip())
        self.assertFalse(self.progress_path.exists())
        self.assertFalse(self.service.manual_order_choice_blocking(
            "character:1", self.service.cards[1],
        ))

    def test_revocation_between_render_and_click_blocks_atomic_team_write(self):
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        reader = self.view.stack.currentWidget()
        reader._show_index(0)
        QApplication.processEvents()
        button = reader.validation_layout.itemAt(0).widget()
        self.assertTrue(button.isEnabled())
        # A trusted release can be revoked after this button was rendered.
        self.approved = False
        button.click()
        QApplication.processEvents()
        self.assertFalse(self.progress_path.exists())
        self.assertFalse(self.service.page_checked("character:1", self.service.cards[0]))
        refreshed = reader.validation_layout.itemAt(0).widget()
        self.assertFalse(refreshed.isEnabled())
        self.assertIn("non autorisé", refreshed.toolTip())
        self.service.set_page_checked("character:1", self.service.cards[0], 0, True)
        self.assertFalse(self.progress_path.exists())

    def test_source_validation_rechecks_approval_after_status_evaluation(self):
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        self.view.guide_participant_service.save_selected_keys(("character:1",))
        reader = self.view.stack.currentWidget()
        reader.refresh(reset_to_active=True)
        reader._show_index(0)
        card = self.service.cards[0]
        real_status = reader._validation_status

        def revoke_during_status(*args):
            result = real_status(*args)
            self.approved = False
            return result

        with patch.object(reader, "_validation_status", side_effect=revoke_during_status):
            reader._page_toggled_for_participants(card, 0, True)
        self.assertFalse(self.service.page_checked("character:1", card))
        self.assertFalse(self.progress_path.exists())

    def test_source_validation_ignores_a_queued_click_for_previous_team(self):
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        reader = self.view.stack.currentWidget()
        self.view.guide_participant_service.save_selected_keys(("character:2",))
        reader.refresh(reset_to_active=True)
        reader._show_index(0)
        card = self.service.cards[0]
        reader._page_toggled_for_participants(card, 0, True, expected_keys=("character:1",))
        for key in ("character:1", "character:2"):
            self.assertFalse(self.service.page_checked(key, card))

    def test_source_validation_rejects_team_changed_inside_final_authorizer(self):
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        self.view.guide_participant_service.save_selected_keys(("character:1",))
        reader = self.view.stack.currentWidget()
        reader.refresh(reset_to_active=True)
        reader._show_index(0)
        card = self.service.cards[0]
        real_status = reader._validation_status
        selected = ["character:1"]
        evaluated = False

        def status(*args):
            nonlocal evaluated
            result = real_status(*args)
            evaluated = True
            return result

        def authorize():
            if evaluated:
                selected[:] = ["character:2"]
            return True

        with patch.object(reader, "_progress_participant_keys",
                          side_effect=lambda: tuple(selected)), patch.object(
            reader, "_validation_status", side_effect=status,
        ), patch.object(self.service, "can_write_progress",
                        side_effect=authorize), patch.object(
            self.progress, "set_manual_steps_for_characters",
        ) as writer:
            reader._page_toggled_for_participants(
                card, 0, True, expected_keys=("character:1",),
            )
            writer.assert_not_called()
        self.assertTrue(evaluated)
        self.assertEqual(selected, ["character:2"])
        self.assertFalse(self.progress_path.exists())

    def test_queued_source_validation_cannot_write_a_review_only_card(self):
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        self.view.guide_participant_service.save_selected_keys(("character:1",))
        reader = self.view.stack.currentWidget()
        reader.refresh(reset_to_active=True)
        reader._show_index(0)
        card = self.service.cards[0]
        self.assertTrue(reader.validation_layout.itemAt(0).widget().isEnabled())
        card["manual_review_only"] = True
        with patch.object(self.progress, "set_manual_steps_for_characters") as writer:
            reader._page_toggled_for_participants(
                card, 0, True, expected_keys=("character:1",),
            )
            writer.assert_not_called()
        self.assertFalse(self.progress_path.exists())

    def test_source_validation_rejects_review_only_transition_inside_authorizer(self):
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        self.view.guide_participant_service.save_selected_keys(("character:1",))
        reader = self.view.stack.currentWidget()
        reader.refresh(reset_to_active=True)
        reader._show_index(0)
        card = self.service.cards[0]
        real_status = reader._validation_status
        evaluated = False

        def status(*args):
            nonlocal evaluated
            result = real_status(*args)
            evaluated = True
            return result

        def authorize():
            if evaluated:
                card["manual_review_only"] = True
            return True

        with patch.object(reader, "_validation_status", side_effect=status), patch.object(
            self.service, "can_write_progress", side_effect=authorize,
        ), patch.object(self.progress, "set_manual_steps_for_characters") as writer:
            reader._page_toggled_for_participants(
                card, 0, True, expected_keys=("character:1",),
            )
            writer.assert_not_called()
        self.assertTrue(evaluated)
        self.assertTrue(card["manual_review_only"])
        self.assertFalse(self.progress_path.exists())

    def test_team_validation_rejects_gate_changes_during_evaluation_or_authorization(self):
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        self.view.guide_participant_service.save_selected_keys(("character:1", "character:2"))
        reader = self.view.stack.currentWidget()
        reader.refresh(reset_to_active=True)
        reader._show_index(0)
        card = self.service.cards[0]
        real_status = reader._validation_status
        for change in ("added", "modified", "evaluator", "status"):
            with self.subTest(change=change):
                card["hard_runtime_gates"] = [] if change == "added" else [{"quest_id": 123}]
                self.service._gate_evaluator = lambda *_: True
                evaluated = False

                def status(*args):
                    nonlocal evaluated
                    result = real_status(*args)
                    evaluated = True
                    if change == "status":
                        card["hard_runtime_gates"][0]["quest_id"] = 456
                    return result

                def authorize():
                    if evaluated:
                        if change == "added":
                            card["hard_runtime_gates"] = [{"quest_id": 456}]
                        elif change == "modified":
                            card["hard_runtime_gates"][0]["quest_id"] = 456
                        elif change == "evaluator":
                            self.service._gate_evaluator = lambda *_: False
                    return True

                with patch.object(reader, "_validation_status", side_effect=status), patch.object(
                    self.service, "can_write_progress", side_effect=authorize,
                ), patch.object(self.progress, "set_manual_steps_for_characters") as writer:
                    reader._page_toggled_for_participants(
                        card, 0, True, expected_keys=("character:1", "character:2"),
                    )
                    writer.assert_not_called()
                self.assertTrue(evaluated)
                self.assertFalse(self.progress_path.exists())

    def test_source_preparation_ready_respects_revocation_and_atomic_team_progress(self):
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        self.view.guide_participant_service.save_selected_keys(
            ("character:1", "character:2")
        )
        reader = self.view.stack.currentWidget()
        reader.refresh(reset_to_active=True)
        need = _PreparationNeed(
            item_key="fictional-preparation-item",
            item_id=None,
            name="Ressource fictive",
            category="Ressources",
            required_by_character=(("character:1", 1), ("character:2", 1)),
        )
        reader._preparation_needs = (need,)
        reader._preparation_team = frozenset(reader.selected_participant_keys())
        # Hold the Python owner: Qt destroys child widgets if the temporary
        # parent frame goes out of scope before the assertions.
        row = reader._preparation_row(need)
        ready = row.findChild(QCheckBox, "GuidePreparationReady")
        self.assertIsNotNone(ready)
        self.assertTrue(ready.isEnabled())
        # Approval can disappear AFTER this checkbox was rendered.
        self.approved = False
        ready.click()
        QApplication.processEvents()
        self.assertFalse(self.progress_path.exists())
        denied_row = reader._preparation_row(need)
        disabled = denied_row.findChild(QCheckBox, "GuidePreparationReady")
        self.assertIsNotNone(disabled)
        self.assertFalse(disabled.isEnabled())
        self.assertIn("non autorisé", disabled.toolTip())

        self.approved = True
        reader._set_need_ready(need, True)
        key = reader._ready_progress_key(need)
        for character in ("character:1", "character:2"):
            self.assertTrue(self.progress.is_manual_step_completed(
                character, self.service.progress_id, key,
            ))
        self.assertFalse(self.progress.manual_steps(
            "character:1", "guide_ultime_v5"
        ))

        # Revocation must also block the undo path, preserving both entries.
        self.approved = False
        reader._set_need_ready(need, False)
        for character in ("character:1", "character:2"):
            self.assertTrue(self.progress.is_manual_step_completed(
                character, self.service.progress_id, key,
            ))

    def test_global_source_items_have_unique_id_counter_and_atomic_manual_state(self):
        """A genuine authorized source writes X/X once per game item ID."""
        from PySide6.QtWidgets import QPushButton, QSpinBox
        from app.modules.encyclopedia.services.guide_source_preparation_rows import (
            global_source_material_rows,
        )

        def authored_step(suffix: str, quantity: int) -> dict:
            intro = "Prévoyez les ressources suivantes :"
            return {
                "source_step_id": suffix, "title": f"Step {suffix}",
                "preparation_block_indexes": [1],
                "actions": [{
                    "action_id": "a_" + suffix, "kind": "talk",
                    "text": intro,
                    "rich_blocks": [
                        {"type": "paragraph", "runs": [{"text": intro}]},
                        {"type": "paragraph", "runs": [
                            {"text": (f"Prévoyez {quantity} " if suffix == "second"
                                      else f"{quantity} "), "role": "plain"},
                            {"text": "Cawotte", "role": "item", "entity_id": 44},
                        ]},
                    ],
                }],
            }

        source = project_authorized_guide({
            "guide_id": "source_fixture", "title": "Fixture",
            "steps": [authored_step("first", 3), authored_step("second", 5)],
        })
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        reader = self.view.stack.currentWidget()
        self.view.guide_participant_service.save_selected_keys(
            ("character:1", "character:2")
        )
        reader.service.cards = tuple(source["steps"])
        with patch.object(self.progress, "preparation_quantities_for_characters",
                          wraps=self.progress.preparation_quantities_for_characters) as bulk, patch.object(
            self.progress, "preparation_quantity",
            side_effect=AssertionError("render must use the bulk snapshot"),
        ), patch(
            "app.modules.encyclopedia.services.guide_source_preparation_rows.global_source_material_rows",
            wraps=global_source_material_rows,
        ) as project_rows:
            reader._render_preparation("Tout")
            self.assertEqual(bulk.call_count, 1)
            self.assertEqual(project_rows.call_count, 1)
        rows = global_source_material_rows(reader.service.cards)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["item_id"], 44)
        self.assertEqual(rows[0]["quantity"], 8)
        self.assertTrue(reader.reading_header.summary_button.isEnabled())

        buttons = reader.preparation_panel.findChildren(
            QPushButton, "GuidePreparationItemCopy"
        )
        self.assertEqual(len(buttons), 1)
        self.assertEqual(buttons[0].text(), "Cawotte")
        button = buttons[0]
        button.click()
        self.assertEqual(QApplication.clipboard().text(), "Cawotte")

        editors = reader.preparation_panel.findChildren(
            QSpinBox, "GuidePreparationQuantity"
        )
        self.assertEqual(len(editors), 1)
        self.assertTrue(editors[0].isEnabled())
        self.assertEqual(editors[0].value(), 0)
        # Verified requirement 8 per character, 2 selected: group target 16.
        self.assertEqual(editors[0].suffix(), "/16")
        from app.ui.components import AtlasGuidePreparationRow, fit_unity_number_spinbox
        self.assertEqual(len(reader.preparation_panel.findChildren(AtlasGuidePreparationRow)), 1)
        self.assertEqual(editors[0].width(), fit_unity_number_spinbox(editors[0]))
        self.assertEqual(editors[0].maximum(), 16)
        # A render rebuild deletes the old Qt widgets via deleteLater.
        # Do not keep Python wrappers to those retired C++ children alive.
        del button, buttons, editors

        reader._set_source_global_material_total(
            rows[0], 3, expected_keys=("character:1",),
        )
        self.assertEqual(reader._source_global_material_total(rows[0]), 0)
        selected = ["character:1", "character:2"]
        checks = 0

        def change_team_on_final_authorization():
            nonlocal checks
            checks += 1
            if checks == 2:
                selected[:] = ["character:2"]
            return True

        with patch.object(reader, "selected_participant_keys",
                          side_effect=lambda: tuple(selected)), patch.object(
            self.service, "can_write_progress", side_effect=change_team_on_final_authorization,
        ), patch.object(self.progress, "set_preparation_quantities_for_characters") as writer:
            reader._set_source_global_material_total(
                rows[0], 3, expected_keys=("character:1", "character:2"),
                expected_service=self.service,
            )
            self.assertEqual(checks, 2)
            writer.assert_not_called()
            reader._set_source_global_material_total(
                rows[0], 3, expected_service=object(),
            )
            writer.assert_not_called()
        self.assertEqual(reader._source_global_material_total(rows[0]), 0)
        reader._set_source_global_material_total(rows[0], 3)
        saved = sum(self.progress.preparation_quantity(
            char, self.service.progress_id, "item:44",
        ) for char in ("character:1", "character:2"))
        self.assertEqual(saved, 3)
        self.assertFalse(self.progress.preparation_quantity(
            "character:1", "guide_ultime_v5", "item:44"
        ))
        reader._set_source_global_material_total(rows[0], 16)
        self.assertEqual(reader._source_global_material_total(rows[0]), 16)
        self.assertEqual(self.progress.preparation_quantity(
            "character:1", self.service.progress_id, "item:44",
        ), 8)
        self.assertEqual(self.progress.preparation_quantity(
            "character:2", self.service.progress_id, "item:44",
        ), 8)
        reader._set_source_global_material_total(rows[0], 0)
        self.assertEqual(reader._source_global_material_total(rows[0]), 0)

        self.approved = False
        reader._set_source_global_material_total(rows[0], 8)
        self.assertEqual(reader._source_global_material_total(rows[0]), 0)
        reader._render_preparation("Tout")
        self.assertFalse(reader.preparation_panel.findChild(
            QSpinBox, "GuidePreparationQuantity"
        ).isEnabled())
        # Drain deferred row destruction before the class-wide QApplication
        # teardown on Windows; avoid a stale Qt pointer at interpreter exit.
        reader._clear_preparation_rows()
        QApplication.processEvents()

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
