from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from app.modules.encyclopedia.services.guide_progress_service import (
    GuideProgressService,
)
from app.modules.encyclopedia.services.guide_imported_manual_runtime_service import (
    ImportedSourceManualRuntimeService,
)
from app.modules.encyclopedia.services.guide_shared_route_contract import (
    project_authorized_guide,
)


def _source_route(guide_id: str = "fictional-route") -> dict:
    return project_authorized_guide({
        "guide_id": guide_id,
        "title": f"Fictitious {guide_id}",
        "steps": [
            {
                "source_step_id": "first",
                "title": "Talk to fictional NPC",
                "quest_ids": [123],
                "actions": [
                    {"action_id": "talk", "kind": "talk",
                     "text": "Parler au PNJ fictif", "npc": "PNJ fictif"},
                ],
            },
            {
                "source_step_id": "second",
                "title": "Travel",
                "coordinates": [5, -2],
                "actions": [
                    {"action_id": "travel", "kind": "travel",
                     "text": "Aller en [5,-2]", "coordinates": [5, -2]},
                ],
            },
        ],
    })


def _checklist_route(guide_id: str = "fictional-checklist") -> dict:
    def step(step_id: str) -> dict:
        return {
            "source_step_id": step_id, "title": "Étape fictive",
            "preparation_block_indexes": [2],
            "actions": [{
                "action_id": 17, "kind": "talk", "text": "Parler au PNJ fictif",
                "rich_blocks": [
                    {"type": "paragraph", "runs": [{"text": "Parler au PNJ fictif"}]},
                    {"type": "checklist", "items": [
                        {"id": "talk", "text": "Choisir la réponse", "checked": True},
                        {"id": "next", "text": "Reparler au PNJ", "checked": False},
                        {"id": "monster", "text": "2 Monstre fictif", "checked": False,
                         "runs": [{"text": "2 "}, {"text": "Monstre fictif",
                                  "role": "monster", "entity_id": 731}]},
                    ]},
                    {"type": "checklist", "items": [
                        {"id": "prep", "text": "Préparer un objet", "checked": False},
                    ]},
                ],
            }],
        }
    return project_authorized_guide({
        "guide_id": guide_id, "title": "Guide fictif",
        "steps": [step("first"), step("second")],
    })


class ImportedSourceRuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.progress_path = Path(self.temp.name) / "guide_progress.json"
        self.guide_progress = GuideProgressService(self.progress_path)
        self.others = SimpleNamespace(reload=lambda: None)

    def _runtime(self, route: dict) -> ImportedSourceManualRuntimeService:
        service = ImportedSourceManualRuntimeService(
            self.others, self.others, self.guide_progress, route=route,
        )
        # Fixture-only explicit authorizer. Production injection requires an
        # independent certified-route witness before the same guard is set.
        service.set_authorization_guard(
            lambda guide_id, projected: projected["id"] == guide_id,
        )
        return service

    def test_source_checklist_persists_without_completing_a_quest_or_sheet(self):
        route = _checklist_route()
        service = self._runtime(route)
        stage = service.cards[0]["manual_stage_id"]
        key = (stage, "17", "talk")
        # An authored checked flag must not pre-complete a player's action.
        self.assertFalse(service.source_checklist_checked("character:1", *key))
        self.assertTrue(service.set_source_checklist_checked(
            "character:1", *key, True, expected=False,
        ))
        self.assertFalse(service.source_checklist_checked("character:2", *key))
        self.assertFalse(service.source_checklist_checked(
            "character:1", service.cards[1]["manual_stage_id"], "17", "talk",
        ))
        other = self._runtime(_checklist_route("other-checklist"))
        self.assertFalse(other.source_checklist_checked(
            "character:1", other.cards[0]["manual_stage_id"], "17", "talk",
        ))
        self.assertEqual(service.route_sheet_progress("character:1"), (0, 2))
        self.assertFalse(self.guide_progress.manual_steps("character:1", service.progress_id))
        route["steps"].reverse()
        for index, card in enumerate(route["steps"], 1):
            card["index"] = index
        reloaded = ImportedSourceManualRuntimeService(
            self.others, self.others, GuideProgressService(self.progress_path), route=route,
        )
        self.assertEqual(reloaded.cards[1]["manual_stage_id"], stage)
        self.assertTrue(reloaded.source_checklist_checked("character:1", *key))
        reloaded.set_authorization_guard(lambda *_: True)
        self.assertTrue(reloaded.set_source_checklist_checked(
            "character:1", *key, False, expected=True,
        ))
        self.assertFalse(service.source_checklist_checked("character:1", *key))

    def test_source_checklist_compare_and_swap_preserves_other_objectives(self):
        route = _checklist_route()
        service = self._runtime(route)
        other = ImportedSourceManualRuntimeService(
            self.others, self.others, GuideProgressService(self.progress_path), route=route,
        )
        other.set_authorization_guard(lambda *_: True)
        stage = service.cards[0]["manual_stage_id"]
        key = (stage, "17", "talk")
        self.assertFalse(other.source_checklist_checked("character:1", *key))
        self.assertTrue(service.set_source_checklist_checked(
            "character:1", *key, True, expected=False,
        ))
        self.assertFalse(other.set_source_checklist_checked(
            "character:1", *key, False, expected=False,
        ))
        self.assertTrue(other.set_source_checklist_checked(
            "character:1", stage, "17", "next", True, expected=False,
        ))
        self.assertTrue(service.set_source_monster_count(
            "character:1", stage, "17", "monster", 2, expected=0,
        ))
        self.assertTrue(service.source_checklist_checked("character:1", *key))
        self.assertTrue(service.source_checklist_checked(
            "character:1", stage, "17", "next",
        ))
        self.assertEqual(other.source_monster_count(
            "character:1", stage, "17", "monster",
        ), 2)

    def test_source_checklist_rejects_untrusted_or_non_route_writes(self):
        route = _checklist_route()
        stage = route["steps"][0]["manual_stage_id"]
        key = (stage, "17", "talk")
        service = ImportedSourceManualRuntimeService(
            self.others, self.others, self.guide_progress, route=route,
        )
        self.assertFalse(service.set_source_checklist_checked(
            "character:1", *key, True, expected=False,
        ))
        allowed = {"value": True}
        service.set_authorization_guard(lambda *_: allowed["value"])
        for bad in ((stage, "17", "prep"), (stage, "17", "monster"),
                    (stage, "17", "missing"), (stage, "foreign", "talk"),
                    ("source:other:first", "17", "talk")):
            with self.subTest(key=bad), self.assertRaises(ValueError):
                service.set_source_checklist_checked(
                    "character:1", *bad, True, expected=False,
                )
        with self.assertRaises(ValueError):
            service.set_source_checklist_checked("character:1", *key, 1, expected=False)
        self.assertFalse(self.progress_path.exists())
        self.assertTrue(service.set_source_checklist_checked(
            "character:1", *key, True, expected=False,
        ))
        before = self.progress_path.read_bytes()
        allowed["value"] = False
        self.assertFalse(service.set_source_checklist_checked(
            "character:1", *key, False, expected=True,
        ))
        service.retire()
        self.assertFalse(service.set_source_checklist_checked(
            "character:1", *key, False, expected=True,
        ))
        self.assertEqual(self.progress_path.read_bytes(), before)
        route["steps"][0]["hard_runtime_gates"] = [{"quest_id": 123}]
        blocked = self._runtime(route)
        self.assertFalse(blocked.set_source_checklist_checked(
            "character:2", *key, True, expected=False,
        ))
        self.assertEqual(self.progress_path.read_bytes(), before)

    def test_review_only_source_stage_cannot_write_objective_progress(self):
        route = _checklist_route()
        route["steps"][0]["manual_review_only"] = True
        service = self._runtime(route)
        stage = service.cards[0]["manual_stage_id"]
        with self.assertRaisesRegex(ValueError, "review-only"):
            service.set_source_checklist_checked(
                "character:1", stage, "17", "talk", True, expected=False,
            )
        self.assertFalse(self.progress_path.exists())

    def test_review_only_stage_blocks_direct_completion_and_undo(self):
        service = self._runtime(_checklist_route())
        card, other = service.cards
        stage = card["manual_stage_id"]
        service.set_page_checked("character:1", card, 0, True)
        before = self.progress_path.read_bytes()
        card["manual_review_only"] = True
        for checked in (False, True):
            service.set_manual_checked("character:1", stage, checked)
            service.set_page_checked("character:2", card, 0, checked)
        self.assertEqual(self.progress_path.read_bytes(), before)
        self.assertTrue(service.page_checked("character:1", card))
        self.assertFalse(service.page_checked("character:2", card))
        service.set_page_checked("character:2", other, 1, True)
        self.assertTrue(service.page_checked("character:2", other))

    def test_stage_becoming_review_only_during_authorization_cannot_write(self):
        for operation in ("page", "checklist", "monster"):
            with self.subTest(operation=operation):
                service = self._runtime(_checklist_route())
                card = service.cards[0]
                stage = card["manual_stage_id"]

                def authorize(*_args):
                    card["manual_review_only"] = True
                    return True

                service.set_authorization_guard(authorize)
                if operation == "page":
                    service.set_page_checked("character:1", card, 0, True)
                elif operation == "checklist":
                    self.assertFalse(service.set_source_checklist_checked(
                        "character:1", stage, "17", "talk", True, expected=False,
                    ))
                else:
                    self.assertFalse(service.set_source_monster_count(
                        "character:1", stage, "17", "monster", 1, expected=0,
                    ))
                self.assertTrue(card["manual_review_only"])
                self.assertFalse(self.progress_path.exists())

    def test_gate_contract_changed_during_callbacks_refuses_stale_writes(self):
        for operation in ("page", "checklist", "monster"):
            for change in ("added", "modified", "evaluator", "gate_callback"):
                with self.subTest(operation=operation, change=change):
                    route = _checklist_route()
                    if change != "added":
                        route["steps"][0]["hard_runtime_gates"] = [{"quest_id": 123}]
                    service = self._runtime(route)
                    card = service.cards[0]
                    stage = card["manual_stage_id"]

                    def evaluate(*_args):
                        if change == "gate_callback":
                            card["hard_runtime_gates"][0]["quest_id"] = 456
                        return True

                    def authorize(*_args):
                        if change == "added":
                            card["hard_runtime_gates"] = [{"quest_id": 456}]
                        elif change == "modified":
                            card["hard_runtime_gates"][0]["quest_id"] = 456
                        elif change == "evaluator":
                            service._gate_evaluator = lambda *_: False
                        return True

                    service._gate_evaluator = evaluate
                    service.set_authorization_guard(authorize)
                    if operation == "page":
                        service.set_page_checked("character:1", card, 0, True)
                    elif operation == "checklist":
                        self.assertFalse(service.set_source_checklist_checked(
                            "character:1", stage, "17", "talk", True, expected=False,
                        ))
                    else:
                        self.assertFalse(service.set_source_monster_count(
                            "character:1", stage, "17", "monster", 1, expected=0,
                        ))
                    self.assertFalse(self.progress_path.exists())

    def test_objective_contract_changes_during_callbacks_refuse_stale_writes(self):
        for operation in ("checklist", "monster", "dungeon"):
            for callback in ("gate", "authorize", "catalogue"):
                if callback == "catalogue" and operation != "dungeon":
                    continue
                for mutation in ("hide", "remove", "target"):
                    with self.subTest(operation=operation, callback=callback, mutation=mutation):
                        route = _checklist_route()
                        card = route["steps"][0]
                        card["hard_runtime_gates"] = [{"quest_id": 123}]
                        rich = card["manual_runtime_metadata"]["source_step"]["actions"][0]["rich_blocks"]
                        rich.append({"type": "paragraph", "runs": [
                            {"text": "Effectuez le donjon "},
                            {"text": "Donjon fictif", "role": "dungeon", "entity_id": 42},
                        ]})
                        service = self._runtime(route)
                        card = service.cards[0]
                        stage = card["manual_stage_id"]
                        actions = card["manual_runtime_metadata"]["source_step"]["actions"]
                        rich = actions[0]["rich_blocks"]

                        def change():
                            if mutation == "hide":
                                card["manual_preparation_block_indexes"].append(
                                    3 if operation == "dungeon" else 1,
                                )
                            elif mutation == "remove":
                                actions.clear()
                            elif operation == "dungeon":
                                rich[3]["runs"][1]["entity_id"] = 43
                            elif operation == "monster":
                                rich[1]["items"][2]["runs"][0]["text"] = "1 "
                            else:
                                rich[1]["items"][0]["id"] = "changed"

                        def gate(*_args):
                            if callback == "gate":
                                change()
                            return True

                        def authorize(*_args):
                            if callback == "authorize":
                                change()
                            return True

                        def catalogue(_dungeon_id):
                            if callback == "catalogue":
                                change()
                            return ((9, "Donjon fictif"),)

                        snapshot = tuple(service._source_objective_blocks(stage, "17"))
                        self.assertTrue(service.source_objective_snapshot_current(stage, "17", snapshot))
                        service._gate_evaluator = gate
                        service.set_authorization_guard(authorize)
                        if operation == "checklist":
                            result = service.set_source_checklist_checked(
                                "character:1", stage, "17", "talk", True, expected=False,
                            )
                        elif operation == "monster":
                            result = service.set_source_monster_count(
                                "character:1", stage, "17", "monster", 2, expected=0,
                            )
                        else:
                            from unittest.mock import Mock, patch
                            service.achievement_progress = Mock()
                            with patch(
                                "app.modules.encyclopedia.services.guide_imported_manual_runtime_service."
                                "dungeon_achievement_labels", side_effect=catalogue,
                            ):
                                result = service.set_source_dungeon_achievement(
                                    "character:1", stage, "17", 42, 9, True,
                                )
                            service.achievement_progress.set_achievement_completed.assert_not_called()
                        self.assertFalse(result)
                        self.assertFalse(service.source_objective_snapshot_current(stage, "17", snapshot))
                        self.assertFalse(self.progress_path.exists())

    def test_page_undo_still_allowed_when_its_unchanged_gate_is_unsatisfied(self):
        route = _source_route()
        route["steps"][0]["hard_runtime_gates"] = [{"quest_id": 123}]
        service = self._runtime(route)
        card = service.cards[0]
        service._gate_evaluator = lambda *_: True
        service.set_page_checked("character:1", card, 0, True)
        self.assertTrue(service.page_checked("character:1", card))
        service._gate_evaluator = lambda *_: False
        service.set_page_checked("character:1", card, 0, False)
        self.assertFalse(service.page_checked("character:1", card))

    def test_selected_source_never_loads_the_generated_v5_or_optimized_route(self):
        route = _source_route()
        service = self._runtime(route)
        self.assertTrue(service.available)
        self.assertEqual(service.guide_id, "source_guide:fictional-route")
        self.assertEqual(service.progress_id, service.guide_id)
        self.assertEqual(service.guide_title, "Fictitious fictional-route")
        self.assertEqual(len(service.cards), 2)
        self.assertEqual(service.page_key(service.cards[0], 0),
                         "source:fictional-route:first")
        self.assertEqual(service.page_key(service.cards[1], 1),
                         "source:fictional-route:second")
        self.assertEqual(service.route_sheet_progress("character:1"), (0, 2))
        self.assertEqual(service.first_incomplete_index("character:1"), 0)
        self.assertFalse(self.progress_path.exists())
        with self.assertRaisesRegex(RuntimeError, "explicit injection"):
            service.load()

    def test_stable_source_progress_is_atomic_and_isolated_by_guide_and_character(self):
        left = self._runtime(_source_route("fictional-left"))
        right = self._runtime(_source_route("fictional-right"))
        self.assertNotEqual(left.progress_id, right.progress_id)
        self.assertNotEqual(left.page_key(left.cards[0]), right.page_key(right.cards[0]))
        left.set_page_checked("character:1", left.cards[0], 0, True)
        self.assertTrue(left.page_checked("character:1", left.cards[0], 0))
        self.assertFalse(left.page_checked("character:2", left.cards[0], 0))
        self.assertFalse(right.page_checked("character:1", right.cards[0], 0))
        self.assertEqual(left.route_sheet_progress("character:1"), (1, 2))
        self.assertEqual(left.first_incomplete_index("character:1"), 1)
        self.assertEqual(right.route_sheet_progress("character:1"), (0, 2))
        self.assertFalse(self.guide_progress.manual_steps(
            "character:1", "guide_ultime_v5"
        ))
        self.assertFalse(self.guide_progress.manual_steps(
            "character:1", "catalog_manual:dofus_sylvestre"
        ))
        left.set_page_checked("character:1", left.cards[0], 0, False)
        self.assertEqual(left.route_sheet_progress("character:1"), (0, 2))

    def test_bulk_completion_flags_read_one_fresh_snapshot_per_character(self):
        from unittest.mock import patch

        service = self._runtime(_source_route())
        service.set_page_checked("character:1", service.cards[0], 0, True)
        service.set_page_checked("character:2", service.cards[1], 1, True)
        with patch.object(self.guide_progress, "manual_steps",
                          wraps=self.guide_progress.manual_steps) as snapshot:
            first = service.route_completion_flags("character:1")
            second = service.route_completion_flags("character:2")
            self.assertEqual(snapshot.call_count, 2)
            self.assertEqual(first, bytes((1, 0)))
            self.assertEqual(second, bytes((0, 1)))
            self.assertEqual(sum(all(pair) for pair in zip(first, second)), 0)
        service.set_page_checked("character:1", service.cards[1], 1, True)
        self.assertEqual(service.route_completion_flags("character:1"), bytes((1, 1)))
        self.assertEqual(service.route_sheet_progress("character:1"), (2, 2))
        self.assertEqual(service.route_sheet_progress("character:2"), (1, 2))

    def test_missing_revoked_or_failing_authorization_never_writes_progress(self):
        service = ImportedSourceManualRuntimeService(
            self.others, self.others, self.guide_progress,
            route=_source_route(),
        )
        card = service.cards[0]
        self.assertFalse(service.can_write_progress())
        service.set_page_checked("character:1", card, 0, True)
        self.assertFalse(self.progress_path.exists())
        allow = {"ok": True}
        service.set_authorization_guard(
            lambda _route, _document: allow["ok"],
        )
        self.assertTrue(service.can_write_progress())
        service.set_page_checked("character:1", card, 0, True)
        self.assertTrue(service.page_checked("character:1", card))
        allow["ok"] = False
        service.set_page_checked("character:1", card, 0, False)
        self.assertTrue(service.page_checked("character:1", card))
        service.set_authorization_guard(
            lambda _route, _document: (_ for _ in ()).throw(RuntimeError("revoked")),
        )
        self.assertFalse(service.can_write_progress())
        service.set_page_checked("character:2", card, 0, True)
        self.assertFalse(service.page_checked("character:2", card))

    def test_authorizer_cannot_allow_one_final_write_after_runtime_changes(self):
        for change in ("retire", "replace_guard", "replace_route", "change_progress_id"):
            with self.subTest(change=change):
                service = self._runtime(_source_route())
                card = service.cards[0]

                def authorize(_guide_id, _route):
                    if change == "retire":
                        service.retire()
                    elif change == "replace_guard":
                        service.set_authorization_guard(lambda *_: False)
                    elif change == "replace_route":
                        service.route = copy.deepcopy(service.route)
                    else:
                        service.progress_id = "source_guide:another-guide"
                    return True

                service.set_authorization_guard(authorize)
                service.set_page_checked("character:1", card, 0, True)
                self.assertFalse(self.progress_path.exists())

    def test_prerequisite_without_guide_policy_blocks_validation_not_display(self):
        route = _source_route()
        route["steps"][0]["hard_runtime_gates"] = [
            {"kind": "alignment", "expected": "Bonta"},
        ]
        pending = self._runtime(route)
        first = pending.cards[0]
        self.assertTrue(pending.available)
        self.assertEqual(len(pending.manual_sections_for_card("character:1", first)["now"]), 1)
        self.assertTrue(pending.manual_order_choice_blocking("character:1", first))
        pending.set_page_checked("character:1", first, 0, True)
        self.assertFalse(self.progress_path.exists())
        self.assertIn("prérequis", pending.manual_validation_block_reason())
        self.assertFalse(pending.manual_order_choice_blocking(
            "character:1", pending.cards[1],
        ))

    def test_qualified_per_guide_policy_is_per_character_and_fails_closed(self):
        route = _source_route()
        route["steps"][0]["hard_runtime_gates"] = [
            {"kind": "alignment", "expected": "Bonta"},
        ]
        authorized = ImportedSourceManualRuntimeService(
            self.others, self.others, self.guide_progress,
            route=route,
            gate_evaluator=lambda key, _card: key == "character:1",
        )
        authorized.set_authorization_guard(lambda _id, _route: True)
        first = authorized.cards[0]
        self.assertFalse(authorized.manual_order_choice_blocking("character:1", first))
        self.assertTrue(authorized.manual_order_choice_blocking("character:2", first))
        authorized.set_page_checked("character:2", first, 0, True)
        self.assertFalse(self.progress_path.exists())
        authorized.set_page_checked("character:1", first, 0, True)
        self.assertTrue(authorized.page_checked("character:1", first))
        self.assertFalse(authorized.page_checked("character:2", first))
        denied = ImportedSourceManualRuntimeService(
            self.others, self.others, self.guide_progress,
            route=route,
            gate_evaluator=lambda *_: (_ for _ in ()).throw(ValueError("unavailable")),
        )
        denied.set_authorization_guard(lambda *_: True)
        self.assertTrue(denied.manual_order_choice_blocking("character:2", denied.cards[0]))

    def test_direct_progress_write_cannot_skip_hard_prerequisites(self):
        route = _source_route()
        route["steps"][0]["hard_runtime_gates"] = [
            {"kind": "alignment", "expected": "Bonta"},
        ]
        service = self._runtime(route)
        key = service.cards[0]["manual_stage_id"]
        # Shared UI can write by key, not only through set_page_checked().
        service.set_manual_checked("character:1", key, True)
        self.assertFalse(service.manual_checked("character:1", key))
        self.assertFalse(self.progress_path.exists())
        # Removing a precondition on an external copy never changes authority.
        forged = copy.deepcopy(service.cards[0])
        forged["hard_runtime_gates"] = []
        service.set_page_checked("character:1", forged, 0, True)
        self.assertFalse(self.progress_path.exists())

    def test_only_literal_true_from_authorizer_and_gate_can_write(self):
        route = _source_route()
        route["steps"][0]["hard_runtime_gates"] = [
            {"kind": "alignment", "expected": "Bonta"},
        ]
        service = ImportedSourceManualRuntimeService(
            self.others, self.others, self.guide_progress, route=route,
            gate_evaluator=lambda *_: "yes",
        )
        service.set_authorization_guard(lambda *_: 1)
        key = service.cards[0]["manual_stage_id"]
        self.assertFalse(service.can_write_progress())
        service.set_manual_checked("character:1", key, True)
        self.assertFalse(self.progress_path.exists())
        service.set_authorization_guard(lambda *_: True)
        self.assertTrue(service.can_write_progress())
        self.assertTrue(service.manual_order_choice_blocking(
            "character:1", service.cards[0],
        ))
        service.set_manual_checked("character:1", key, True)
        self.assertFalse(self.progress_path.exists())
        service._gate_evaluator = lambda *_: True
        service.set_manual_checked("character:1", key, True)
        self.assertTrue(service.manual_checked("character:1", key))

    def test_foreign_copied_card_cannot_inject_sections_or_evaluator_payload(self):
        route = _source_route()
        route["steps"][0]["hard_runtime_gates"] = [
            {"kind": "alignment", "expected": "Bonta"},
        ]
        evaluated = []

        def evaluate(character_key, card):
            evaluated.append((character_key, card["manual_sections"]["now"][0]["text"]))
            return card["manual_sections"]["now"][0]["text"] == "Parler au PNJ fictif"

        service = ImportedSourceManualRuntimeService(
            self.others, self.others, self.guide_progress, route=route,
            gate_evaluator=evaluate,
        )
        service.set_authorization_guard(lambda *_: True)
        copied = copy.deepcopy(service.cards[0])
        copied["manual_sections"]["now"][0]["text"] = "FAUX OBJECTIF"
        copied["hard_runtime_gates"] = []
        self.assertEqual(
            service.manual_sections_for_card("character:1", copied),
            service.cards[0]["manual_sections"],
        )
        self.assertEqual(
            service.manual_lines_for_card("character:1", copied),
            service.cards[0]["manual_sections"]["now"],
        )
        self.assertFalse(service.manual_order_choice_blocking("character:1", copied))
        service.set_page_checked("character:1", copied, 0, True)
        self.assertTrue(service.page_checked("character:1", service.cards[0]))
        self.assertEqual(evaluated, [
            ("character:1", "Parler au PNJ fictif"),
            ("character:1", "Parler au PNJ fictif"),
        ])

    def test_shared_reader_getters_never_leak_mutable_canonical_source(self):
        service = self._runtime(_source_route())
        card = service.cards[0]
        original_text = card["manual_sections"]["now"][0]["text"]

        sections = service.manual_sections_for_card("character:1", card)
        lines = service.manual_lines_for_card("character:1", card)
        self.assertIsNot(sections, card["manual_sections"])
        self.assertIsNot(lines[0], card["manual_sections"]["now"][0])
        sections["now"][0]["text"] = "UI overwritten action"
        sections["now"].append({"kind": "action", "text": "UI injected action"})
        lines[0]["text"] = "UI overwritten line"

        self.assertEqual(card["manual_sections"]["now"][0]["text"], original_text)
        self.assertEqual(len(card["manual_sections"]["now"]), 1)
        self.assertEqual(
            service.manual_sections_for_card("character:1", card)["now"][0]["text"],
            original_text,
        )
        self.assertEqual(
            service.manual_lines_for_card("character:1", card)[0]["text"],
            original_text,
        )
        self.assertFalse(self.progress_path.exists())

    def test_buggy_runtime_evaluator_cannot_clear_future_source_gates(self):
        route = _source_route()
        route["steps"][0]["hard_runtime_gates"] = [
            {"kind": "alignment", "expected": "Bonta"},
        ]
        evaluated = []

        def corrupting_evaluator(character_key, supplied_card):
            evaluated.append(character_key)
            supplied_card["hard_runtime_gates"].clear()
            supplied_card["manual_sections"]["now"][0]["text"] = "TAMPERED"
            return False

        service = ImportedSourceManualRuntimeService(
            self.others, self.others, self.guide_progress,
            route=route, gate_evaluator=corrupting_evaluator,
        )
        service.set_authorization_guard(lambda *_: True)
        key = service.page_key(service.cards[0])
        for _ in range(2):
            service.set_manual_checked("character:1", key, True)
            self.assertFalse(service.manual_checked("character:1", key))
        self.assertEqual(evaluated, ["character:1", "character:1"])
        self.assertEqual(
            service.cards[0]["hard_runtime_gates"],
            [{"kind": "alignment", "expected": "Bonta"}],
        )
        self.assertEqual(
            service.cards[0]["manual_sections"]["now"][0]["text"],
            "Parler au PNJ fictif",
        )
        self.assertFalse(self.progress_path.exists())

    def test_single_gate_evaluation_per_page_write_and_fail_closed(self):
        route = _source_route()
        route["steps"][0]["hard_runtime_gates"] = [
            {"kind": "alignment", "expected": "Bonta"},
        ]
        calls = []
        service = ImportedSourceManualRuntimeService(
            self.others, self.others, self.guide_progress, route=route,
            gate_evaluator=lambda key, card: (calls.append((key, card)), False)[1],
        )
        service.set_authorization_guard(lambda *_: True)
        service.set_page_checked("character:1", service.cards[0], 0, True)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1], service.cards[0])
        self.assertIsNot(calls[0][1], service.cards[0])
        self.assertFalse(self.progress_path.exists())
        with self.assertRaisesRegex(ValueError, "Unknown source step"):
            service.manual_order_choice_blocking(
                "character:1", {"manual_stage_id": "source:foreign:first"},
            )

    def test_source_quest_name_never_auto_completes_uncertified_action(self):
        route = _source_route()
        service = self._runtime(route)
        card = service.cards[0]
        self.assertEqual(card["manual_quest_ids"], [123])
        self.assertFalse(service.card_auto_complete("character:1", card))
        self.assertEqual(service.card_automatic_values("character:1", card), ())
        self.assertFalse(service.page_checked("character:1", card))
        self.assertEqual(service.progress("character:1").full_success_total, 0)
        self.assertFalse(self.progress_path.exists())

    def test_source_cards_are_detached_and_allow_no_cross_route_progress_key(self):
        source = _source_route()
        service = self._runtime(source)
        source["steps"][0]["manual_title"] = "OUTSIDE MUTATION"
        source["steps"][0]["manual_sections"]["now"][0]["text"] = "FAKE"
        self.assertNotIn("OUTSIDE", service.cards[0]["manual_title"])
        self.assertNotEqual(
            service.cards[0]["manual_sections"]["now"][0]["text"], "FAKE",
        )
        with self.assertRaisesRegex(ValueError, "Unknown source step"):
            service.page_key({"manual_stage_id": "source:fictional-right:first"})
        self.assertFalse(self.progress_path.exists())

    def test_manual_source_progress_keys_cannot_target_another_route(self):
        service = self._runtime(_source_route())
        invalid_keys = (
            "source:another-route:first",
            "source:fictional-route:unknown",
            "__ui:preparation_ready:source_guide:another-route:item",
            "__ui:preparation_ready:source_guide:fictional-route:",
            "__ui:unrecognized",
            None,
        )
        for key in invalid_keys:
            with self.subTest(key=key):
                with self.assertRaisesRegex(ValueError, "Unknown or foreign"):
                    service.set_manual_checked("character:1", key, True)
        self.assertFalse(self.progress_path.exists())
        # Keep the two existing shared-header and preparation UI controls.
        lock_key = "__ui:shared_route_locked__"
        ready_key = f"__ui:preparation_ready:{service.guide_id}:fictional-item"
        service.set_manual_checked("character:1", lock_key, True)
        service.set_manual_checked("character:1", ready_key, True)
        self.assertTrue(service.manual_checked("character:1", lock_key))
        self.assertTrue(service.manual_checked("character:1", ready_key))
        self.assertEqual(
            self.guide_progress.manual_steps("character:1", service.progress_id),
            {lock_key, ready_key},
        )
        self.assertFalse(self.guide_progress.manual_steps(
            "character:1", "guide_ultime_v5"
        ))

    def test_forged_copy_cannot_bypass_guide_specific_runtime_gates(self):
        route = _source_route()
        route["steps"][0]["hard_runtime_gates"] = [
            {"kind": "alignment", "expected": "Bonta"},
        ]
        service = self._runtime(route)
        forged = copy.deepcopy(service.cards[0])
        forged["hard_runtime_gates"] = []
        # The stable key is still valid, but a copied card is not the
        # authority for its prerequisites.
        self.assertEqual(service.page_key(forged), service.page_key(service.cards[0]))
        service.set_page_checked("character:1", forged, 0, True)
        self.assertFalse(self.progress_path.exists())
        self.assertFalse(service.page_checked("character:1", service.cards[0]))

    def test_reordering_or_inserting_steps_preserves_stable_progress(self):
        old = _source_route()
        service = self._runtime(old)
        service.set_page_checked("character:1", service.cards[1], 1, True)
        original_key = service.page_key(service.cards[1])
        changed = copy.deepcopy(old)
        new_card = copy.deepcopy(changed["steps"][0])
        new_card["source_step_id"] = "inserted"
        new_card["manual_stage_id"] = "source:fictional-route:inserted"
        changed["steps"].insert(0, new_card)
        for index, card in enumerate(changed["steps"], 1):
            card["index"] = index
        rebuilt = self._runtime(changed)
        self.assertEqual(rebuilt.page_key(rebuilt.cards[2]), original_key)
        self.assertEqual(rebuilt.route_sheet_progress("character:1"), (1, 3))
        self.assertEqual(rebuilt.first_incomplete_index("character:1"), 0)
        self.assertFalse(rebuilt.page_checked("character:2", rebuilt.cards[2], 2))

    def test_direct_injection_rejects_unsafe_projected_ids_and_boolean_indexes(self):
        baseline = _source_route()
        bad_guides = (
            "..", "with spaces", "slash/path", ".",
            "control\n", "x" * 121, "colon:id",
        )
        for bad in bad_guides:
            with self.subTest(guide=bad):
                route = copy.deepcopy(baseline)
                route["id"] = "source_guide:" + bad
                with self.assertRaises(ValueError):
                    self._runtime(route)
                self.assertFalse(self.progress_path.exists())
        for bad in ("..", "space in step", "escape/step", "weird:step", "x" * 121):
            with self.subTest(step=bad):
                route = copy.deepcopy(baseline)
                route["steps"][0]["source_step_id"] = bad
                route["steps"][0]["manual_stage_id"] = f"source:fictional-route:{bad}"
                with self.assertRaises(ValueError):
                    self._runtime(route)
                self.assertFalse(self.progress_path.exists())
        route = copy.deepcopy(baseline)
        route["steps"][0]["index"] = True
        with self.assertRaisesRegex(ValueError, "ordering"):
            self._runtime(route)

    def test_rejects_mismatched_duplicate_or_unprojected_cards_before_navigation(self):
        baseline = _source_route()
        mutations = (
            lambda x: x.update({"id": "guide_complet"}),
            lambda x: x.update({"source_compliance": "CERTIFIED"}),
            lambda x: x["steps"][0].update({"manual_stage_id": "source:other:first"}),
            lambda x: x["steps"][0].update({"manual_source": False}),
            lambda x: x["steps"][0].update({"manual_sections": None}),
            lambda x: x["steps"][0].update({"index": 777}),
            lambda x: x["steps"].append(copy.deepcopy(x["steps"][0])),
        )
        for change in mutations:
            with self.subTest(change=change):
                route = copy.deepcopy(baseline)
                change(route)
                with self.assertRaises(ValueError):
                    self._runtime(route)
                self.assertFalse(self.progress_path.exists())


if __name__ == "__main__":
    unittest.main()
