from __future__ import annotations

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QCheckBox, QLabel, QSpinBox

from app.modules.encyclopedia.services.guide_progress_service import (
    GuideProgressService,
)
from app.modules.encyclopedia.services.guide_imported_manual_runtime_service import (
    ImportedSourceManualRuntimeService,
)
from app.modules.encyclopedia.views.shared_manual_guide_view import SharedGuideManualCard
from app.modules.encyclopedia.services.guide_shared_route_contract import (
    project_authorized_guide,
)
from tests.imported_source_reader_case import ImportedSourceReaderCase


class SourceObjectivesQtTests(ImportedSourceReaderCase):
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
                        patch("app.modules.encyclopedia.views.shared_manual_objectives."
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
        view_provider = "app.modules.encyclopedia.views.shared_manual_objectives.dungeon_achievement_labels"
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


if __name__ == "__main__":
    unittest.main()
