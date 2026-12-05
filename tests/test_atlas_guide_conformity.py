"""Adversarial tests for the standalone, read-only guide conformity comparator."""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.atlas_guide_conformity import before_after, compare, main


def reference() -> dict:
    return {
        "reference_verified": True, "rights_verified": True, "complete": True,
        "guides": [
            {"guide_id": 2219, "title": "Route alpha", "evidence_ref": "approved:guide2219",
             "steps": [
                 {"source_step_id": "A", "title": "Étape A", "evidence_ref": "approved:A",
                  "actions": [
                      {"action_id": "talk", "kind": "talk", "npc": "PNJ A",
                       "text": "Parler au PNJ A", "dialogue_choice": "B"},
                      {"action_id": "get", "kind": "item", "text": "Prendre la ressource",
                       "items": [{"name": "Ressource", "quantity": 10}]},
                  ]},
                 {"source_step_id": "B", "title": "Étape B",
                  "actions": [{"action_id": "move", "kind": "travel",
                               "text": "Se déplacer", "coordinates": [13, 26]}]},
             ]},
            {"guide_id": 2220, "title": "Route beta",
             "steps": [{"source_step_id": "one", "title": "Départ",
                        "actions": [{"action_id": "fight", "kind": "combat",
                                     "text": "Combattre le monstre",
                                     "monsters": [{"name": "Monstre", "quantity": 3}]}]}]},
        ],
    }


def imported(source: dict) -> dict:
    result = copy.deepcopy(source)
    result.pop("rights_verified")
    result.pop("reference_verified")
    result.pop("complete")
    for guide in result["guides"]:
        guide.pop("evidence_ref", None)
        for step in guide["steps"]:
            step.pop("evidence_ref", None)
    return result


class TestGuideConformity(unittest.TestCase):
    def setUp(self) -> None:
        self.reference = reference()
        self.atlas = imported(self.reference)

    def _codes(self, actual: dict) -> list[str]:
        return [x["issue_code"] for x in compare(self.reference, actual)["issues"]]

    def test_unknown_authored_step_or_action_keys_never_launder_into_parity(self):
        for scope, field, value, wanted in (
            ("action", "make_unexpected_decision", "choose route B",
             ".actions[0].make_unexpected_decision"),
            ("action", "custom_reward", [{"item": "fictitious"}],
             ".actions[0].custom_reward"),
            ("step", "hidden_branch_directive", {"step": "future"},
             ".steps[0].hidden_branch_directive"),
            ("step", "unmapped_puzzle", "press third lever",
             ".steps[0].unmapped_puzzle"),
        ):
            with self.subTest(scope=scope, field=field):
                source = reference()
                if scope == "action":
                    source["guides"][0]["steps"][0]["actions"][0][field] = value
                else:
                    source["guides"][0]["steps"][0][field] = value
                report = compare(source, imported(source))
                self.assertEqual(report["status"], "PARITY_CHECK_BLOCKED")
                self.assertFalse(report["certified"])
                self.assertTrue(any(
                    issue["issue_code"] == "UNVERIFIABLE"
                    and issue["field_path"].endswith(wanted)
                    and issue["actual"] == value
                    for issue in report["issues"]
                ))
        source = reference()
        action = source["guides"][0]["steps"][0]["actions"][0]
        action["metadata"] = {"capture": "fictitious provenance"}
        action["source_revision"] = "fixture-rev"
        action["evidence_ref"] = "approved:action"
        self.assertEqual(
            compare(source, imported(source))["status"],
            "PARITY_CHECK_PASS",
        )

    def test_identical_unrenderable_action_branches_and_media_never_pass_parity(self):
        unrenderable = {
            "dialogue_options": ["Accepter", "Refuser"],
            "choices": ["B"],
            "branches": [{"condition": "level", "next": "later"}],
            "alternative_routes": ["other"],
            "subactions": [{"action_id": "hidden"}],
            "interactions": [{"kind": "choice"}],
            "achievement_ids": [123],
            "success_ids": [456],
            "media": [{"url": "https://example.invalid/guide.png"}],
            "images": ["guide.png"],
            "attachments": ["captured.png"],
            "links": ["https://example.invalid/action"],
            "commands": ["/travel 4,8"],
        }
        for field, content in unrenderable.items():
            with self.subTest(field=field):
                source = reference()
                source["guides"][0]["steps"][0]["actions"][0][field] = content
                actual = imported(source)
                report = compare(source, actual)
                self.assertEqual(report["status"], "PARITY_CHECK_BLOCKED")
                self.assertFalse(report["certified"])
                expected_path = f".actions[0].{field}"
                matches = [
                    issue for issue in report["issues"]
                    if issue["issue_code"] == "UNVERIFIABLE"
                    and issue["field_path"].endswith(expected_path)
                ]
                self.assertTrue(matches, f"missing independent witness for {field}")
                self.assertTrue(any(issue["actual"] == content for issue in matches))
        # A source provenance URL is a reference, not a second gameplay action.
        source = reference()
        source["guides"][0]["steps"][0]["actions"][0]["source_url"] = (
            "https://example.invalid/provenance"
        )
        self.assertEqual(
            compare(source, imported(source))["status"], "PARITY_CHECK_PASS"
        )

    def test_identical_hidden_per_guide_validation_rules_never_pass_parity(self):
        cases = {
            "conditions": [{"alignment": "bonta"}],
            "validation": {"quest": "example"},
            "validation_rule": {"npc": "reply-b"},
            "completion_rule": {"combat": "boss"},
            "required_level": 200,
            "required_class": "feca",
            "required_alignment": "bonta",
            "required_order": "ordre_2",
            "prerequisites": [{"quest_id": 123}],
            "objectives": [{"monster": "Fictitious"}],
            "dungeon_successes": ["Premier", "Nomade"],
            "challenges": ["Premier"],
        }
        for field, value in cases.items():
            with self.subTest(field=field):
                source = reference()
                source["guides"][0]["steps"][0]["actions"][0][field] = value
                report = compare(source, imported(source))
                self.assertEqual(report["status"], "PARITY_CHECK_BLOCKED")
                self.assertFalse(report["certified"])
                self.assertTrue(any(
                    entry["issue_code"] == "UNVERIFIABLE"
                    and entry["field_path"].endswith(f".actions[0].{field}")
                    for entry in report["issues"]
                ))

    def test_identical_nested_item_or_monster_semantics_never_pass_parity(self):
        for action_index, field, content in (
            (1, "location", [-5, 2]),
            (1, "consume", True),
            (1, "craft_recipe", {"materials": ["fictitious"]}),
            (1, "buy", True),
            (1, "drop", {"chance": 0.5}),
            (1, "links", ["https://example.invalid"]),
            (1, "actions", [{"kind": "talk"}]),
            (0, "choices", ["A"]),
        ):
            with self.subTest(action_index=action_index, field=field):
                source = reference()
                if action_index == 0:
                    source["guides"][0]["steps"][0]["actions"][0]["monsters"] = [
                        {"name": "Monstre fictif", "quantity": 1, field: content}
                    ]
                    target_collection = "monsters"
                else:
                    source["guides"][0]["steps"][0]["actions"][1]["items"][0][field] = content
                    target_collection = "items"
                report = compare(source, imported(source))
                self.assertEqual(report["status"], "PARITY_CHECK_BLOCKED")
                self.assertTrue(any(
                    entry["issue_code"] == "UNVERIFIABLE"
                    and entry["field_path"].endswith(
                        f".actions[{action_index}].{target_collection}[0].{field}"
                    )
                    for entry in report["issues"]
                ))
        source = reference()
        source["guides"][0]["steps"][0]["actions"][1]["items"][0]["links"] = []
        self.assertEqual(compare(source, imported(source))["status"],
                         "PARITY_CHECK_PASS")

    def test_empty_nested_details_cannot_hide_invalid_item_ids_or_paths(self):
        for invalid_id in (True, 0, -1, "44"):
            with self.subTest(invalid_id=invalid_id):
                source = reference()
                items = source["guides"][0]["steps"][0]["actions"][1]["items"]
                items[0].update({"item_id": invalid_id, "links": []})
                items.append({"name": "Autre ressource", "quantity": 1,
                              "item_id": invalid_id})
                report = compare(source, imported(source))
                self.assertEqual(report["status"], "PARITY_CHECK_BLOCKED")
                for index in (0, 1):
                    self.assertTrue(any(
                        issue["issue_code"] == "UNVERIFIABLE"
                        and issue["field_path"].endswith(
                            f".actions[1].items[{index}].item_id"
                        )
                        for issue in report["issues"]
                    ))
        source = reference()
        source["guides"][0]["steps"][0]["actions"][1]["items"][0].update(
            {"item_id": 44, "links": []}
        )
        self.assertEqual(compare(source, imported(source))["status"],
                         "PARITY_CHECK_PASS")

    def test_authored_panel_indexes_are_checked_without_losing_source(self):
        source = reference()
        step = source["guides"][0]["steps"][0]
        texts = ["Prévoyez 2 000 kamas.", "Quête requise.",
                 "Prévoyez trois personnages, placez-les sur les dalles.",
                 "Vous recevrez 50 kamas.", "Continuez."]
        step["actions"] = [{
            "action_id": "page", "kind": "quest", "text": texts[0],
            "rich_blocks": [{"type": "paragraph", "runs": [{"text": text}]}
                            for text in texts],
        }]
        step.update({
            "prerequisites": [{"quest_id": 44}, {"party_size": 3}],
            "preparation_block_indexes": [0],
            "prerequisite_block_indexes": [1],
            "prerequisite_inline_leads": [
                {"block_index": 2, "prefix": "Prévoyez trois personnages, "}
            ],
            "reward_block_indexes": [3],
        })
        self.assertEqual(compare(source, imported(source))["status"], "PARITY_CHECK_PASS")
        for field, invalid in (
            ("preparation_block_indexes", [0, 0]),
            ("preparation_block_indexes", [True]),
            ("preparation_block_indexes", [1]),
            ("preparation_block_indexes", [99]),
            ("reward_block_indexes", [4]),
            ("reward_block_indexes", [0]),
            ("prerequisite_block_indexes", [99]),
            ("prerequisite_inline_leads", [{"block_index": 2, "prefix": "Inventé"}]),
            ("prerequisite_inline_leads", [{"block_index": 0, "prefix": "Prévoyez "}]),
            ("prerequisites", []),
        ):
            with self.subTest(field=field, invalid=invalid):
                bad = copy.deepcopy(source)
                bad["guides"][0]["steps"][0][field] = invalid
                result = compare(bad, imported(bad))
                self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
                self.assertTrue(any(
                    issue["field_path"].endswith(f".steps[0].{field}")
                    and issue["issue_code"] == "UNVERIFIABLE"
                    for issue in result["issues"]
                ))

    def test_identical_unrenderable_step_branches_or_media_never_pass_parity(self):
        for field, content in (
            ("branches", [{"target": "hidden"}]),
            ("choices", ["A", "B"]),
            ("alternative_routes", ["pathB"]),
            ("media", [{"src": "portrait.png"}]),
            ("links", ["https://example.invalid/hidden"]),
        ):
            with self.subTest(field=field):
                source = reference()
                source["guides"][0]["steps"][0][field] = content
                report = compare(source, imported(source))
                self.assertEqual(report["status"], "PARITY_CHECK_BLOCKED")
                self.assertFalse(report["certified"])
                self.assertTrue(any(
                    issue["issue_code"] == "UNVERIFIABLE"
                    and issue["field_path"].endswith(f".steps[0].{field}")
                    for issue in report["issues"]
                ))
        source = reference()
        source["guides"][0]["steps"][0]["media"] = []
        self.assertEqual(
            compare(source, imported(source))["status"], "PARITY_CHECK_PASS"
        )

    def test_library_matching_nonfinite_metadata_is_never_parity(self) -> None:
        for invalid in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=repr(invalid)):
                original = reference()
                actual = imported(original)
                original["guides"][0]["extra"] = {"priority": invalid}
                actual["guides"][0]["extra"] = {"priority": invalid}
                with self.assertRaisesRegex(ValueError, "Out of range float"):
                    compare(original, actual)

    def test_exact_match_does_not_claim_gameplay_certificate(self) -> None:
        result = compare(self.reference, self.atlas)
        self.assertEqual(result["status"], "PARITY_CHECK_PASS")
        self.assertEqual(result["issue_count"], 0)
        self.assertFalse(result["certified"])
        self.assertEqual(result["coverage"]["reference_guides"], 2)
        self.assertEqual(result["coverage"]["reference_steps"], 3)
        self.assertEqual(result["coverage"]["reference_actions"], 4)

    def test_missing_guide(self) -> None:
        self.atlas["guides"].pop()
        result = compare(self.reference, self.atlas)
        self.assertIn("MISSING_GUIDE", self._codes(self.atlas))
        self.assertTrue(any("guides[2220]" in issue["field_path"] for issue in result["issues"]))
        self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")

    def test_missing_whole_guide_enumerates_its_steps_and_actions(self) -> None:
        self.atlas["guides"].pop()
        report = compare(self.reference, self.atlas)
        paths = {(entry["issue_code"], entry["field_path"]) for entry in report["issues"]}
        self.assertIn(("MISSING_GUIDE", ".guides[2220]"), paths)
        self.assertIn(("MISSING_STEP", ".guides[2220].steps[one]"), paths)
        self.assertIn(("MISSING_ACTION", ".guides[2220].steps[one].actions[fight]"), paths)
        action = next(entry for entry in report["issues"]
                      if entry["issue_code"] == "MISSING_ACTION")
        self.assertEqual(action["guide_id"], "2220")
        self.assertEqual(action["source_step_id"], "one")
        self.assertEqual(action["action_id"], "fight")
        self.assertEqual(action["expected"]["monsters"][0]["quantity"], 3)
        self.assertEqual(report["status"], "PARITY_CHECK_BLOCKED")

    def test_missing_whole_step_enumerates_its_actions(self) -> None:
        self.atlas["guides"][0]["steps"].pop()
        report = compare(self.reference, self.atlas)
        codes = [entry["issue_code"] for entry in report["issues"]]
        self.assertIn("MISSING_STEP", codes)
        self.assertIn("MISSING_ACTION", codes)
        self.assertTrue(any(
            entry["source_step_id"] == "B" and entry["action_id"] == "move"
            for entry in report["issues"] if entry["issue_code"] == "MISSING_ACTION"
        ))

    def test_extra_whole_step_enumerates_its_actions(self) -> None:
        self.atlas["guides"][0]["steps"].append({
            "source_step_id": "invented", "title": "Fictitious step",
            "actions": [{"action_id": "invented_action", "kind": "talk", "npc": "Fiction"}],
        })
        report = compare(self.reference, self.atlas)
        paths = {(entry["issue_code"], entry["field_path"]) for entry in report["issues"]}
        self.assertIn(("EXTRA_STEP", ".guides[2219].steps[invented]"), paths)
        self.assertIn(("EXTRA_ACTION",
                       ".guides[2219].steps[invented].actions[invented_action]"), paths)
        self.assertFalse(report["certified"])

    def test_missing_step_and_action(self) -> None:
        self.atlas["guides"][0]["steps"].pop()
        self.atlas["guides"][0]["steps"][0]["actions"].pop(0)
        result = compare(self.reference, self.atlas)
        self.assertGreaterEqual(result["issue_count"], 2)
        self.assertIn("MISSING_STEP", self._codes(self.atlas))
        self.assertIn("MISSING_ACTION", self._codes(self.atlas))
        self.assertTrue(any("steps[B]" in x["field_path"] for x in result["issues"]))
        self.assertTrue(any("actions[talk]" in x["field_path"] for x in result["issues"]))

    def test_matching_duplicate_quest_ids_cannot_claim_parity(self) -> None:
        source = reference()
        atlas = imported(source)
        for export in (source, atlas):
            export["guides"][0]["steps"][0]["quest_ids"] = [111, 111]
        result = compare(source, atlas)
        self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
        self.assertIn("UNVERIFIABLE", result["issue_codes"])
        self.assertTrue(any(
            issue["field_path"].endswith(".quest_ids[1]")
            for issue in result["issues"]
        ))
        for export in (source, atlas):
            export["guides"][0]["steps"][0]["quest_ids"] = [111, 222]
        self.assertEqual(compare(source, atlas)["status"], "PARITY_CHECK_PASS")

    def test_exact_action_quest_attribution_is_parity_only_when_valid(self) -> None:
        for invalid in ([999], [True], [0], [-1], [123, 123], "123", None):
            source = reference()
            source["guides"][0]["steps"][0]["quest_ids"] = [123]
            source["guides"][0]["steps"][0]["actions"][0]["quest_ids"] = invalid
            with self.subTest(invalid=invalid):
                report = compare(source, imported(source))
                self.assertEqual(report["status"], "PARITY_CHECK_BLOCKED")
                self.assertTrue(any(
                    item["issue_code"] == "UNVERIFIABLE"
                    and ".actions[0].quest_ids" in item["field_path"]
                    for item in report["issues"]
                ))
        source = reference()
        source["guides"][0]["steps"][0]["quest_ids"] = [123, 456]
        source["guides"][0]["steps"][0]["actions"][0]["quest_ids"] = [456]
        source["guides"][0]["steps"][0]["actions"][1]["quest_ids"] = []
        result = compare(source, imported(source))
        self.assertEqual(result["status"], "PARITY_CHECK_PASS")
        self.assertFalse(result["certified"])

    def test_identical_hidden_preparation_semantics_never_pass_independent_parity(self):
        preparation = {
            "action_id": "prep", "kind": "prepare",
            "text": "Préparer le matériel fictif",
            "items": [{"name": "Ressource fictive", "quantity": 2}],
        }
        hidden = {
            "npc": "Personnage fictif",
            "dialogue_choice": "Choisir B",
            "monsters": [{"name": "Monstre fictif", "quantity": 2}],
            "coordinates": [4, 8],
        }
        for field, value in hidden.items():
            with self.subTest(field=field):
                doc = reference()
                doc["guides"][0]["steps"][0]["actions"].insert(0, {
                    **preparation, field: copy.deepcopy(value),
                })
                result = compare(doc, imported(doc))
                self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
                self.assertFalse(result["certified"])
                self.assertTrue(any(
                    issue["issue_code"] == "UNVERIFIABLE"
                    and issue["field_path"].endswith(f".actions[0].{field}")
                    for issue in result["issues"]
                ))
        doc = reference()
        doc["guides"][0]["steps"][0]["actions"].insert(0, {
            **preparation, "monsters": [],
        })
        result = compare(doc, imported(doc))
        self.assertEqual(result["status"], "PARITY_CHECK_PASS")
        self.assertFalse(result["certified"])

    def test_preparation_quest_shortcut_is_unverifiable_even_if_both_exports_match(self):
        source = reference()
        step = source["guides"][0]["steps"][0]
        step["quest_ids"] = [123]
        action = step["actions"][0]
        action["kind"] = "prepare"
        action["section"] = "prepare"
        action["items"] = [{"name": "Ressource fictive", "quantity": 2}]
        # A legitimate preparation is item-only, not a retyped NPC talk
        # with invisible dialogue left attached.
        action.pop("npc", None)
        action.pop("dialogue_choice", None)
        action["quest_ids"] = [123]
        result = compare(source, imported(source))
        self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
        self.assertTrue(any(
            row["issue_code"] == "UNVERIFIABLE"
            and row["field_path"].endswith(".actions[0].quest_ids")
            for row in result["issues"]
        ))
        action["quest_ids"] = []
        self.assertEqual(compare(source, imported(source))["status"], "PARITY_CHECK_PASS")

    def test_matching_invalid_item_ids_never_pass_conformity(self) -> None:
        for item_id in (True, -1, 0, "123", "unknown", 1.5):
            original = reference()
            atlas = imported(original)
            for document in (original, atlas):
                document["guides"][0]["steps"][0]["actions"][1]["items"][0][
                    "item_id"
                ] = item_id
            with self.subTest(item_id=item_id):
                result = compare(original, atlas)
                self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
                self.assertTrue(any(
                    entry["issue_code"] == "UNVERIFIABLE"
                    and entry["field_path"].endswith(".items[0].item_id")
                    for entry in result["issues"]
                ))
        original = reference()
        atlas = imported(original)
        for document in (original, atlas):
            document["guides"][0]["steps"][0]["actions"][1]["items"][0][
                "item_id"
            ] = 123
        self.assertEqual(compare(original, atlas)["status"], "PARITY_CHECK_PASS")

    def test_malformed_resource_semantics_block_identical_exports(self):
        for field, invalid in (
            ("item_type", None), ("item_type", "weapon"),
            ("quantity_scope", "ambiguous"), ("quantity_scope", []),
            ("consumption", "unproven_reuse"), ("consumption", {}),
        ):
            with self.subTest(field=field, invalid=invalid):
                source = reference()
                source["guides"][0]["steps"][0]["actions"][1]["items"][0][field] = invalid
                report = compare(source, imported(source))
                self.assertEqual(report["status"], "PARITY_CHECK_BLOCKED")
                self.assertTrue(any(
                    issue["field_path"].endswith(f".items[0].{field}")
                    and issue["issue_code"] == "UNVERIFIABLE"
                    for issue in report["issues"]
                ))
        source = reference()
        source["guides"][0]["steps"][0]["actions"][1]["items"][0].update(
            {"item_type": "equipment", "quantity_scope": "party_shared",
             "consumption": "reusable"}
        )
        self.assertEqual(compare(source, imported(source))["status"], "PARITY_CHECK_PASS")

    def test_bestiary_ids_require_valid_exclusive_identity(self):
        for fields, expected in (
            ({"monster_id": 12}, "PARITY_CHECK_PASS"),
            ({"boss_id": 12}, "PARITY_CHECK_PASS"),
            ({"boss_id": "12"}, "PARITY_CHECK_BLOCKED"),
            ({"monster_id": True}, "PARITY_CHECK_BLOCKED"),
            ({"monster_id": 0}, "PARITY_CHECK_BLOCKED"),
            ({"monster_id": 12, "boss_id": 13}, "PARITY_CHECK_BLOCKED"),
        ):
            with self.subTest(fields=fields):
                source = reference()
                source["guides"][1]["steps"][0]["actions"][0]["monsters"][0].update(fields)
                report = compare(source, imported(source))
                self.assertEqual(report["status"], expected)

    def test_unhashable_action_kind_is_reported_instead_of_crashing(self):
        for invalid in ([], {}, ["travel"], {"kind": "talk"}):
            with self.subTest(invalid=invalid):
                source = reference()
                source["guides"][0]["steps"][0]["actions"][0]["kind"] = invalid
                report = compare(source, imported(source))
                self.assertEqual(report["status"], "PARITY_CHECK_BLOCKED")
                self.assertTrue(any(
                    issue["field_path"].endswith(".actions[0].kind")
                    and issue["actual"] == invalid
                    for issue in report["issues"]
                ))

    def test_wrong_quantity_with_precise_expected_actual(self) -> None:
        self.atlas["guides"][0]["steps"][0]["actions"][1]["items"][0]["quantity"] = 8
        result = compare(self.reference, self.atlas)
        wrong = [x for x in result["issues"] if x["issue_code"] == "VALUE_MISMATCH"]
        self.assertEqual(len(wrong), 1)
        self.assertEqual(wrong[0]["expected"], 10)
        self.assertEqual(wrong[0]["actual"], 8)
        self.assertEqual(wrong[0]["guide_id"], "2219")
        self.assertEqual(wrong[0]["source_step_id"], "A")
        self.assertEqual(wrong[0]["action_id"], "get")
        self.assertEqual(wrong[0]["source_evidence_ref"], "approved:A")

    def test_wrong_coordinates_and_order(self) -> None:
        steps = self.atlas["guides"][0]["steps"]
        steps[1]["actions"][0]["coordinates"] = [1, 2]
        steps.reverse()
        result = compare(self.reference, self.atlas)
        self.assertIn("ORDER_CHANGED", self._codes(self.atlas))
        self.assertTrue(any("coordinates" in x["field_path"] for x in result["issues"]))

    def test_duplicates_and_extra_actions_block(self) -> None:
        steps = self.atlas["guides"][0]["steps"]
        steps.append(copy.deepcopy(steps[1]))
        steps[0]["actions"].append({"action_id": "fake", "kind": "invented"})
        self.assertIn("DUPLICATE", self._codes(self.atlas))
        self.assertIn("EXTRA_ACTION", self._codes(self.atlas))

    def test_atlas_explicit_false_provenance_cannot_pass_parity(self) -> None:
        # Historical Atlas exports legitimately omit these input-only flags.
        self.assertEqual(compare(self.reference, self.atlas)["status"], "PARITY_CHECK_PASS")
        for field in ("complete", "rights_verified", "reference_verified"):
            for false_value in (False, None, 0, "false"):
                atlas = copy.deepcopy(self.atlas)
                atlas[field] = false_value
                with self.subTest(field=field, value=false_value):
                    result = compare(self.reference, atlas)
                    self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
                    self.assertTrue(any(
                        row["issue_code"] == "UNVERIFIABLE"
                        and row["field_path"] == f"atlas.{field}"
                        for row in result["issues"]
                    ))
                    self.assertFalse(result["certified"])

    def test_mismatched_preparation_kind_and_section_block_identical_exports(self) -> None:
        for kind, section in (
            ("talk", "prepare"), ("combat", "prepare"),
            ("travel", "prepare"), ("prepare", "now"),
        ):
            source = reference()
            atlas = imported(source)
            for doc in (source, atlas):
                action = doc["guides"][0]["steps"][0]["actions"][0]
                action["kind"], action["section"] = kind, section
                action["items"] = [{"name": "Fictitious item", "quantity": 1}]
                if kind == "combat":
                    action["monsters"] = [{"name": "Fictitious monster", "quantity": 1}]
                if kind == "travel":
                    action["coordinates"] = [1, 2]
            with self.subTest(kind=kind, section=section):
                result = compare(source, atlas)
                self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
                self.assertTrue(any(
                    issue["issue_code"] == "UNVERIFIABLE"
                    and issue["field_path"].endswith(".section")
                    for issue in result["issues"]
                ))

    def test_identical_invalid_quest_names_and_hard_gates_block_parity(self) -> None:
        for field, invalid in (
            ("quest_names", [None]), ("quest_names", [7]),
            ("quest_names", ["  "]), ("prerequisites", [None]),
            ("prerequisites", ["unstructured"]), ("prerequisites", [{}]),
        ):
            source = reference()
            atlas = imported(source)
            source["guides"][0]["steps"][0][field] = invalid
            atlas["guides"][0]["steps"][0][field] = invalid
            with self.subTest(field=field, invalid=invalid):
                result = compare(source, atlas)
                self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
                self.assertTrue(any(
                    issue["issue_code"] == "UNVERIFIABLE"
                    and f".{field}[0]" in issue["field_path"]
                    for issue in result["issues"]
                ))
        source = reference()
        atlas = imported(source)
        for doc in (source, atlas):
            doc["guides"][0]["steps"][0]["quest_names"] = ["Fictitious quest"]
            doc["guides"][0]["steps"][0]["prerequisites"] = [
                {"unrecognized_future_requirement": True},
            ]
        self.assertEqual(compare(source, atlas)["status"], "PARITY_CHECK_PASS")

    def test_invalid_typed_prerequisites_cannot_pass_identical_exports(self):
        for gate in (
            {"quest_id": True}, {"quest_id": "44"}, {"achievement_id": 0},
            {"profession_id": 44},
            {"profession_id": True, "profession_name": "Métier", "level": 20},
            {"profession_id": 44, "profession_name": " ", "level": 20},
            {"profession_id": 44, "profession_name": "Métier", "level": 201},
        ):
            with self.subTest(gate=gate):
                source = reference()
                source["guides"][0]["steps"][0]["prerequisites"] = [gate]
                result = compare(source, imported(source))
                self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
                self.assertTrue(any(
                    ".prerequisites[0]" in issue["field_path"]
                    and issue["issue_code"] == "UNVERIFIABLE"
                    for issue in result["issues"]
                ))
        source = reference()
        source["guides"][0]["steps"][0]["prerequisites"] = [
            {"quest_id": 44}, {"achievement_id": 21},
            {"profession_id": 12, "profession_name": "Métier", "level": 20},
        ]
        self.assertEqual(compare(source, imported(source))["status"], "PARITY_CHECK_PASS")

    def test_matching_preparation_without_structured_items_is_not_parity(self) -> None:
        # Other action kinds may carry an explicit prepare section; the
        # canonical adapter still requires items in that section.
        for bad_items in (None, [], "ressource"):
            original = reference()
            atlas = imported(original)
            for document in (original, atlas):
                action = document["guides"][0]["steps"][0]["actions"][0]
                action["section"] = "prepare"
                if bad_items is not None:
                    action["items"] = bad_items
            with self.subTest(items=bad_items):
                result = compare(original, atlas)
                self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
                self.assertTrue(any(
                    row["issue_code"] == "UNVERIFIABLE"
                    and row["field_path"].endswith(".actions[0].items")
                    for row in result["issues"]
                ))

    def test_preparation_with_items_remains_valid_for_explicit_section(self) -> None:
        original = reference()
        atlas = imported(original)
        for document in (original, atlas):
            action = document["guides"][0]["steps"][0]["actions"][0]
            action["kind"] = "prepare"
            action["section"] = "prepare"
            action["items"] = [{"name": "Objet fictif", "quantity": 1}]
            action.pop("npc", None)
            action.pop("dialogue_choice", None)
        result = compare(original, atlas)
        self.assertEqual(result["status"], "PARITY_CHECK_PASS")
        self.assertEqual(result["issue_count"], 0)

    def test_reference_without_provenance_never_passes(self) -> None:
        self.reference["rights_verified"] = False
        result = compare(self.reference, self.atlas)
        self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
        self.assertIn("UNVERIFIABLE", self._codes(self.atlas))

    def test_reference_incomplete_never_passes(self) -> None:
        self.reference["complete"] = False
        self.assertIn("UNVERIFIABLE", self._codes(self.atlas))

    def test_matching_empty_steps_and_actions_can_never_pass(self) -> None:
        for field in ("steps", "actions"):
            with self.subTest(missing_collection=field):
                source = reference()
                atlas = imported(source)
                if field == "steps":
                    source["guides"][0]["steps"] = []
                    atlas["guides"][0]["steps"] = []
                else:
                    source["guides"][0]["steps"][0]["actions"] = []
                    atlas["guides"][0]["steps"][0]["actions"] = []
                report = compare(source, atlas)
                self.assertEqual(report["status"], "PARITY_CHECK_BLOCKED")
                self.assertIn("UNVERIFIABLE", report["issue_codes"])

    def test_inventory_counts_missing_guide_contents(self) -> None:
        self.atlas["guides"].pop()
        report = compare(self.reference, self.atlas)
        self.assertEqual(report["coverage"]["reference_full_guides"], 2)
        self.assertEqual(report["coverage"]["atlas_full_guides"], 1)
        self.assertEqual(report["coverage"]["reference_full_steps"], 3)
        self.assertEqual(report["coverage"]["atlas_full_steps"], 2)
        self.assertEqual(report["coverage"]["reference_full_actions"], 4)
        self.assertEqual(report["coverage"]["atlas_full_actions"], 3)
        self.assertIn("MISSING_GUIDE", report["issue_codes"])

    def test_matching_invalid_action_kind_is_not_validated(self) -> None:
        source = reference()
        atlas = imported(source)
        source["guides"][0]["steps"][0]["actions"][0].pop("kind")
        atlas["guides"][0]["steps"][0]["actions"][0].pop("kind")
        report = compare(source, atlas)
        self.assertEqual(report["status"], "PARITY_CHECK_BLOCKED")
        self.assertIn("UNVERIFIABLE", report["issue_codes"])

    def test_wrong_type_never_passes(self) -> None:
        self.atlas["guides"][0]["steps"][0]["actions"][1]["items"][0]["quantity"] = "10"
        self.assertIn("TYPE_MISMATCH", self._codes(self.atlas))

    def test_extra_guide_is_reported(self) -> None:
        self.atlas["guides"].append({"guide_id": 9999, "title": "Invented", "steps": []})
        self.assertTrue(any("guides[9999]" in x["field_path"]
                            for x in compare(self.reference, self.atlas)["issues"]))

    def test_before_after_reports_resolved_and_new(self) -> None:
        old = copy.deepcopy(self.atlas)
        old["guides"][0]["steps"][0]["actions"][1]["items"][0]["quantity"] = 8
        new = copy.deepcopy(self.atlas)
        new["guides"][0]["steps"][1]["actions"][0]["coordinates"] = [0, 0]
        delta = before_after(self.reference, old, new)
        self.assertEqual(len(delta["resolved"]), 1)
        self.assertEqual(
            sorted(issue["field_path"] for issue in delta["introduced"]),
            [
                ".guides[2219].steps[B].actions[move].coordinates[0]",
                ".guides[2219].steps[B].actions[move].coordinates[1]",
            ],
        )
        self.assertEqual(len(delta["persistent"]), 0)
        self.assertEqual(delta["status"], "PARITY_CHECK_BLOCKED")
        self.assertFalse(delta["certified"])

    def test_persistent_mismatch_preserves_both_old_and_new_values(self) -> None:
        old = copy.deepcopy(self.atlas)
        new = copy.deepcopy(self.atlas)
        old["guides"][0]["steps"][0]["actions"][1]["items"][0]["quantity"] = 8
        new["guides"][0]["steps"][0]["actions"][1]["items"][0]["quantity"] = 9
        delta = before_after(self.reference, old, new)
        self.assertEqual(len(delta["persistent"]), 1)
        entry = delta["persistent"][0]
        self.assertTrue(entry["changed"])
        self.assertEqual(entry["before"]["expected"], 10)
        self.assertEqual(entry["before"]["actual"], 8)
        self.assertEqual(entry["after"]["actual"], 9)
        self.assertEqual(len(delta["introduced"]), 0)
        self.assertEqual(len(delta["resolved"]), 0)

    def test_before_after_preserves_two_independent_errors_same_field(self) -> None:
        old = imported(reference())
        new = imported(reference())
        # A coordinate value with the wrong shape is independently
        # unrenderable AND leaves this travel action without a position.
        old["guides"][0]["steps"][1]["actions"][0]["coordinates"] = "invalid"
        prior = compare(reference(), old)
        overlapping = [
            issue for issue in prior["issues"]
            if issue["issue_code"] == "UNVERIFIABLE"
            and issue["field_path"].endswith(".actions[0].coordinates")
        ]
        self.assertEqual(len(overlapping), 2)
        delta = before_after(reference(), old, new)
        resolved = [
            issue for issue in delta["resolved"]
            if issue["issue_code"] == "UNVERIFIABLE"
            and issue["field_path"].endswith(".actions[0].coordinates")
        ]
        self.assertEqual(len(resolved), 2)
        self.assertEqual(len(delta["resolved"]), prior["issue_count"])
        self.assertEqual(delta["persistent"], [])
        self.assertEqual(delta["introduced"], [])
        self.assertEqual(delta["status"], "PARITY_CHECK_PASS")

    def test_before_after_balances_duplicate_issue_multiplicity(self) -> None:
        before = imported(reference())
        after = imported(reference())
        before["guides"][0]["steps"][1]["actions"][0]["coordinates"] = "invalid"
        after["guides"][0]["steps"][1]["actions"][0]["coordinates"] = None
        prior = compare(reference(), before)
        current = compare(reference(), after)
        delta = before_after(reference(), before, after)
        self.assertEqual(
            len(delta["resolved"]) + len(delta["persistent"]),
            prior["issue_count"],
        )
        self.assertEqual(
            len(delta["introduced"]) + len(delta["persistent"]),
            current["issue_count"],
        )

    def test_before_after_persists_correct_semantic_reason_after_partial_fix(self) -> None:
        before = imported(reference())
        after = imported(reference())
        before["guides"][0]["steps"][1]["actions"][0]["coordinates"] = "invalid"
        after["guides"][0]["steps"][1]["actions"][0]["coordinates"] = None
        delta = before_after(reference(), before, after)
        wrong_shape = "[integer x, integer y] in verified bounds"
        missing_position = "verified travel position"
        self.assertEqual(
            sum(issue["expected"] == wrong_shape for issue in delta["resolved"]),
            1,
        )
        self.assertEqual(
            sum(issue["expected"] == missing_position for issue in delta["resolved"]),
            0,
        )
        persistent = [
            change for change in delta["persistent"]
            if change["before"]["issue_code"] == "UNVERIFIABLE"
            and change["before"]["field_path"].endswith(".actions[0].coordinates")
        ]
        self.assertEqual(len(persistent), 1)
        self.assertEqual(persistent[0]["before"]["expected"], missing_position)
        self.assertEqual(persistent[0]["after"]["expected"], missing_position)
        self.assertTrue(persistent[0]["changed"])
        self.assertEqual(persistent[0]["before"]["actual"], "invalid")
        self.assertIsNone(persistent[0]["after"]["actual"])

    def test_before_after_same_reason_with_new_wrong_value_remains_persistent(self) -> None:
        before = imported(reference())
        after = imported(reference())
        before["guides"][0]["steps"][1]["actions"][0]["coordinates"] = "invalid"
        after["guides"][0]["steps"][1]["actions"][0]["coordinates"] = [1]
        delta = before_after(reference(), before, after)
        positions = [
            change for change in delta["persistent"]
            if change["before"]["issue_code"] == "UNVERIFIABLE"
            and change["before"]["field_path"].endswith(".actions[0].coordinates")
        ]
        self.assertEqual(len(positions), 2)
        self.assertEqual(
            {x["before"]["expected"] for x in positions},
            {
                "verified travel position",
                "[integer x, integer y] in verified bounds",
            },
        )
        self.assertTrue(all(x["changed"] for x in positions))
        # "invalid" -> [1] fixes the scalar/list TYPE_MISMATCH,
        # while both independent semantic coordinate failures persist.
        # The single-element list also introduces an explicit missing
        # coordinate[1], which must never disappear from the audit.
        self.assertEqual(
            [issue["issue_code"] for issue in delta["resolved"]],
            ["TYPE_MISMATCH"],
        )
        # Field-level comparison additionally detects the missing second
        # value, the first value mismatch and the changed list length.
        introduced = {
            (issue["issue_code"], issue["field_path"])
            for issue in delta["introduced"]
        }
        self.assertIn(
            ("MISSING_FIELD", ".guides[2219].steps[B].actions[move].coordinates[1]"),
            introduced,
        )
        self.assertIn(
            ("VALUE_MISMATCH", ".guides[2219].steps[B].actions[move].coordinates[0]"),
            introduced,
        )
        self.assertIn(
            ("VALUE_MISMATCH", ".guides[2219].steps[B].actions[move].coordinates.length"),
            introduced,
        )
        self.assertEqual(
            len(delta["resolved"]) + len(delta["persistent"]),
            compare(reference(), before)["issue_count"],
        )
        self.assertEqual(
            len(delta["introduced"]) + len(delta["persistent"]),
            compare(reference(), after)["issue_count"],
        )

    def test_long_values_are_not_truncated_in_machine_evidence(self) -> None:
        old = copy.deepcopy(self.atlas)
        original = "x" * 1000
        self.reference["guides"][0]["steps"][0]["title"] = original
        old["guides"][0]["steps"][0]["title"] = "wrong"
        result = compare(self.reference, old)
        issue = next(x for x in result["issues"] if x["field_path"].endswith(".title"))
        self.assertEqual(issue["expected"], original)
        self.assertEqual(issue["actual"], "wrong")

    def test_source_url_and_action_links_never_silently_disappear(self) -> None:
        self.reference["guides"][0]["steps"][0]["actions"][0]["source_url"] = (
            "https://example.invalid/verified/action"
        )
        result = compare(self.reference, self.atlas)
        self.assertIn("MISSING_FIELD", result["issue_codes"])
        self.assertTrue(any(
            x["field_path"].endswith(".source_url")
            and x["source_step_id"] == "A" and x["action_id"] == "talk"
            for x in result["issues"]
        ))

    def test_identical_invalid_declared_schema_version_never_passes(self) -> None:
        for bad in (True, None, "1", 2):
            with self.subTest(schema_version=bad):
                ref = copy.deepcopy(self.reference)
                atlas = copy.deepcopy(self.atlas)
                ref["schema_version"] = bad
                atlas["schema_version"] = bad
                result = compare(ref, atlas)
                self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
                self.assertIn("UNVERIFIABLE", result["issue_codes"])
                self.assertTrue(any(
                    issue["field_path"].endswith(".schema_version")
                    for issue in result["issues"]
                ))

    def test_root_metadata_and_schema_version_not_silently_ignored(self) -> None:
        self.reference["schema_version"] = 1
        self.atlas["schema_version"] = 2
        result = compare(self.reference, self.atlas)
        self.assertTrue(any(
            x["issue_code"] == "VALUE_MISMATCH"
            and x["field_path"].endswith("schema_version")
            for x in result["issues"]
        ))
        self.atlas["unexpected_root_field"] = "unverified"
        result = compare(self.reference, self.atlas)
        self.assertTrue(any(
            x["issue_code"] == "EXTRA_FIELD"
            and x["field_path"].endswith("unexpected_root_field")
            for x in result["issues"]
        ))

    def test_same_textual_id_with_wrong_type_never_passes(self) -> None:
        self.atlas["guides"][0]["steps"][0]["source_step_id"] = 123
        self.reference["guides"][0]["steps"][0]["source_step_id"] = "123"
        result = compare(self.reference, self.atlas)
        self.assertIn("TYPE_MISMATCH", result["issue_codes"])
        self.assertTrue(any(
            x["field_path"].endswith(".source_step_id")
            for x in result["issues"]
        ))

    def test_missing_entire_guides_key_expands_every_nested_loss(self) -> None:
        self.atlas.pop("guides")
        report = compare(self.reference, self.atlas)
        paths = {(issue["issue_code"], issue["field_path"])
                 for issue in report["issues"]}
        self.assertIn(("MISSING_FIELD", ".guides"), paths)
        self.assertIn(("MISSING_GUIDE", ".guides[2219]"), paths)
        self.assertIn(("MISSING_GUIDE", ".guides[2220]"), paths)
        self.assertIn(("MISSING_STEP", ".guides[2219].steps[A]"), paths)
        self.assertIn(("MISSING_ACTION",
                       ".guides[2219].steps[A].actions[talk]"), paths)
        self.assertEqual(report["coverage"]["reference_full_actions"], 4)
        self.assertEqual(report["coverage"]["atlas_full_actions"], 0)
        self.assertEqual(report["status"], "PARITY_CHECK_BLOCKED")

    def test_missing_entire_steps_key_expands_all_actions(self) -> None:
        self.atlas["guides"][0].pop("steps")
        report = compare(self.reference, self.atlas)
        codes = [issue["issue_code"] for issue in report["issues"]]
        self.assertIn("MISSING_FIELD", codes)
        self.assertIn("MISSING_STEP", codes)
        self.assertIn("MISSING_ACTION", codes)
        self.assertEqual(report["status"], "PARITY_CHECK_BLOCKED")

    def test_missing_entire_actions_key_expands_each_action(self) -> None:
        self.atlas["guides"][0]["steps"][0].pop("actions")
        report = compare(self.reference, self.atlas)
        action_ids = {issue["action_id"] for issue in report["issues"]
                      if issue["issue_code"] == "MISSING_ACTION"}
        self.assertEqual(action_ids, {"talk", "get"})
        self.assertEqual(report["status"], "PARITY_CHECK_BLOCKED")

    def test_extra_entire_actions_key_expands_each_action(self) -> None:
        self.reference["guides"][0]["steps"][0].pop("actions")
        report = compare(self.reference, self.atlas)
        self.assertEqual(
            {issue["action_id"] for issue in report["issues"]
             if issue["issue_code"] == "EXTRA_ACTION"},
            {"talk", "get"},
        )
        self.assertEqual(report["status"], "PARITY_CHECK_BLOCKED")

    def test_missing_collection_root_uses_bounded_exact_witness(self) -> None:
        import hashlib
        original = copy.deepcopy(self.reference["guides"])
        self.atlas.pop("guides")
        report = compare(self.reference, self.atlas)
        issue = next(x for x in report["issues"]
                     if x["issue_code"] == "MISSING_FIELD"
                     and x["field_path"] == ".guides")
        canonical = json.dumps(original, sort_keys=True, separators=(",", ":"),
                               ensure_ascii=False).encode("utf-8")
        self.assertEqual(issue["expected"], {
            "collection": "guides", "count": 2,
            "sha256": hashlib.sha256(canonical).hexdigest(),
        })
        self.assertEqual(len([
            x for x in report["issues"] if x["issue_code"] == "MISSING_ACTION"
        ]), 4)

    def test_extra_actions_collection_uses_exact_bounded_witness(self) -> None:
        self.reference["guides"][0]["steps"][0].pop("actions")
        report = compare(self.reference, self.atlas)
        issue = next(x for x in report["issues"]
                     if x["issue_code"] == "EXTRA_FIELD"
                     and x["field_path"].endswith(".actions"))
        self.assertEqual(issue["actual"]["collection"], "actions")
        self.assertEqual(issue["actual"]["count"], 2)
        self.assertEqual(len(issue["actual"]["sha256"]), 64)
        self.assertEqual(len([
            x for x in report["issues"] if x["issue_code"] == "EXTRA_ACTION"
        ]), 2)

    def test_invalid_ids_preserve_the_exact_source_value(self) -> None:
        for raw in ("../unexpected", "bad id", True, -1, None):
            with self.subTest(raw=raw):
                changed = imported(reference())
                changed["guides"][0]["steps"][0]["actions"][0]["action_id"] = raw
                report = compare(reference(), changed)
                error = next(x for x in report["issues"]
                             if x["issue_code"] == "UNVERIFIABLE"
                             and x["field_path"].endswith(".action_id"))
                self.assertEqual(error["actual"], raw)
                self.assertEqual(report["status"], "PARITY_CHECK_BLOCKED")

    def test_conflicting_duplicate_identity_reports_ambiguity(self) -> None:
        self.atlas["guides"][0]["steps"].append({
            "source_step_id": "A", "title": "Another conflicting step",
            "actions": [{"action_id": "other", "kind": "talk",
                         "text": "Different fictional action"}],
        })
        report = compare(self.reference, self.atlas)
        ambiguous = [issue for issue in report["issues"]
                     if issue["issue_code"] == "AMBIGUOUS"]
        self.assertEqual(len(ambiguous), 1)
        self.assertEqual(ambiguous[0]["expected"]["title"], "Étape A")
        self.assertEqual(ambiguous[0]["actual"]["title"],
                         "Another conflicting step")
        self.assertIn("DUPLICATE", report["issue_codes"])
        self.assertFalse(report["certified"])

    def test_conflicting_actions_with_same_title_expose_both_hashes(self) -> None:
        duplicate = copy.deepcopy(self.atlas["guides"][0]["steps"][0])
        duplicate["actions"][0]["text"] = "Autre texte fictif"
        self.atlas["guides"][0]["steps"].append(duplicate)
        report = compare(self.reference, self.atlas)
        ambiguous = next(x for x in report["issues"]
                         if x["issue_code"] == "AMBIGUOUS")
        before = ambiguous["expected"]
        after = ambiguous["actual"]
        self.assertEqual(before["title"], after["title"])
        self.assertEqual(before["actions"]["count"], 2)
        self.assertEqual(after["actions"]["count"], 2)
        self.assertNotEqual(before["actions"]["sha256"],
                            after["actions"]["sha256"])
        self.assertEqual(report["status"], "PARITY_CHECK_BLOCKED")

    def test_identical_duplicate_remains_duplicate_without_ambiguity(self) -> None:
        self.atlas["guides"][0]["steps"].append(
            copy.deepcopy(self.atlas["guides"][0]["steps"][0])
        )
        report = compare(self.reference, self.atlas)
        self.assertIn("DUPLICATE", report["issue_codes"])
        self.assertNotIn("AMBIGUOUS", report["issue_codes"])
        self.assertEqual(report["status"], "PARITY_CHECK_BLOCKED")

    def test_nested_metadata_named_like_route_collections_is_not_a_route(self) -> None:
        for document in (self.reference, self.atlas):
            document["guides"][0]["steps"][0]["actions"][0]["capture"] = {
                "actions": [{"event": "example", "steps": ["first", "second"]}],
                "steps": [{"note": "not an authored route step"}],
                "guides": [{"note": "not a guide"}],
            }
        report = compare(self.reference, self.atlas)
        self.assertEqual(report["status"], "PARITY_CHECK_PASS")
        self.assertEqual(report["issue_count"], 0)

    def test_loss_of_nested_metadata_actions_is_a_field_not_a_route_action(self) -> None:
        for document in (self.reference, self.atlas):
            document["guides"][0]["steps"][0]["actions"][0]["capture"] = {
                "actions": [{"event": "example"}]
            }
        self.atlas["guides"][0]["steps"][0]["actions"][0]["capture"].pop("actions")
        report = compare(self.reference, self.atlas)
        self.assertEqual(report["status"], "PARITY_CHECK_BLOCKED")
        self.assertTrue(any(
            x["issue_code"] == "MISSING_FIELD" and
            x["field_path"].endswith(".capture.actions")
            for x in report["issues"]
        ))
        self.assertNotIn("MISSING_ACTION", report["issue_codes"])

    def test_wrong_type_of_actions_collection_reports_all_missing_actions(self) -> None:
        self.atlas["guides"][0]["steps"][0]["actions"] = {
            "not": "an action list"
        }
        report = compare(self.reference, self.atlas)
        self.assertIn("TYPE_MISMATCH", report["issue_codes"])
        self.assertEqual(
            {x["action_id"] for x in report["issues"]
             if x["issue_code"] == "MISSING_ACTION"},
            {"talk", "get"},
        )

    def test_wrong_type_of_root_guide_collection_reports_all_descendants(self) -> None:
        self.atlas["guides"] = "invalid source replacement"
        report = compare(self.reference, self.atlas)
        self.assertIn("TYPE_MISMATCH", report["issue_codes"])
        self.assertEqual(len([
            x for x in report["issues"] if x["issue_code"] == "MISSING_GUIDE"
        ]), 2)
        self.assertEqual(len([
            x for x in report["issues"] if x["issue_code"] == "MISSING_STEP"
        ]), 3)
        self.assertEqual(len([
            x for x in report["issues"] if x["issue_code"] == "MISSING_ACTION"
        ]), 4)

    def test_wrong_type_on_reference_side_reports_extra_actions(self) -> None:
        self.reference["guides"][0]["steps"][0]["actions"] = {
            "malformed": True
        }
        report = compare(self.reference, self.atlas)
        self.assertEqual(
            {x["action_id"] for x in report["issues"]
             if x["issue_code"] == "EXTRA_ACTION"},
            {"talk", "get"},
        )
        self.assertEqual(report["status"], "PARITY_CHECK_BLOCKED")

    def test_empty_optional_lists_match_adapter_contract(self) -> None:
        original = reference()
        atlas = imported(original)
        for source in (original, atlas):
            action = source["guides"][0]["steps"][0]["actions"][0]
            action["items"] = []
            action["monsters"] = []
        result = compare(original, atlas)
        self.assertEqual(result["status"], "PARITY_CHECK_PASS")
        self.assertEqual(result["issue_count"], 0)
        self.assertFalse(result["certified"])

    def test_empty_required_items_remain_unverifiable(self) -> None:
        original = reference()
        atlas = imported(original)
        for source in (original, atlas):
            source["guides"][0]["steps"][0]["actions"][1]["items"] = []
        result = compare(original, atlas)
        self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
        self.assertIn("UNVERIFIABLE", result["issue_codes"])

    def test_identical_missing_action_text_cannot_pass(self) -> None:
        for bad in (None, "", "   ", True):
            with self.subTest(value=bad):
                original = reference()
                atlas = imported(original)
                for data in (original, atlas):
                    action = data["guides"][0]["steps"][0]["actions"][0]
                    if bad is None:
                        action.pop("text")
                    else:
                        action["text"] = bad
                result = compare(original, atlas)
                self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
                self.assertTrue(any(
                    issue["issue_code"] == "UNVERIFIABLE"
                    and issue["field_path"].endswith(".text")
                    for issue in result["issues"]
                ))

    def test_identical_malformed_dialogue_choice_cannot_pass_parity(self):
        for invalid in (None, "", "  ", 0, False, [], {}):
            reference_doc = reference()
            reference_doc["guides"][0]["steps"][0]["actions"][0][
                "dialogue_choice"
            ] = invalid
            with self.subTest(invalid=invalid):
                result = compare(reference_doc, imported(reference_doc))
                self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
                self.assertFalse(result["certified"])
                self.assertTrue(any(
                    issue["issue_code"] == "UNVERIFIABLE"
                    and issue["field_path"].endswith(".actions[0].dialogue_choice")
                    for issue in result["issues"]
                ))
        doc = reference()
        doc["guides"][0]["steps"][0]["actions"][0]["dialogue_choice"] = (
            "Choisir « l'option B » exactement"
        )
        result = compare(doc, imported(doc))
        self.assertEqual(result["status"], "PARITY_CHECK_PASS")
        self.assertFalse(result["certified"])

    def test_identical_invalid_npc_name_cannot_pass(self) -> None:
        original = reference()
        atlas = imported(original)
        for data in (original, atlas):
            data["guides"][0]["steps"][0]["actions"][0]["npc"] = " "
        result = compare(original, atlas)
        self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
        self.assertTrue(any(
            issue["issue_code"] == "UNVERIFIABLE"
            and issue["field_path"].endswith(".npc")
            for issue in result["issues"]
        ))

    def test_matching_invalid_section_cannot_pass(self) -> None:
        for section in ("unknown", "", None, 7):
            with self.subTest(section=section):
                original = reference()
                atlas = imported(original)
                for data in (original, atlas):
                    data["guides"][0]["steps"][0]["actions"][0]["section"] = section
                result = compare(original, atlas)
                self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
                self.assertTrue(any(
                    issue["issue_code"] == "UNVERIFIABLE"
                    and issue["field_path"].endswith(".section")
                    for issue in result["issues"]
                ))

    def test_matching_interleaved_sections_preserves_source_order(self) -> None:
        original = reference()
        atlas = imported(original)
        for data in (original, atlas):
            actions = data["guides"][0]["steps"][0]["actions"]
            actions[0]["section"] = "boss"
            actions[1]["section"] = "now"
        self.assertEqual(compare(original, atlas)["status"], "PARITY_CHECK_PASS")

    def test_matching_late_preparation_is_source_fidelity(self) -> None:
        original = reference()
        atlas = imported(original)
        for data in (original, atlas):
            data["guides"][0]["steps"][0]["actions"].append({
                "action_id": "prepare-last", "kind": "prepare",
                "section": "prepare", "text": "Préparer enfin deux objets",
                "items": [{"name": "Objet", "quantity": 2}],
            })
        self.assertEqual(compare(original, atlas)["status"], "PARITY_CHECK_PASS")

    def test_matching_invalid_quest_collections_cannot_pass(self) -> None:
        for field in ("quest_ids", "quest_names", "prerequisites"):
            with self.subTest(field=field):
                original = reference()
                atlas = imported(original)
                for data in (original, atlas):
                    data["guides"][0]["steps"][0][field] = "not a list"
                result = compare(original, atlas)
                self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
                self.assertTrue(any(
                    issue["field_path"].endswith("." + field)
                    and issue["issue_code"] == "UNVERIFIABLE"
                    for issue in result["issues"]
                ))

    def test_matching_invalid_quest_id_cannot_pass(self) -> None:
        for bad in (True, 0, -1, "42", None):
            with self.subTest(quest_id=bad):
                original = reference()
                atlas = imported(original)
                for data in (original, atlas):
                    data["guides"][0]["steps"][0]["quest_ids"] = [bad]
                result = compare(original, atlas)
                self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
                self.assertIn("UNVERIFIABLE", result["issue_codes"])

    def test_valid_section_order_and_quest_metadata_still_pass(self) -> None:
        original = reference()
        atlas = imported(original)
        for data in (original, atlas):
            step = data["guides"][0]["steps"][0]
            step["quest_ids"] = [42]
            step["quest_names"] = ["Quête fictive"]
            step["prerequisites"] = [{"value": "Test"}]
            step["actions"][0]["section"] = "now"
            step["actions"][1]["section"] = "opportunity"
        result = compare(original, atlas)
        self.assertEqual(result["status"], "PARITY_CHECK_PASS")
        self.assertEqual(result["issue_count"], 0)
        self.assertFalse(result["certified"])

    def test_identical_unsupported_action_kind_is_not_parity(self) -> None:
        original = reference()
        atlas = imported(original)
        original["guides"][0]["steps"][0]["actions"][0]["kind"] = "invented"
        atlas["guides"][0]["steps"][0]["actions"][0]["kind"] = "invented"
        result = compare(original, atlas)
        self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
        self.assertTrue(any(
            issue["field_path"].endswith(".kind")
            and issue["issue_code"] == "UNVERIFIABLE"
            for issue in result["issues"]
        ))

    def test_matching_but_contradictory_travel_destinations_are_unverifiable(self):
        for authored, declared in (
            ("Aller en [13,25]", [13, 26]),
            ("Aller en [13,26] puis [1,2]", [13, 26]),
            ("Aller en [9999999999,1]", [13, 26]),
        ):
            with self.subTest(authored=authored):
                doc = reference()
                travel = doc["guides"][0]["steps"][1]["actions"][0]
                travel["text"] = authored
                travel["coordinates"] = declared
                result = compare(doc, imported(doc))
                self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
                self.assertFalse(result["certified"])
                self.assertTrue(any(
                    issue["issue_code"] == "UNVERIFIABLE"
                    and issue["field_path"].endswith(".actions[0].coordinates")
                    for issue in result["issues"]
                ))
        doc = reference()
        travel = doc["guides"][0]["steps"][1]["actions"][0]
        travel["text"] = "Aller en [013, 026]"
        self.assertEqual(
            compare(doc, imported(doc))["status"], "PARITY_CHECK_PASS"
        )

    def test_identical_invalid_coordinates_are_not_parity(self) -> None:
        for value in ([True, 2], [1.5, 2], [1], [10001, 0]):
            with self.subTest(value=value):
                original = reference()
                atlas = imported(original)
                original["guides"][0]["steps"][1]["actions"][0]["coordinates"] = value
                atlas["guides"][0]["steps"][1]["actions"][0]["coordinates"] = value
                result = compare(original, atlas)
                self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
                self.assertIn("UNVERIFIABLE", result["issue_codes"])

    def test_identical_missing_travel_position_is_not_parity(self) -> None:
        original = reference()
        atlas = imported(original)
        original["guides"][0]["steps"][1]["actions"][0].pop("coordinates")
        atlas["guides"][0]["steps"][1]["actions"][0].pop("coordinates")
        result = compare(original, atlas)
        self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
        self.assertIn("UNVERIFIABLE", result["issue_codes"])

    def test_identical_wrong_item_quantity_is_not_parity(self) -> None:
        for invalid in (0, -1, True, "2"):
            with self.subTest(quantity=invalid):
                original = reference()
                atlas = imported(original)
                original["guides"][0]["steps"][0]["actions"][1]["items"][0]["quantity"] = invalid
                atlas["guides"][0]["steps"][0]["actions"][1]["items"][0]["quantity"] = invalid
                result = compare(original, atlas)
                self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
                self.assertTrue(any(
                    issue["field_path"].endswith(".quantity")
                    and issue["issue_code"] == "UNVERIFIABLE"
                    for issue in result["issues"]
                ))

    def test_identical_combat_without_monsters_is_not_parity(self) -> None:
        original = reference()
        atlas = imported(original)
        original["guides"][1]["steps"][0]["actions"][0].pop("monsters")
        atlas["guides"][1]["steps"][0]["actions"][0].pop("monsters")
        result = compare(original, atlas)
        self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
        self.assertIn("UNVERIFIABLE", result["issue_codes"])

    def test_input_unchanged_and_deterministic(self) -> None:
        a = copy.deepcopy(self.reference)
        b = copy.deepcopy(self.atlas)
        self.assertEqual(compare(a, b), compare(a, b))
        compare(a, b)
        self.assertEqual(a, self.reference)
        self.assertEqual(b, self.atlas)

    def test_cli_rejects_ambiguous_duplicate_and_nonfinite_json_before_writing(self) -> None:
        for malformed in ("duplicate_root", "duplicate_action", "nan", "infinity", "overflow"):
            with self.subTest(malformed=malformed), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                reference_path = root / "ref.json"
                before_path = root / "before.json"
                after_path = root / "after.json"
                output = root / "reports"
                reference_path.write_text(json.dumps(reference()), encoding="utf-8")
                before_path.write_text(json.dumps(imported(reference())), encoding="utf-8")
                raw = json.dumps(imported(reference()))
                if malformed == "duplicate_root":
                    raw = raw.replace('"guides": ', '"guides": [], "guides": ', 1)
                elif malformed == "duplicate_action":
                    raw = raw.replace('"action_id": "talk"',
                                      '"action_id": "talk", "action_id": "shadow"', 1)
                elif malformed == "nan":
                    raw = raw.replace('"text": "Parler au PNJ A"',
                                      '"text": "Parler au PNJ A", "capture": NaN', 1)
                elif malformed == "infinity":
                    raw = raw.replace('"text": "Parler au PNJ A"',
                                      '"text": "Parler au PNJ A", "capture": Infinity', 1)
                else:
                    raw = raw.replace('"text": "Parler au PNJ A"',
                                      '"text": "Parler au PNJ A", "capture": 1e9999', 1)
                after_path.write_text(raw, encoding="utf-8")
                with self.assertRaises(SystemExit) as raised:
                    main([
                        "--reference", str(reference_path),
                        "--before", str(before_path),
                        "--after", str(after_path),
                        "--output-dir", str(output),
                    ])
                self.assertEqual(raised.exception.code, 2)
                self.assertFalse(output.exists())

    def test_cli_never_overwrites_existing_audit_reports(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, data in (
                ("reference", self.reference),
                ("before", self.atlas),
                ("after", self.atlas),
            ):
                (root / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
            output = root / "reports"
            output.mkdir()
            retained = output / "before.json"
            retained.write_text("PREVIOUS AUDIT", encoding="utf-8")
            argv = [
                "--reference", str(root / "reference.json"),
                "--before", str(root / "before.json"),
                "--after", str(root / "after.json"),
                "--output-dir", str(output),
            ]
            with self.assertRaises(SystemExit) as exc:
                main(argv)
            self.assertEqual(exc.exception.code, 2)
            self.assertEqual(retained.read_text(encoding="utf-8"), "PREVIOUS AUDIT")
            self.assertFalse((output / "after.json").exists())

    def test_cli_exports_all_three_reports(self) -> None:
        before = copy.deepcopy(self.atlas)
        before["guides"][0]["steps"].pop()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, data in (("reference", self.reference), ("before", before),
                               ("after", self.atlas)):
                (root / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
            args = ["--reference", str(root / "reference.json"),
                    "--before", str(root / "before.json"),
                    "--after", str(root / "after.json"),
                    "--output-dir", str(root / "results")]
            with patch("tools.atlas_guide_conformity.compare", wraps=compare) as compared:
                self.assertEqual(main(args), 0)
            self.assertEqual(compared.call_count, 2)
            self.assertEqual(set(path.name for path in (root / "results").glob("*.json")),
                             {"before.json", "after.json", "before_after.json"})
            after_report = json.loads((root / "results" / "after.json").read_text())
            self.assertFalse(after_report["certified"])
            self.assertEqual(after_report["issue_count"], 0)
            delta = json.loads((root / "results" / "before_after.json").read_text())
            self.assertEqual(len(delta["resolved"]), 2)
            self.assertEqual(
                {entry["issue_code"] for entry in delta["resolved"]},
                {"MISSING_STEP", "MISSING_ACTION"},
            )

    def test_cli_report_output_rejects_source_and_parent_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name, data in (
                ("reference", self.reference), ("before", self.atlas),
                ("after", self.atlas),
            ):
                (root / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
            fake_module = root / "tools" / "atlas_guide_conformity.py"
            def run(output: Path) -> int:
                return main([
                    "--reference", str(root / "reference.json"),
                    "--before", str(root / "before.json"),
                    "--after", str(root / "after.json"),
                    "--output-dir", str(output),
                ])
            with patch("tools.atlas_guide_conformity.__file__", str(fake_module)):
                for output in (
                    root / "tools" / "report",
                    root / "artifacts" / ".." / "app" / "report",
                ):
                    with self.subTest(path=str(output)), self.assertRaises(SystemExit) as raised:
                        run(output)
                    self.assertEqual(raised.exception.code, 2)
                    self.assertFalse((root / "app" / "report").exists())
                    self.assertFalse((root / "tools" / "report").exists())
                allowed = root / "artifacts" / "audit-1" / "report"
                self.assertEqual(run(allowed), 0)
                self.assertEqual(
                    {p.name for p in allowed.glob("*.json")},
                    {"before.json", "after.json", "before_after.json"},
                )

    def test_cli_rejects_case_variant_protected_report_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, data in (("reference", self.reference),
                               ("before", self.atlas), ("after", self.atlas)):
                (root / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
            output = root / "DATA" / "reports"
            args = ["--reference", str(root / "reference.json"),
                    "--before", str(root / "before.json"),
                    "--after", str(root / "after.json"),
                    "--output-dir", str(output)]
            with self.assertRaises(SystemExit) as raised:
                main(args)
            self.assertEqual(raised.exception.code, 2)
            self.assertFalse(output.parent.exists())

    def test_matching_whitespace_padded_identifiers_are_unverifiable(self) -> None:
        # Both copies used to compare as equal after an implicit .strip().
        for level in ("guide", "step", "action"):
            with self.subTest(level=level):
                original = reference()
                atlas = imported(original)
                if level == "guide":
                    original["guides"][0]["guide_id"] = " 2219 "
                    atlas["guides"][0]["guide_id"] = " 2219 "
                elif level == "step":
                    original["guides"][0]["steps"][0]["source_step_id"] = " A "
                    atlas["guides"][0]["steps"][0]["source_step_id"] = " A "
                else:
                    original["guides"][0]["steps"][0]["actions"][0]["action_id"] = " talk "
                    atlas["guides"][0]["steps"][0]["actions"][0]["action_id"] = " talk "
                result = compare(original, atlas)
                self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
                self.assertIn("UNVERIFIABLE", result["issue_codes"])
                self.assertFalse(result["certified"])

    def test_one_sided_source_id_whitespace_never_matches(self) -> None:
        changed = copy.deepcopy(self.atlas)
        changed["guides"][0]["steps"][0]["source_step_id"] = " A "
        result = compare(self.reference, changed)
        self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
        self.assertIn("UNVERIFIABLE", result["issue_codes"])
        self.assertIn("MISSING_STEP", result["issue_codes"])

    def test_invalid_id_grammar_blocks_identical_source_and_atlas(self) -> None:
        # Parity cannot pass a pair of unusable IDs just because both match.
        invalid_ids = ("bad id", "bad/id", "bad\\\\id", "é", "a" * 121, -1, True)
        for level in ("guide", "step", "action"):
            for invalid in invalid_ids:
                with self.subTest(level=level, invalid=invalid):
                    original = reference()
                    atlas = imported(original)
                    if level == "guide":
                        original["guides"][0]["guide_id"] = invalid
                        atlas["guides"][0]["guide_id"] = invalid
                    elif level == "step":
                        original["guides"][0]["steps"][0]["source_step_id"] = invalid
                        atlas["guides"][0]["steps"][0]["source_step_id"] = invalid
                    else:
                        original["guides"][0]["steps"][0]["actions"][0]["action_id"] = invalid
                        atlas["guides"][0]["steps"][0]["actions"][0]["action_id"] = invalid
                    result = compare(original, atlas)
                    self.assertEqual(result["status"], "PARITY_CHECK_BLOCKED")
                    self.assertIn("UNVERIFIABLE", result["issue_codes"])


    def test_cli_rejects_oversized_and_deep_snapshots_before_reports(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name, data in (("reference", self.reference),
                               ("before", self.atlas), ("after", self.atlas)):
                (root / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
            args = ["--reference", str(root / "reference.json"),
                    "--before", str(root / "before.json"),
                    "--after", str(root / "after.json"),
                    "--output-dir", str(root / "reports")]
            with patch("tools.atlas_guide_conformity._MAX_DOCUMENT_BYTES", 32):
                with self.assertRaises(SystemExit) as raised:
                    main(args)
                self.assertEqual(raised.exception.code, 2)
            self.assertFalse((root / "reports").exists())
            (root / "after.json").write_text(
                "[" * 1600 + "0" + "]" * 1600, encoding="utf-8",
            )
            with self.assertRaises(SystemExit) as raised:
                main(args)
            self.assertEqual(raised.exception.code, 2)
            self.assertFalse((root / "reports").exists())

    def test_cli_rejects_junction_and_cache_report_targets(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name, data in (("reference", self.reference),
                               ("before", self.atlas), ("after", self.atlas)):
                (root / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
            def args_for(output):
                return ["--reference", str(root / "reference.json"),
                        "--before", str(root / "before.json"),
                        "--after", str(root / "after.json"),
                        "--output-dir", str(output)]
            junction = root / "redirected"
            output = junction / "reports"
            original = Path.is_junction
            with patch.object(Path, "is_junction",
                              lambda path: path == junction or original(path)):
                with self.assertRaises(SystemExit) as raised:
                    main(args_for(output))
                self.assertEqual(raised.exception.code, 2)
            self.assertFalse(junction.exists())
            with self.assertRaises(SystemExit) as raised:
                main(args_for(root / ".cache" / "reports"))
            self.assertEqual(raised.exception.code, 2)
            self.assertFalse((root / ".cache").exists())


if __name__ == "__main__":
    unittest.main()
