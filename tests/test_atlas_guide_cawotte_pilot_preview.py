"""Exact, read-only Cawotte candidate review contracts, with no Qt or user progress."""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from app.modules.encyclopedia.services.guide_cawotte_pilot_preview import (
    CawottePilotDataError, cawotte_review_cards,
)


def fictional_candidate():
    """Keep the legacy envelope while synthesizing all coordinates and content."""
    steps = []
    for number in range(1, 65):
        actions = [
            {"kind": "talk", "label": f"Instruction fictive {number}.{index} à examiner."}
            for index in range(1, 4)
        ]
        if number == 1:
            actions = [
                {"kind": "guide_dependency", "guide_id": 81, "label": "Guide fictif préalable"},
                {"kind": "quest_prerequisite", "quest_id": 82, "label": "Quête fictive A"},
                {"kind": "quest_prerequisite", "quest_id": 83, "label": "Quête fictive B"},
            ]
        elif number == 2:
            actions += [
                {"kind": "prepare_object", "object_id": index, "quantity": 2,
                 "label": f"Objet fictif {index}"}
                for index in range(1, 8)
            ]
        steps.append({
            "source_step_number": number, "stable_step_id": f"ganymede_2205_step_{number:04d}",
            "review_status": "REVIEW_SOURCE_ACTION", "quest_objectives_verified": False,
            "at": [1, -2], "actions": actions,
        })
    return {
        "schema_version": 1, "atlas_guide_id": "dofus_cawotte", "source_guide_id": 2205,
        "source_url": "https://ganymede-app.com/guides/2205", "source_step_count": 64,
        "evidence_level": "FACTUAL_ACTION_CANDIDATES_NEED_CANONICAL_OBJECTIVE_VERIFICATION",
        "editorial_text_copied": False, "certified_actions": 0, "ready_to_replace": False,
        "steps": steps,
    }


def fictional_review_cards():
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "candidate.json"
        path.write_text(json.dumps(fictional_candidate()), encoding="utf-8")
        return cawotte_review_cards(path)


class CawottePilotPreviewTests(unittest.TestCase):
    def test_64_fictional_candidate_steps_and_actions_keep_order(self):
        cards = fictional_review_cards()
        self.assertEqual(len(cards), 64)
        # All candidate rows are retained without copying prerequisites
        # or items into clickable walkthrough instructions.
        self.assertEqual(sum(
            len(c["manual_runtime_metadata"]["candidate_actions"]) for c in cards
        ), 199)
        self.assertEqual(sum(len(c["manual_sections"]["now"]) for c in cards), 189)
        self.assertEqual(sum(len(c["hard_runtime_gates"]) for c in cards), 3)
        self.assertEqual(sum(len(c["a_preparer"]) for c in cards), 7)
        self.assertEqual(cards[0]["source_step_id"], "ganymede_2205_step_0001")
        self.assertEqual(cards[-1]["source_step_id"], "ganymede_2205_step_0064")
        self.assertEqual(cards[0]["manual_review_position"], "[1, -2]")
        self.assertEqual(cards[0]["manual_sections"]["now"], [])
        self.assertEqual(cards[0]["hard_runtime_gates"][0]["name"],
                         "Guide fictif préalable")
        self.assertEqual(cards[0]["hard_runtime_gates"][1]["quest_id"], 82)
        self.assertEqual(cards[1]["a_preparer"][0]["name"],
                         "Objet fictif 1")
        self.assertEqual(cards[1]["manual_sections"]["now"][0]["text"],
                         "Instruction fictive 2.1 à examiner.")
        self.assertTrue(all(c["manual_source"] and c["manual_review_only"]
                            and not c["manual_quest_ids"] for c in cards))
        self.assertTrue(all("source_action" not in row
                            for c in cards for row in c["manual_sections"]["now"]))
        for card in cards:
            # Classification is lossless: exact original candidate order
            # remains accessible for future independent source checking.
            candidates = card["manual_runtime_metadata"]["candidate_actions"]
            self.assertEqual(
                len(card["manual_sections"]["now"])
                + len(card["hard_runtime_gates"])
                + len(card["a_preparer"]), len(candidates),
            )
            self.assertTrue(all(
                not c.get("source_action_kind", "").endswith("prerequisite")
                for c in card["manual_sections"]["now"]
            ))

    def test_mismatched_source_or_unverified_state_refused(self):
        original = fictional_candidate()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "candidate.json"
            for kind in ("certified", "ready", "missing", "reorder",
                         "verified", "foreign", "empty_action"):
                with self.subTest(kind=kind):
                    data = copy.deepcopy(original)
                    if kind == "certified":
                        data["certified_actions"] = 1
                    elif kind == "ready":
                        data["ready_to_replace"] = True
                    elif kind == "missing":
                        data["steps"].pop()
                    elif kind == "reorder":
                        data["steps"][0], data["steps"][1] = data["steps"][1], data["steps"][0]
                    elif kind == "verified":
                        data["steps"][0]["quest_objectives_verified"] = True
                    elif kind == "foreign":
                        data["source_guide_id"] = 2208
                    else:
                        data["steps"][0]["actions"] = []
                    path.write_text(json.dumps(data), encoding="utf-8")
                    with self.assertRaises(CawottePilotDataError):
                        cawotte_review_cards(path)


if __name__ == "__main__":
    unittest.main()
