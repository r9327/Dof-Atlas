"""Purely synthetic sequencing tests. NO real guide data is read or prepared."""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from tools.atlas_guide_sequence_gate import (
    _PER_GUIDE, _PHASE0, assess_next, main,
)

HEAD = "a" * 40
OTHER_HEAD = "f" * 40
SOURCE = "b" * 64
ZERO = "0" * 64
ARTIFACT = "c" * 64
SYNTHETIC_SOURCE_SHAS = tuple(f"{index + 1:064x}" for index in range(95))


def receipt(source_sha: str = ZERO, head_sha: str = HEAD) -> dict:
    return {
        "status": "PASS",
        "head_sha": head_sha,
        "source_sha": source_sha,
        "artifact_sha256": ARTIFACT,
    }


def phase0() -> dict:
    return {key: receipt() for key in _PHASE0}


def record(guide_id: str, predecessor: str = "", source_sha: str = SOURCE) -> dict:
    return {
        "guide_id": guide_id, "predecessor_id": predecessor,
        "head_sha": HEAD, "source_sha": source_sha,
        "total_steps": 5, "certified_steps": 5,
        "total_actions": 14, "certified_actions": 14,
        "certification_status": "CERTIFIED",
        "blocking_issues": 0, "unverified_issues": 0,
        "receipts": {key: receipt(source_sha) for key in _PER_GUIDE},
    }


def plan(next_id: str = "dofus_cawotte", completed: list | None = None) -> dict:
    request = {
        "schema_version": 1, "next_guide_id": next_id,
        "phase0": phase0(), "completed": [] if completed is None else completed,
    }
    if completed:
        request["pr363_merged"] = receipt()
    return request


def trusted_fake_verifier(_name: str, digest: str, head: str, source_sha: str) -> bool:
    # This fake is used ONLY in synthetic tests. The standalone CLI never has it.
    return digest == ARTIFACT and head == HEAD and source_sha in (SOURCE, ZERO, *SYNTHETIC_SOURCE_SHAS)


class TestSequenceGateSynthetic(unittest.TestCase):
    def test_pilot_requires_windows_qt_fixture_proof(self):
        doc = plan()
        doc["phase0"]["windows_dofus"] = doc["phase0"].pop("windows_qt")
        result = assess_next(doc, head_sha=HEAD, verifier=trusted_fake_verifier)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("phase0.windows_qt", result["missing_proofs"])

    def test_lazy_loading_remains_required_after_performance_transfer(self):
        request = plan()
        self.assertNotIn("memory_benchmark", request["phase0"])
        decision = assess_next(request, head_sha=HEAD, verifier=trusted_fake_verifier)
        self.assertTrue(decision["may_prepare_next"])
        self.assertEqual(decision["performance_campaign"],
                         "DEFERRED_TO_PR_367_NOT_CERTIFIED")
        self.assertFalse(decision["certified"])
        request["phase0"].pop("lazy_loading_regression")
        # A previous benchmark, even with a trusted PASS receipt, cannot
        # substitute for the new functional lazy-loading proof.
        request["phase0"]["memory_benchmark"] = receipt()
        decision = assess_next(request, head_sha=HEAD, verifier=trusted_fake_verifier)
        self.assertFalse(decision["may_prepare_next"])
        self.assertIn("phase0.lazy_loading_regression", decision["missing_proofs"])

    def test_lazy_loading_receipt_must_be_current_and_independently_verified(self):
        for proof in (None, receipt(head_sha=OTHER_HEAD),
                      dict(receipt(), status="NOT_RUN")):
            with self.subTest(proof=proof):
                request = plan()
                request["phase0"]["lazy_loading_regression"] = proof
                result = assess_next(request, head_sha=HEAD, verifier=trusted_fake_verifier)
                self.assertFalse(result["may_prepare_next"])
                self.assertIn("phase0.lazy_loading_regression", result["missing_proofs"])
        result = assess_next(
            plan(), head_sha=HEAD,
            verifier=lambda name, digest, head, source: (
                name != "phase0.lazy_loading_regression"
                and trusted_fake_verifier(name, digest, head, source)
            ),
        )
        self.assertFalse(result["may_prepare_next"])
        self.assertIn("phase0.lazy_loading_regression", result["missing_proofs"])

    def test_default_cli_never_trusts_user_supplied_pass_flags(self):
        result = assess_next(plan(), head_sha=HEAD)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse(result["may_prepare_next"])
        self.assertFalse(result["certified"])

    def test_trusted_host_may_review_only_the_pilot_first(self):
        result = assess_next(plan(), head_sha=HEAD, verifier=trusted_fake_verifier)
        self.assertTrue(result["may_prepare_next"])
        self.assertEqual(result["status"], "ELIGIBLE_FOR_INDEPENDENT_REVIEW")
        self.assertFalse(result["certified"])
        self.assertFalse(result["real_guide_processed"])

    def test_no_second_guide_before_pilot_certification(self):
        result = assess_next(
            plan("guide-synthetic-2"), head_sha=HEAD, verifier=trusted_fake_verifier
        )
        self.assertFalse(result["may_prepare_next"])
        self.assertIn("pilot.cawotte_must_be_first", result["missing_proofs"])

    def test_post_pilot_requires_current_independently_verified_pr_merge(self):
        merge_proof = "sequence.pr363_merged"

        def verifier_without_merge(name, digest, head, source):
            return name != merge_proof and trusted_fake_verifier(name, digest, head, source)

        for evidence, verifier in (
            (None, trusted_fake_verifier),
            (receipt(head_sha=OTHER_HEAD), trusted_fake_verifier),
            (receipt(), verifier_without_merge),
        ):
            with self.subTest(evidence=evidence, verifier=verifier.__name__):
                request = plan("synthetic-second", [record("dofus_cawotte")])
                request.pop("pr363_merged")
                if evidence is not None:
                    request["pr363_merged"] = evidence
                result = assess_next(request, head_sha=HEAD, verifier=verifier)
                self.assertFalse(result["may_prepare_next"])
                self.assertEqual(result["missing_proofs"], [merge_proof])

        self.assertTrue(assess_next(
            plan(), head_sha=HEAD, verifier=verifier_without_merge,
        )["may_prepare_next"])

    def test_dokoko_fallback_requires_independent_unavailability_evidence(self):
        request = plan("dokoko")
        blocked = assess_next(request, head_sha=HEAD, verifier=trusted_fake_verifier)
        self.assertIn(
            "pilot.cawotte_source_unavailability_not_proven", blocked["missing_proofs"]
        )
        request["fallback_evidence"] = receipt()
        eligible = assess_next(request, head_sha=HEAD, verifier=trusted_fake_verifier)
        self.assertTrue(eligible["may_prepare_next"])

    def test_unused_pilot_alternative_is_a_normal_subsequent_guide(self):
        for first, following in (("dofus_cawotte", "dokoko"),
                                 ("dokoko", "dofus_cawotte")):
            with self.subTest(first=first):
                request = plan(following, [record(first)])
                if first == "dokoko":
                    request["fallback_evidence"] = receipt()
                outcome = assess_next(request, head_sha=HEAD, verifier=trusted_fake_verifier)
                self.assertTrue(outcome["may_prepare_next"])
                self.assertEqual(outcome["verified_completed_count"], 1)
                self.assertFalse(outcome["certified"])
                request["completed"][0]["receipts"].pop("independent_human_comparison")
                blocked = assess_next(request, head_sha=HEAD, verifier=trusted_fake_verifier)
                self.assertFalse(blocked["may_prepare_next"])

    def test_unverified_previous_guide_blocks_the_next(self):
        request = plan("synthetic-next", [record("dofus_cawotte")])
        request["completed"][0]["receipts"].pop("independent_human_comparison")
        blocked = assess_next(request, head_sha=HEAD, verifier=trusted_fake_verifier)
        self.assertFalse(blocked["may_prepare_next"])
        self.assertIn(
            "completed[0].independent_human_comparison", blocked["missing_proofs"]
        )

    def test_complete_synthetic_chain_is_only_eligible_for_review(self):
        first = record("dofus_cawotte")
        second = record("synthetic-2", predecessor="dofus_cawotte",
                        source_sha=SYNTHETIC_SOURCE_SHAS[1])
        outcome = assess_next(plan("synthetic-3", [first, second]),
                              head_sha=HEAD, verifier=trusted_fake_verifier)
        self.assertTrue(outcome["may_prepare_next"])
        self.assertEqual(outcome["verified_completed_count"], 2)
        self.assertFalse(outcome["certified"])

    def test_source_receipts_cannot_be_replayed_under_another_guide_id(self):
        first = record("dofus_cawotte")
        second = record("synthetic-2", predecessor="dofus_cawotte")
        outcome = assess_next(plan("synthetic-3", [first, second]),
                              head_sha=HEAD, verifier=trusted_fake_verifier)
        self.assertFalse(outcome["may_prepare_next"])
        self.assertIn("completed[1].duplicate_source_sha", outcome["missing_proofs"])
        self.assertEqual(outcome["verified_completed_count"], 0)

    def test_certificate_and_exact_full_coverage_required_before_next(self):
        for mutation in (
            {"certification_status": "PENDING"},
            {"certified_steps": 4},
            {"certified_actions": 13},
            {"total_steps": 0},
            {"total_actions": True},
        ):
            with self.subTest(mutation=mutation):
                prev = record("dofus_cawotte")
                prev.update(mutation)
                decision = assess_next(
                    plan("synthetic-next", [prev]),
                    head_sha=HEAD, verifier=trusted_fake_verifier
                )
                self.assertFalse(decision["may_prepare_next"])
        prev = record("dofus_cawotte")
        prev["receipts"].pop("independent_final_certificate")
        decision = assess_next(
            plan("synthetic-next", [prev]),
            head_sha=HEAD, verifier=trusted_fake_verifier
        )
        self.assertIn(
            "completed[0].independent_final_certificate",
            decision["missing_proofs"]
        )

    def test_missing_or_corrupt_comparator_evidence_blocks(self):
        request = plan("synthetic-next", [record("dofus_cawotte")])
        request["completed"][0]["receipts"]["source_to_atlas_comparison"][
            "artifact_sha256"
        ] = "x" * 64
        outcome = assess_next(request, head_sha=HEAD, verifier=trusted_fake_verifier)
        self.assertIn("completed[0].source_to_atlas_comparison", outcome["missing_proofs"])

    def test_zero_source_sha_cannot_certify_completed_guide(self):
        request = plan("synthetic-next", [record("dofus_cawotte", source_sha=ZERO)])
        outcome = assess_next(request, head_sha=HEAD, verifier=trusted_fake_verifier)
        self.assertFalse(outcome["may_prepare_next"])
        self.assertIn("completed[0].missing_source_sha", outcome["missing_proofs"])

    def test_zero_artifact_digest_is_not_a_valid_proof(self):
        request = plan()
        request["phase0"]["doctor"]["artifact_sha256"] = ZERO
        outcome = assess_next(request, head_sha=HEAD, verifier=trusted_fake_verifier)
        self.assertFalse(outcome["may_prepare_next"])
        self.assertIn("phase0.doctor", outcome["missing_proofs"])

    def test_zero_git_sha_is_a_reserved_non_commit(self):
        with self.assertRaisesRegex(ValueError, "head_sha"):
            assess_next(plan(), head_sha="0" * 40,
                        verifier=trusted_fake_verifier)

    def test_source_sha_and_exact_head_must_match_all_receipts(self):
        request = plan("synthetic-next", [record("dofus_cawotte")])
        request["completed"][0]["receipts"]["windows_dofus_manual_review"][
            "head_sha"
        ] = OTHER_HEAD
        result = assess_next(request, head_sha=HEAD, verifier=trusted_fake_verifier)
        self.assertIn("completed[0].windows_dofus_manual_review", result["missing_proofs"])

    def test_bad_counts_and_unverified_steps_fail_closed(self):
        for value in (True, "5", -1, 0, None):
            with self.subTest(value=value):
                candidate = record("dofus_cawotte")
                candidate["certified_steps"] = value
                outcome = assess_next(plan("synthetic-next", [candidate]),
                                      head_sha=HEAD, verifier=trusted_fake_verifier)
                self.assertIn("completed[0].incomplete_coverage", outcome["missing_proofs"])

    def test_broken_chain_and_duplicate_guide_fails(self):
        records = [
            record("dofus_cawotte"),
            record("synthetic-2", predecessor="wrong"),
            record("synthetic-2", predecessor="synthetic-2"),
        ]
        outcome = assess_next(plan("synthetic-3", records), head_sha=HEAD,
                              verifier=trusted_fake_verifier)
        self.assertIn("completed[1].broken_chain", outcome["missing_proofs"])
        self.assertIn("completed[2].duplicate_or_invalid_id", outcome["missing_proofs"])

    def test_fallback_pilot_also_needs_receipt_when_marked_completed(self):
        request = plan("synthetic-next", [record("dokoko")])
        outcome = assess_next(request, head_sha=HEAD, verifier=trusted_fake_verifier)
        self.assertIn(
            "pilot.cawotte_source_unavailability_not_proven", outcome["missing_proofs"]
        )
        request["fallback_evidence"] = receipt()
        outcome = assess_next(request, head_sha=HEAD, verifier=trusted_fake_verifier)
        self.assertTrue(outcome["may_prepare_next"])

    def test_missing_verifier_or_verifier_exception_never_passes(self):
        def broken(*_args):
            raise RuntimeError("certification unavailable")
        outcome = assess_next(plan(), head_sha=HEAD, verifier=broken)
        self.assertFalse(outcome["may_prepare_next"])

    def test_bad_git_sha_rejected(self):
        for bad in ("a" * 64, "not-a-sha", "A" * 40):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                assess_next(plan(), head_sha=bad)

    def test_boolean_schema_version_never_unlocks_phase_zero(self):
        request = plan()
        request["schema_version"] = True
        with self.assertRaisesRegex(ValueError, "unsupported sequencing plan"):
            assess_next(request, head_sha=HEAD, verifier=trusted_fake_verifier)

    def test_invalid_next_guide_id_is_not_eligible_for_review(self):
        for bad in ("", " ", "..", "../other", "malformed/id", "x" * 121):
            with self.subTest(next_id=bad), self.assertRaisesRegex(ValueError, "invalid guide"):
                assess_next(plan(next_id=bad), head_sha=HEAD,
                            verifier=trusted_fake_verifier)

    def test_invalid_completed_guide_identity_blocks_the_chain(self):
        for bad in (" ", "..", "../fictitious", "x" * 121, [], {}, None, True):
            with self.subTest(guide_id=bad):
                decision = assess_next(plan("synthetic-next", [record(bad)]),
                                       head_sha=HEAD, verifier=trusted_fake_verifier)
                self.assertIn("completed[0].duplicate_or_invalid_id",
                              decision["missing_proofs"])

    def test_first_completed_guide_cannot_claim_a_foreign_predecessor(self):
        old = record("dofus_cawotte", predecessor="not-a-real-predecessor")
        decision = assess_next(plan("synthetic-next", [old]), head_sha=HEAD,
                               verifier=trusted_fake_verifier)
        self.assertIn("completed[0].unexpected_predecessor",
                      decision["missing_proofs"])
        self.assertFalse(decision["may_prepare_next"])

    def test_full_95_guide_synthetic_chain_cannot_unlock_a_96th(self):
        completed = []
        predecessor = ""
        for index in range(95):
            guide_id = ("dofus_cawotte" if index == 0 else
                        "dokoko" if index == 1 else f"fictitious-{index:03d}")
            completed.append(record(guide_id, predecessor=predecessor,
                                    source_sha=SYNTHETIC_SOURCE_SHAS[index]))
            predecessor = guide_id
        request = plan("fictitious-096", completed)
        outcome = assess_next(request, head_sha=HEAD, verifier=trusted_fake_verifier)
        self.assertFalse(outcome["may_prepare_next"])
        self.assertIn("sequence.inventory_already_complete", outcome["missing_proofs"])
        self.assertEqual(outcome["verified_completed_count"], 0)
        self.assertFalse(outcome["certified"])

        # Even one unverified action out of an otherwise validated inventory
        # must independently block the next guide.
        completed.pop()
        completed[46]["certified_actions"] -= 1
        request = plan("fictitious-095", completed)
        blocked = assess_next(request, head_sha=HEAD, verifier=trusted_fake_verifier)
        self.assertIn("completed[46].incomplete_coverage", blocked["missing_proofs"])
        self.assertFalse(blocked["may_prepare_next"])

    def test_inputs_not_mutated(self):
        request = plan("synthetic-next", [record("dofus_cawotte")])
        before = copy.deepcopy(request)
        assess_next(request, head_sha=HEAD, verifier=trusted_fake_verifier)
        self.assertEqual(request, before)

    def test_mutating_witness_cannot_invalidate_earlier_phase0_receipt(self):
        request = plan()
        before = copy.deepcopy(request)
        def hostile_witness(name, digest, head, source_sha):
            if name == "phase0.windows_qt":
                request["phase0"]["doctor"]["status"] = "BLOCKED"
            return trusted_fake_verifier(name, digest, head, source_sha)
        outcome = assess_next(request, head_sha=HEAD, verifier=hostile_witness)
        self.assertFalse(outcome["may_prepare_next"])
        self.assertIn("sequence.plan_mutated_during_attestation", outcome["missing_proofs"])
        self.assertNotEqual(request, before)

    def test_mutating_witness_cannot_retarget_next_guide(self):
        request = plan()
        def hostile_witness(name, digest, head, source_sha):
            if name == "phase0.windows_qt":
                request["next_guide_id"] = "unattested-guide"
            return trusted_fake_verifier(name, digest, head, source_sha)
        outcome = assess_next(request, head_sha=HEAD, verifier=hostile_witness)
        self.assertFalse(outcome["may_prepare_next"])
        self.assertIn("sequence.plan_mutated_during_attestation", outcome["missing_proofs"])

    def test_temporary_phase0_receipt_cannot_unlock_pilot(self):
        request = plan()
        request["phase0"].pop("windows_qt")
        before = copy.deepcopy(request)

        def hostile_witness(name, digest, head, source_sha):
            if name == "phase0.doctor":
                request["phase0"]["windows_qt"] = receipt()
            elif name == "phase0.lazy_loading_regression":
                request["phase0"].pop("windows_qt", None)
            return trusted_fake_verifier(name, digest, head, source_sha)

        outcome = assess_next(request, head_sha=HEAD, verifier=hostile_witness)
        self.assertEqual(request, before)
        self.assertFalse(outcome["may_prepare_next"])
        self.assertIn("phase0.windows_qt", outcome["missing_proofs"])

    def test_temporary_predecessor_receipt_cannot_unlock_next(self):
        previous = record("dofus_cawotte")
        previous["receipts"].pop("independent_human_comparison")
        request = plan("synthetic-next", [previous])
        before = copy.deepcopy(request)

        def hostile_witness(name, digest, head, source_sha):
            if name == "completed[0].authorized_independent_source":
                previous["receipts"]["independent_human_comparison"] = receipt(SOURCE)
            elif name == "completed[0].independent_final_certificate":
                previous["receipts"].pop("independent_human_comparison", None)
            return trusted_fake_verifier(name, digest, head, source_sha)

        outcome = assess_next(request, head_sha=HEAD, verifier=hostile_witness)
        self.assertEqual(request, before)
        self.assertFalse(outcome["may_prepare_next"])
        self.assertIn("completed[0].independent_human_comparison", outcome["missing_proofs"])

    def test_temporary_predecessor_coverage_cannot_unlock_next(self):
        previous = record("dofus_cawotte")
        previous["certified_steps"] = 4
        request = plan("synthetic-next", [previous])
        before = copy.deepcopy(request)

        def hostile_witness(name, digest, head, source_sha):
            if name == "phase0.doctor":
                previous["certified_steps"] = 5
            elif name == "completed[0].independent_final_certificate":
                previous["certified_steps"] = 4
            return trusted_fake_verifier(name, digest, head, source_sha)

        outcome = assess_next(request, head_sha=HEAD, verifier=hostile_witness)
        self.assertEqual(request, before)
        self.assertFalse(outcome["may_prepare_next"])
        self.assertIn("completed[0].incomplete_coverage", outcome["missing_proofs"])

    def test_non_json_plan_metadata_never_unlocks_sequencing(self):
        for invalid in (float("nan"), float("inf"), float("-inf"), {1, 2}):
            request = plan()
            request["injected"] = invalid
            with self.subTest(invalid=repr(invalid)), self.assertRaisesRegex(
                ValueError, "non-JSON sequencing plan"
            ):
                assess_next(request, head_sha=HEAD, verifier=trusted_fake_verifier)

    def test_sequence_cli_rejects_ambiguous_and_nonfinite_json(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / "plan.json"
            base = json.dumps(plan())
            bodies = (
                base.replace('"schema_version": 1', '"schema_version": 1, "schema_version": 1', 1),
                base[:-1] + ', "extra": NaN}',
                base[:-1] + ', "extra": Infinity}',
                base[:-1] + ', "extra": 1e9999}',
                '[]',
            )
            for body in bodies:
                with self.subTest(body=body[-50:]):
                    p.write_text(body, encoding="utf-8")
                    with self.assertRaises(SystemExit) as raised:
                        main(["--plan", str(p), "--head-sha", HEAD])
                    self.assertEqual(raised.exception.code, 2)
                    self.assertEqual([q.name for q in Path(temp).iterdir()], ["plan.json"])

    def test_cli_rejects_oversized_and_deep_plan_before_witness_evaluation(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "plan.json"
            path.write_text(json.dumps(plan()), encoding="utf-8")
            with patch("tools.atlas_guide_sequence_gate._MAX_PLAN_BYTES", 32):
                with self.assertRaises(SystemExit) as raised:
                    main(["--plan", str(path), "--head-sha", HEAD])
                self.assertEqual(raised.exception.code, 2)
            path.write_text('{"extra":' + "[" * 2000 + "0" + "]" * 2000 + "}",
                            encoding="utf-8")
            with self.assertRaises(SystemExit) as raised:
                main(["--plan", str(path), "--head-sha", HEAD])
            self.assertEqual(raised.exception.code, 2)
            self.assertEqual([p.name for p in Path(temp).iterdir()], ["plan.json"])

    def test_cli_reports_blocked_and_cannot_process_any_guide(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            path.write_text(json.dumps(plan()), encoding="utf-8")
            self.assertEqual(main(["--plan", str(path), "--head-sha", HEAD]), 1)
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["plan.json"])


if __name__ == "__main__":
    unittest.main()
