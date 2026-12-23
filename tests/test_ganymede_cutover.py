from __future__ import annotations

import json
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path

from app.modules.encyclopedia.services.guide_ganymede_cutover import (
    certified_payload_sha256, route_fingerprint, select_verified_replacement_path,
)


class GanymedeCutoverTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.guides = Path(temp.name) / "guides"
        self.drafts = self.guides / "replacement_drafts"
        self.drafts.mkdir(parents=True)
        self.entry = {"id": "dofus_cawotte", "category": "dofus"}
        self.old_guide = self.guides / "dofus_cawotte.json"
        self.old_guide.write_text('{"id":"dofus_cawotte","sections":[{"steps":[]}]}',
                                  encoding="utf-8")
        self.steps = [
            {
                "id": f"ganymede_2205_step_{n:04d}",
                "type": "info",
                "source_guide_id": 2205,
                "source_step_number": n,
                "original_prose_imported": False,
                "manual_completion_allowed": True,
                "source_action_review_status": "CERTIFIED_CANONICAL_ACTIONS",
                "verified_actions": [{
                    "kind": "quest_objective",
                    "text": f"Effectuer l'objectif Atlas numéro {n}",
                    "verified": True,
                    "evidence": [{"type": "doduda_quest_objective", "id": n}],
                }],
            }
            for n in (1, 2)
        ]
        self.payload = {
            "schema_version": 1, "id": "dofus_cawotte",
            "category": "dofus", "source_guide_id": 2205,
            "route_origin": "GANYMEDE_CONTINUOUS_STEP_ORDER",
            "replacement_status": "CERTIFIED_FOR_CUTOVER",
            "replacement_active": True,
            "completeness_status": "complete",
            "expected_source_step_count": 2,
            "playable_step_count": 2,
            "source_text_copied": False,
            "guide_progress_id_unchanged": True,
            "legacy_manual_steps_migration_verified": True,
            "cutover_blockers": [],
            "sections": [{"id": "ganymede_2205_continuous",
                          "steps": self.steps}],
        }
        self.manifest = {
            "schema_version": 1,
            "guides": {"dofus_cawotte": {
                "enabled": True, "status": "CERTIFIED_FOR_CUTOVER",
                "source_guide_id": 2205, "source_step_count": 2,
                "payload_sha256": certified_payload_sha256(self.payload),
                "fingerprint": route_fingerprint(2205, [
                    "ganymede_2205_step_0001", "ganymede_2205_step_0002",
                ]),
            }},
        }

    def save(self) -> None:
        (self.drafts / "dofus_cawotte.json").write_text(
            json.dumps(self.payload), encoding="utf-8"
        )
        (self.drafts / "cutover_manifest.json").write_text(
            json.dumps(self.manifest), encoding="utf-8"
        )

    def sign(self) -> None:
        declaration = self.manifest["guides"]["dofus_cawotte"]
        declaration["payload_sha256"] = certified_payload_sha256(self.payload)
        self.save()

    def trust_source(self) -> None:
        """Turn the certified route into a valid manual route trusted from its source."""
        self.drafts = self.drafts / "cutovers"
        self.drafts.mkdir()
        self.manifest["guides"]["dofus_cawotte"]["status"] = "TRUSTED_SOURCE_STEPS"
        self.payload.update({
            "replacement_status": "TRUSTED_SOURCE_STEPS", "progress_migration_not_required": True,
            "legacy_manual_steps_migration_verified": False, "canonical_objectives_certified": False,
            "auto_completion_allowed": False, "source_link_snapshot": "ganymede_cawotte_observed_links.json",
        })
        for step in self.steps:
            step.update({
                "source_action_review_status": "AUTO_EXTRACTED_NEEDS_REVIEW", "verified_actions": [],
                "auto_completion_allowed": False, "content": "Aller au point\nParler au garde",
                "source_action_candidates": [{"kind": "move", "label": "Aller au point"},
                                             {"kind": "interact", "label": "Parler au garde"}],
            })

    def select(self) -> Path | None:
        return select_verified_replacement_path(self.guides, self.entry, allow_source_manual=True)

    def assert_accepted_then_refused(self, change: Callable[[], object]) -> None:
        """The signed route is valid; the change alone, signed again, makes it refused."""
        self.sign()
        self.assertEqual(self.select(), self.drafts / "dofus_cawotte.json")
        change()
        self.sign()
        self.assertIsNone(self.select())

    def test_without_explicit_cutover_manifest_always_keep_legacy(self) -> None:
        self.assertIsNone(select_verified_replacement_path(self.guides, self.entry))
        self.assertTrue(self.old_guide.exists())

    def test_individual_verified_cutover_selects_single_new_file(self) -> None:
        self.save()
        path = select_verified_replacement_path(self.guides, self.entry)
        self.assertEqual(path, self.drafts / "dofus_cawotte.json")
        self.assertTrue(self.old_guide.is_file())
        self.assertIsNone(select_verified_replacement_path(
            self.guides, {"id": "alignement_bonta", "category": "alignements"}
        ))

    def test_legacy_progress_migration_must_be_verified(self) -> None:
        self.payload["legacy_manual_steps_migration_verified"] = False
        self.manifest["guides"]["dofus_cawotte"]["payload_sha256"] = certified_payload_sha256(self.payload)
        self.save()
        self.assertIsNone(select_verified_replacement_path(self.guides, self.entry))

    def test_trusted_source_label_cannot_bypass_canonical_certification(self) -> None:
        self.trust_source()
        self.assert_accepted_then_refused(
            lambda: self.payload.update(canonical_objectives_certified=True))

    def test_trusted_source_candidate_actions_without_manual_verification(self) -> None:
        candidates = [{"kind": "move", "label": "Rejoindre la position indiquée"}]
        self.assert_accepted_then_refused(
            lambda: self.steps[0].update(verified_actions=[], source_action_candidates=candidates))

    def test_trusted_source_rejects_mixed_empty_candidate_labels(self) -> None:
        self.trust_source()

        def empty_second_label() -> None:
            self.steps[1]["source_action_candidates"][1]["label"] = ""
            self.steps[1]["content"] = "Aller au point\n"

        self.assert_accepted_then_refused(empty_second_label)

    def test_manifest_status_must_match_payload_status(self) -> None:
        self.trust_source()
        self.assert_accepted_then_refused(
            lambda: self.payload.update(replacement_status="CERTIFIED_FOR_CUTOVER"))

    def test_trusted_source_empty_candidates_still_rejected(self) -> None:
        self.trust_source()
        self.assert_accepted_then_refused(
            lambda: self.steps[1].update(source_action_candidates=[], content=""))

    def test_no_activation_from_unplayable_source_preview(self) -> None:
        self.assert_accepted_then_refused(lambda: self.payload.update(replacement_active=False))

    def test_unreviewed_source_actions_cannot_be_signed_into_playability(self) -> None:
        self.steps[0]["source_action_review_status"] = "AUTO_EXTRACTED_NEEDS_REVIEW"
        self.manifest["guides"]["dofus_cawotte"]["payload_sha256"] = certified_payload_sha256(self.payload)
        self.save()
        self.assertIsNone(select_verified_replacement_path(self.guides, self.entry))

    def test_unresolved_cutover_blockers_are_rejected(self) -> None:
        self.payload["cutover_blockers"] = ["OBJECTIVES_AND_PREREQUISITES_UNVERIFIED"]
        self.manifest["guides"]["dofus_cawotte"]["payload_sha256"] = certified_payload_sha256(self.payload)
        self.save()
        self.assertIsNone(select_verified_replacement_path(self.guides, self.entry))

    def test_every_step_must_have_verified_actions(self) -> None:
        self.assert_accepted_then_refused(lambda: self.steps[1].update(verified_actions=[]))

    def test_every_step_must_have_exact_source_order(self) -> None:
        self.assert_accepted_then_refused(lambda: self.steps[1].update(source_step_number=3))

    def test_no_cutover_with_invalid_route_fingerprint(self) -> None:
        self.manifest["guides"]["dofus_cawotte"]["fingerprint"] = "0" * 64
        self.save()
        self.assertIsNone(select_verified_replacement_path(self.guides, self.entry))

    def test_modified_verified_action_rejected_after_certification(self) -> None:
        # Step IDs and route fingerprint are unchanged; the signed action is not.
        self.steps[0]["verified_actions"][0]["text"] = "Autre objectif"
        self.save()
        self.assertIsNone(select_verified_replacement_path(self.guides, self.entry))

    def test_modified_action_evidence_rejected_after_certification(self) -> None:
        self.steps[0]["verified_actions"][0]["evidence"][0]["id"] = 999
        self.save()
        self.assertIsNone(select_verified_replacement_path(self.guides, self.entry))

    def test_unsigned_complete_guide_cannot_cut_over(self) -> None:
        del self.manifest["guides"]["dofus_cawotte"]["payload_sha256"]
        self.save()
        self.assertIsNone(select_verified_replacement_path(self.guides, self.entry))

    def test_untrusted_manifest_cannot_leave_guide_directory(self) -> None:
        self.entry["id"] = "../progress"
        self.save()
        self.assertIsNone(select_verified_replacement_path(self.guides, self.entry))

    def test_selection_never_modifies_original_or_progress(self) -> None:
        self.save()
        bytes_before = self.old_guide.read_bytes()
        self.assertIsNotNone(select_verified_replacement_path(self.guides, self.entry))
        self.assertEqual(self.old_guide.read_bytes(), bytes_before)
        self.assertFalse((self.guides / "progress").exists())

    def test_real_staged_dofus_cutovers_require_explicit_ui_integration(self) -> None:
        from app.constants import DATA_DIR
        guides = DATA_DIR / "encyclopedia" / "guides"
        self.assertIsNone(select_verified_replacement_path(
            guides, {"id": "dofus_cawotte", "category": "dofus"}
        ))
        self.assertEqual(select_verified_replacement_path(
            guides, {"id": "dofus_cawotte", "category": "dofus"},
            allow_source_manual=True,
        ), guides / "replacement_drafts" / "cutovers" / "dofus_cawotte.json")
        self.assertIsNone(select_verified_replacement_path(
            guides, {"id": "dofoozbz", "category": "dofus"}
        ))


if __name__ == "__main__":
    unittest.main()
