"""Crash, concurrency and rollback checks for the non-active Guide candidate store."""
from __future__ import annotations

import copy
import json
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.modules.encyclopedia.services.guide_shared_route_contract import (
    GuideRouteContractError,
)
from tools.atlas_guide_candidate_store import (
    publish_candidate, rollback_candidate, selected_candidate,
    read_selected_preview, read_selected_route, list_selected_preview_routes,
    read_selected_step,
)
from tools.atlas_guide_importer import prepare_preview
from tools.atlas_guide_pipeline import main


def candidate(*, step_title: str = "Départ") -> dict:
    source = {
        "schema_version": 1, "rights_verified": True,
        "reference_verified": True, "complete": True,
        "guides": [{
            "guide_id": 99, "title": "Guide exemple",
            "steps": [{
                "source_step_id": "a", "title": step_title,
                "actions": [{
                    "action_id": "talk", "kind": "talk", "text": "Parler au PNJ",
                }],
            }],
        }],
    }
    return prepare_preview(source, expected_guides=1, expected_steps=1)


class CandidateStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "candidates"
        self.preview = candidate()

    def test_publish_is_atomic_and_not_a_runtime_install(self) -> None:
        before = copy.deepcopy(self.preview)
        result = publish_candidate(self.preview, root=self.root)
        self.assertEqual(before, self.preview)
        self.assertFalse(result["certified"])
        self.assertFalse(result["runtime_activation"])
        self.assertEqual(result["status"], "CANDIDATE_STORED_NOT_ACTIVE")
        sha = result["candidate_sha256"]
        self.assertEqual(selected_candidate(self.root), sha)
        path = self.root / "generations" / (sha + ".json")
        self.assertEqual(json.loads(path.read_text()), self.preview)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         [".atlas-guide-candidates-v1.json", "generations", "selected.json"])
        self.assertFalse((self.root / "data").exists())

    def test_nonfinite_candidate_metadata_cannot_create_store(self) -> None:
        altered = copy.deepcopy(self.preview)
        altered["routes"][0]["source_guide_metadata"]["priority"] = float("inf")
        with self.assertRaisesRegex(GuideRouteContractError, "non-JSON-compatible"):
            publish_candidate(altered, root=self.root)
        self.assertFalse(self.root.exists())

    def test_pinned_candidate_preview_is_read_only_and_exact(self) -> None:
        published = publish_candidate(self.preview, root=self.root)
        digest = published["candidate_sha256"]
        before = sorted(str(path.relative_to(self.root))
                        for path in self.root.rglob("*"))
        preview = read_selected_preview(root=self.root, expected_selected=digest)
        self.assertEqual(preview, self.preview)
        self.assertFalse(preview["certified"])
        self.assertEqual(preview["mode"], "DRY_RUN_ONLY")
        self.assertEqual(
            before, sorted(str(path.relative_to(self.root))
                           for path in self.root.rglob("*"))
        )
        self.assertFalse((self.root / ".writer.lock").exists())
        self.assertFalse((self.root / "data").exists())

    def test_pinned_route_isolated_from_mutation_and_never_activates(self) -> None:
        receipt = publish_candidate(self.preview, root=self.root)
        digest = receipt["candidate_sha256"]
        source_route = self.preview["routes"][0]
        route = read_selected_route(
            root=self.root, expected_selected=digest, route_id="source_guide:99",
        )
        self.assertEqual(route, source_route)
        self.assertEqual(route["source_compliance"], "NOT_CERTIFIED")
        self.assertFalse(route["manual_preview"])
        route["steps"][0]["manual_title"] = "MUTATED BY CALLER"
        route["steps"][0]["manual_sections"]["now"][0]["text"] = "MUTATED"
        reread = read_selected_route(
            root=self.root, expected_selected=digest, route_id="source_guide:99",
        )
        self.assertEqual(reread, source_route)
        self.assertNotIn("MUTATED", str(reread))
        self.assertEqual(selected_candidate(self.root), digest)

    def test_missing_or_mismatched_preview_identity_never_falls_back(self) -> None:
        self.assertFalse(self.root.exists())
        with self.assertRaises(GuideRouteContractError):
            read_selected_preview(root=self.root, expected_selected="1" * 64)
        self.assertFalse(self.root.exists())
        receipt = publish_candidate(self.preview, root=self.root)
        digest = receipt["candidate_sha256"]
        for expected in ("NONE", "0" * 64, "2" * 64, "", 5):
            with self.subTest(expected=expected):
                with self.assertRaises(GuideRouteContractError):
                    read_selected_preview(
                        root=self.root, expected_selected=expected
                    )
        for route_id in ("", "99", "source_guide:404", None, 99):
            with self.subTest(route_id=route_id):
                with self.assertRaises(GuideRouteContractError):
                    read_selected_route(
                        root=self.root, expected_selected=digest,
                        route_id=route_id,
                    )
        self.assertEqual(selected_candidate(self.root), digest)

    def test_staged_catalogue_summary_is_minimal_and_non_active(self) -> None:
        published = publish_candidate(self.preview, root=self.root)
        digest = published["candidate_sha256"]
        summary = list_selected_preview_routes(
            root=self.root, expected_selected=digest
        )
        self.assertEqual(summary["status"], "STAGED_PREVIEW_ONLY")
        self.assertFalse(summary["certified"])
        self.assertFalse(summary["runtime_activation"])
        self.assertEqual(summary["candidate_sha256"], digest)
        self.assertEqual(summary["source_sha256"], self.preview["source_sha256"])
        self.assertEqual(summary["route_count"], 1)
        self.assertEqual(summary["routes"], [{
            "id": "source_guide:99", "title": "Guide exemple",
            "step_count": 1, "action_count": 1,
        }])
        self.assertNotIn("manual_sections", str(summary))
        self.assertEqual(selected_candidate(self.root), digest)

    def test_staged_catalogue_preserves_full_95_guide_order(self) -> None:
        source = {
            "schema_version": 1, "rights_verified": True,
            "reference_verified": True, "complete": True,
            "guides": [
                {
                    "guide_id": f"fictional-{number:03}",
                    "title": f"Fictitious route {number:03}",
                    "steps": [{
                        "source_step_id": "entry", "title": "Départ",
                        "actions": [{
                            "action_id": "talk", "kind": "talk",
                            "text": "Parler au PNJ fictif",
                        }],
                    }],
                }
                for number in range(1, 96)
            ],
        }
        preview = prepare_preview(
            source, expected_guides=95, expected_steps=95,
        )
        published = publish_candidate(preview, root=self.root)
        digest = published["candidate_sha256"]
        summary = list_selected_preview_routes(
            root=self.root, expected_selected=digest
        )
        self.assertEqual(summary["route_count"], 95)
        self.assertEqual(
            [row["id"] for row in summary["routes"]],
            [f"source_guide:fictional-{number:03}"
             for number in range(1, 96)],
        )
        self.assertTrue(all(
            row["step_count"] == 1 and row["action_count"] == 1
            for row in summary["routes"]
        ))
        last = read_selected_route(
            root=self.root, expected_selected=digest,
            route_id="source_guide:fictional-095",
        )
        self.assertEqual(last["steps"][0]["source_step_id"], "entry")
        self.assertEqual(last["steps"][0]["manual_title"], "Départ")
        self.assertEqual(
            len(last["steps"][0]["manual_sections"]["now"]), 1,
        )
        self.assertFalse((self.root / "data").exists())

    def test_staged_card_identity_does_not_shift_when_prior_step_inserted(self):
        source = {
            "schema_version": 1, "rights_verified": True,
            "reference_verified": True, "complete": True,
            "guides": [{
                "guide_id": "fictional-route", "title": "Fictional",
                "steps": [
                    {"source_step_id": "A", "title": "First", "actions": [
                        {"action_id": "talk", "kind": "talk", "text": "PNJ A"},
                    ]},
                    {"source_step_id": "B", "title": "Second", "actions": [
                        {"action_id": "talk", "kind": "talk", "text": "PNJ B"},
                    ]},
                ],
            }],
        }
        preview1 = prepare_preview(source, expected_guides=1, expected_steps=2)
        first = publish_candidate(preview1, root=self.root)
        old_digest = first["candidate_sha256"]
        stage_id = "source:fictional-route:B"
        original = read_selected_step(
            root=self.root, expected_selected=old_digest,
            route_id="source_guide:fictional-route", stage_id=stage_id,
        )
        self.assertEqual(original["manual_title"], "Second")
        self.assertEqual(original["index"], 2)
        altered = copy.deepcopy(source)
        altered["guides"][0]["steps"].insert(0, {
            "source_step_id": "inserted", "title": "Inserted",
            "actions": [{"action_id": "talk", "kind": "talk", "text": "PNJ X"}],
        })
        preview2 = prepare_preview(altered, expected_guides=1, expected_steps=3)
        second = publish_candidate(
            preview2, root=self.root, expected_selected=old_digest,
        )
        new_digest = second["candidate_sha256"]
        with self.assertRaisesRegex(GuideRouteContractError, "stale"):
            read_selected_step(
                root=self.root, expected_selected=old_digest,
                route_id="source_guide:fictional-route", stage_id=stage_id,
            )
        current = read_selected_step(
            root=self.root, expected_selected=new_digest,
            route_id="source_guide:fictional-route", stage_id=stage_id,
        )
        self.assertEqual(current["index"], 3)
        self.assertEqual(current["manual_stage_id"], original["manual_stage_id"])
        self.assertEqual(current["manual_title"], original["manual_title"])

    def test_staged_card_requires_exact_identity_and_is_not_persistent(self):
        receipt = publish_candidate(self.preview, root=self.root)
        digest = receipt["candidate_sha256"]
        for bad in ("", "a", "source:99:not-found", None, 2):
            with self.subTest(bad=bad):
                with self.assertRaises(GuideRouteContractError):
                    read_selected_step(
                        root=self.root, expected_selected=digest,
                        route_id="source_guide:99", stage_id=bad,
                    )
        card = read_selected_step(
            root=self.root, expected_selected=digest,
            route_id="source_guide:99", stage_id="source:99:a",
        )
        self.assertEqual(card["manual_stage_id"], "source:99:a")
        card["manual_sections"]["now"][0]["text"] = "CHANGED"
        again = read_selected_step(
            root=self.root, expected_selected=digest,
            route_id="source_guide:99", stage_id="source:99:a",
        )
        self.assertNotIn("CHANGED", str(again))
        self.assertEqual(selected_candidate(self.root), digest)

    def test_cli_preview_list_route_and_step_are_read_only(self):
        staged = publish_candidate(self.preview, root=self.root)
        digest = staged["candidate_sha256"]
        cases = (
            (["--list"], "routes", "source_guide:99"),
            (["--route-id", "source_guide:99"], "route", "source_guide:99"),
            (["--route-id", "source_guide:99",
              "--stage-id", "source:99:a"], "card", "source:99:a"),
        )
        previous_names = sorted(str(p.relative_to(self.root))
                                for p in self.root.rglob("*"))
        for args, key, expected_id in cases:
            with self.subTest(args=args):
                buffer = StringIO()
                with redirect_stdout(buffer):
                    code = main([
                        "--preview-root", str(self.root),
                        "--expected-selected", digest,
                        *args,
                    ])
                self.assertEqual(code, 0)
                result = json.loads(buffer.getvalue())
                self.assertEqual(result["status"], "STAGED_PREVIEW_ONLY")
                self.assertFalse(result["certified"])
                self.assertFalse(result["runtime_activation"])
                if key == "routes":
                    self.assertEqual(result[key][0]["id"], expected_id)
                    self.assertNotIn("manual_sections", buffer.getvalue())
                elif key == "route":
                    self.assertEqual(result[key]["id"], expected_id)
                else:
                    self.assertEqual(result[key]["manual_stage_id"], expected_id)
        self.assertEqual(
            sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*")),
            previous_names,
        )
        self.assertEqual(selected_candidate(self.root), digest)

    def test_cli_refuses_stale_ambiguous_and_missing_preview_without_writes(self):
        buffer = StringIO()
        with redirect_stdout(StringIO()), redirect_stderr(buffer):
            code = main([
                "--preview-root", str(self.root),
                "--expected-selected", "a" * 64, "--list",
            ])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(buffer.getvalue())["status"], "PREVIEW_BLOCKED")
        self.assertFalse(self.root.exists())
        staged = publish_candidate(self.preview, root=self.root)
        digest = staged["candidate_sha256"]
        for options in (
            ["--expected-selected", "b" * 64, "--list"],
            ["--expected-selected", digest,
             "--route-id", "source_guide:missing"],
            ["--expected-selected", digest, "--route-id", "source_guide:99",
             "--stage-id", "source:99:missing"],
        ):
            with self.subTest(options=options):
                output, error = StringIO(), StringIO()
                with redirect_stdout(output), redirect_stderr(error):
                    code = main(["--preview-root", str(self.root), *options])
                self.assertEqual(code, 2)
                self.assertFalse(output.getvalue())
                self.assertFalse(json.loads(error.getvalue())["certified"])
                self.assertEqual(selected_candidate(self.root), digest)

    def test_two_guides_with_identical_step_names_keep_progress_isolated(self):
        from app.modules.encyclopedia.services.guide_progress_service import (
            GuideProgressService,
        )
        source = {
            "schema_version": 1, "rights_verified": True,
            "reference_verified": True, "complete": True,
            "guides": [
                {
                    "guide_id": guide_id, "title": f"Fictitious {guide_id}",
                    "steps": [{
                        "source_step_id": "same-step",
                        "title": "Same title",
                        "actions": [{
                            "action_id": "same-action", "kind": "talk",
                            "text": "Speak to a fictional NPC",
                        }],
                    }],
                }
                for guide_id in ("fictional-left", "fictional-right")
            ],
        }
        preview = prepare_preview(
            source, expected_guides=2, expected_steps=2,
        )
        sha = publish_candidate(preview, root=self.root)["candidate_sha256"]
        left = read_selected_route(
            root=self.root, expected_selected=sha,
            route_id="source_guide:fictional-left",
        )
        right = read_selected_route(
            root=self.root, expected_selected=sha,
            route_id="source_guide:fictional-right",
        )
        lkey = left["steps"][0]["manual_stage_id"]
        rkey = right["steps"][0]["manual_stage_id"]
        self.assertNotEqual(lkey, rkey)
        self.assertEqual(lkey, "source:fictional-left:same-step")
        self.assertEqual(rkey, "source:fictional-right:same-step")
        progress = GuideProgressService(Path(self.temp.name) / "fake_progress.json")
        progress.set_manual_step_completed(
            "character:1", left["id"], lkey, True,
        )
        self.assertTrue(progress.is_manual_step_completed(
            "character:1", left["id"], lkey,
        ))
        self.assertFalse(progress.is_manual_step_completed(
            "character:1", right["id"], rkey,
        ))
        self.assertFalse(progress.is_manual_step_completed(
            "character:2", left["id"], lkey,
        ))
        reloaded = GuideProgressService(Path(self.temp.name) / "fake_progress.json")
        self.assertFalse(reloaded.is_manual_step_completed(
            "character:1", right["id"], rkey,
        ))
        self.assertEqual(selected_candidate(self.root), sha)

    def test_idempotent_same_selection(self) -> None:
        first = publish_candidate(self.preview, root=self.root)
        second = publish_candidate(
            self.preview, root=self.root, expected_selected=first["candidate_sha256"]
        )
        self.assertEqual(first["candidate_sha256"], second["candidate_sha256"])
        self.assertEqual(len(list((self.root / "generations").iterdir())), 1)

    def test_stale_cas_does_not_override_candidate(self) -> None:
        first = publish_candidate(self.preview, root=self.root)
        changed = candidate(step_title="Nouveau texte")
        with self.assertRaisesRegex(GuideRouteContractError, "stale"):
            publish_candidate(changed, root=self.root)
        self.assertEqual(selected_candidate(self.root), first["candidate_sha256"])

    def test_preview_rejects_stale_selection_after_publish_or_rollback(self) -> None:
        first = publish_candidate(self.preview, root=self.root)
        old_digest = first["candidate_sha256"]
        second = publish_candidate(
            candidate(step_title="Nouvelle version"),
            root=self.root, expected_selected=old_digest,
        )
        new_digest = second["candidate_sha256"]
        with self.assertRaisesRegex(GuideRouteContractError, "stale"):
            read_selected_preview(root=self.root, expected_selected=old_digest)
        self.assertEqual(
            read_selected_route(root=self.root, expected_selected=new_digest,
                                route_id="source_guide:99")["steps"][0]["manual_title"],
            "Nouvelle version",
        )
        rollback_candidate(root=self.root, expected_selected=new_digest,
                           restore_sha256=old_digest)
        with self.assertRaisesRegex(GuideRouteContractError, "stale"):
            read_selected_route(root=self.root, expected_selected=new_digest,
                                route_id="source_guide:99")
        self.assertEqual(
            read_selected_route(root=self.root, expected_selected=old_digest,
                                route_id="source_guide:99")["steps"][0]["manual_title"],
            "Départ",
        )

    def test_preview_checks_hash_and_rejects_tampering(self) -> None:
        result = publish_candidate(self.preview, root=self.root)
        digest = result["candidate_sha256"]
        generation = self.root / "generations" / (digest + ".json")
        generation.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(GuideRouteContractError, "SHA mismatch"):
            read_selected_preview(root=self.root, expected_selected=digest)
        with self.assertRaisesRegex(GuideRouteContractError, "SHA mismatch"):
            read_selected_route(
                root=self.root, expected_selected=digest,
                route_id="source_guide:99",
            )

    def test_preview_reuses_hash_verified_bytes_without_reopen(self) -> None:
        result = publish_candidate(self.preview, root=self.root)
        digest = result["candidate_sha256"]
        generation = self.root / "generations" / (digest + ".json")
        original_read_text = Path.read_text

        def reject_generation_text_read(path, *args, **kwargs):
            if path == generation:
                self.fail("selected preview reopened the candidate after hashing")
            return original_read_text(path, *args, **kwargs)

        with patch.object(Path, "read_text", reject_generation_text_read):
            self.assertEqual(
                read_selected_preview(root=self.root, expected_selected=digest),
                self.preview,
            )
            self.assertEqual(
                read_selected_route(
                    root=self.root, expected_selected=digest,
                    route_id="source_guide:99",
                )["steps"][0]["manual_title"],
                "Départ",
            )

    def test_preview_detects_pointer_change_during_generation_read(self) -> None:
        first = publish_candidate(self.preview, root=self.root)
        old_digest = first["candidate_sha256"]
        second = publish_candidate(
            candidate(step_title="Autre génération"),
            root=self.root, expected_selected=old_digest,
        )
        new_digest = second["candidate_sha256"]
        rollback_candidate(root=self.root, expected_selected=new_digest,
                           restore_sha256=old_digest)
        from tools import atlas_guide_candidate_store as store

        original = store._verify_generation
        def switch_during_read(root, digest):
            parsed = original(root, digest)
            (self.root / "selected.json").write_text(json.dumps({
                "format": "atlas-guide-candidate-store/v1",
                "candidate_sha256": new_digest,
                "runtime_activation": False,
            }), encoding="utf-8")
            return parsed

        with patch.object(store, "_verify_generation", side_effect=switch_during_read):
            with self.assertRaisesRegex(GuideRouteContractError, "changed during preview"):
                read_selected_preview(root=self.root, expected_selected=old_digest)
        self.assertEqual(selected_candidate(self.root), new_digest)
        rollback_candidate(root=self.root, expected_selected=new_digest,
                           restore_sha256=old_digest)
        with patch.object(store, "_verify_generation", side_effect=switch_during_read):
            with self.assertRaisesRegex(GuideRouteContractError, "changed during lookup"):
                selected_candidate(self.root)
        self.assertEqual(selected_candidate(self.root), new_digest)

    def test_candidate_reads_reject_root_marker_changed_during_verification(self) -> None:
        from tools import atlas_guide_candidate_store as store

        receipt = publish_candidate(self.preview, root=self.root)
        digest = receipt["candidate_sha256"]
        marker = self.root / store._ROOT_MARKER
        original_marker = marker.read_bytes()
        original_verify = store._verify_generation

        def change_marker(root, digest):
            parsed = original_verify(root, digest)
            marker.write_text("{}", encoding="utf-8")
            return parsed

        for read in (
            lambda: selected_candidate(self.root),
            lambda: read_selected_preview(root=self.root, expected_selected=digest),
        ):
            marker.write_bytes(original_marker)
            with patch.object(store, "_verify_generation", side_effect=change_marker):
                with self.assertRaisesRegex(GuideRouteContractError, "candidate directory marker"):
                    read()
        marker.write_bytes(original_marker)
        self.assertEqual(selected_candidate(self.root), digest)

    def test_rollback_previous_generation_with_cas(self) -> None:
        first = publish_candidate(self.preview, root=self.root)
        next_preview = candidate(step_title="Modifié")
        second = publish_candidate(
            next_preview, root=self.root, expected_selected=first["candidate_sha256"]
        )
        rollback = rollback_candidate(
            root=self.root, expected_selected=second["candidate_sha256"],
            restore_sha256=first["candidate_sha256"],
        )
        self.assertFalse(rollback["certified"])
        self.assertEqual(selected_candidate(self.root), first["candidate_sha256"])
        self.assertEqual(len(list((self.root / "generations").iterdir())), 2)
        with self.assertRaisesRegex(GuideRouteContractError, "stale"):
            rollback_candidate(
                root=self.root, expected_selected=second["candidate_sha256"]
            )

    def test_rollback_to_no_selection_is_not_an_install(self) -> None:
        existing = publish_candidate(self.preview, root=self.root)
        result = rollback_candidate(
            root=self.root, expected_selected=existing["candidate_sha256"]
        )
        self.assertEqual(result["candidate_sha256"], "NONE")
        self.assertEqual(selected_candidate(self.root), "NONE")

    def test_concurrent_lock_blocks_without_mutation(self) -> None:
        first = publish_candidate(self.preview, root=self.root)
        lock = self.root / ".writer.lock"
        lock.mkdir()
        try:
            with self.assertRaisesRegex(GuideRouteContractError, "concurrent"):
                publish_candidate(
                    self.preview, root=self.root, expected_selected=first["candidate_sha256"]
                )
            self.assertEqual(selected_candidate(self.root), first["candidate_sha256"])
        finally:
            lock.rmdir()

    def test_crash_on_pointer_replace_preserves_previous_selection(self) -> None:
        first = publish_candidate(self.preview, root=self.root)
        revised = candidate(step_title="Second version")
        with patch("tools.atlas_guide_candidate_store.os.replace", side_effect=OSError("disk fault")):
            with self.assertRaisesRegex(OSError, "disk fault"):
                publish_candidate(
                    revised, root=self.root, expected_selected=first["candidate_sha256"]
                )
        self.assertEqual(selected_candidate(self.root), first["candidate_sha256"])
        self.assertFalse((self.root / ".writer.lock").exists())
        result = publish_candidate(
            revised, root=self.root, expected_selected=first["candidate_sha256"]
        )
        self.assertNotEqual(result["candidate_sha256"], first["candidate_sha256"])

    def test_corrupted_post_write_pointer_restores_previous_selection(self) -> None:
        from tools import atlas_guide_candidate_store as store

        first = publish_candidate(self.preview, root=self.root)
        previous = first["candidate_sha256"]
        real_atomic = store._atomic_file
        injected = False

        def corrupt_once(path, contents):
            nonlocal injected
            real_atomic(path, contents)
            if path.name == "selected.json" and not injected:
                injected = True
                path.write_text('{"invalid": true}', encoding="utf-8")

        with patch.object(store, "_atomic_file", side_effect=corrupt_once):
            with self.assertRaisesRegex(
                GuideRouteContractError, "post-write verification failed; previous selection restored"
            ):
                publish_candidate(
                    candidate(step_title="Après panne de pointeur"),
                    root=self.root, expected_selected=previous,
                )
        self.assertTrue(injected)
        self.assertEqual(selected_candidate(self.root), previous)
        self.assertFalse((self.root / ".writer.lock").exists())
        # The same new generation is retryable after its pointer was rolled back.
        retry = publish_candidate(
            candidate(step_title="Après panne de pointeur"),
            root=self.root, expected_selected=previous,
        )
        self.assertEqual(selected_candidate(self.root), retry["candidate_sha256"])

    def test_corrupted_post_write_generation_keeps_previous_selection(self) -> None:
        from tools import atlas_guide_candidate_store as store

        first = publish_candidate(self.preview, root=self.root)
        previous = first["candidate_sha256"]
        real_atomic = store._atomic_file
        injected = False

        def tamper_generation_after_selection(path, contents):
            nonlocal injected
            real_atomic(path, contents)
            if path.name == "selected.json" and not injected:
                injected = True
                new_digest = json.loads(contents)["candidate_sha256"]
                (self.root / "generations" / (new_digest + ".json")).write_bytes(b"tampered")

        with patch.object(store, "_atomic_file", side_effect=tamper_generation_after_selection):
            with self.assertRaisesRegex(
                GuideRouteContractError, "post-write verification failed; previous selection restored"
            ):
                publish_candidate(
                    candidate(step_title="Après panne de génération"),
                    root=self.root, expected_selected=previous,
                )
        self.assertTrue(injected)
        self.assertEqual(selected_candidate(self.root), previous)
        self.assertFalse((self.root / ".writer.lock").exists())

    def test_publish_recovers_when_replace_commits_then_raises(self) -> None:
        from tools import atlas_guide_candidate_store as store

        initial = publish_candidate(self.preview, root=self.root)
        previous = initial["candidate_sha256"]
        real_replace = store.os.replace
        injected = False

        def replace_then_fail(src, dst):
            nonlocal injected
            real_replace(src, dst)
            if Path(dst).name == "selected.json" and not injected:
                injected = True
                raise OSError("synthetic post-commit error")

        with patch.object(store.os, "replace", side_effect=replace_then_fail):
            with self.assertRaisesRegex(
                GuideRouteContractError, "previous selection restored"
            ):
                publish_candidate(
                    candidate(step_title="Publication incertaine"),
                    root=self.root, expected_selected=previous,
                )
        self.assertTrue(injected)
        self.assertEqual(selected_candidate(self.root), previous)
        self.assertFalse((self.root / ".writer.lock").exists())

    def test_rollback_corrupted_post_write_pointer_restores_current(self) -> None:
        from tools import atlas_guide_candidate_store as store

        first = publish_candidate(self.preview, root=self.root)
        second = publish_candidate(
            candidate(step_title="Seconde génération"),
            root=self.root, expected_selected=first["candidate_sha256"],
        )
        active = second["candidate_sha256"]
        real_atomic = store._atomic_file
        injected = False

        def corrupt_rollback_pointer(path, contents):
            nonlocal injected
            real_atomic(path, contents)
            if path.name == "selected.json" and not injected:
                injected = True
                path.write_text('{"wrong": true}', encoding="utf-8")

        with patch.object(store, "_atomic_file", side_effect=corrupt_rollback_pointer):
            with self.assertRaisesRegex(
                GuideRouteContractError,
                "rollback verification failed; original selection restored",
            ):
                rollback_candidate(
                    root=self.root, expected_selected=active,
                    restore_sha256=first["candidate_sha256"],
                )
        self.assertTrue(injected)
        self.assertEqual(selected_candidate(self.root), active)
        self.assertFalse((self.root / ".writer.lock").exists())
        result = rollback_candidate(
            root=self.root, expected_selected=active,
            restore_sha256=first["candidate_sha256"],
        )
        self.assertEqual(selected_candidate(self.root), result["candidate_sha256"])

    def test_rollback_recovers_when_replace_commits_then_raises(self) -> None:
        from tools import atlas_guide_candidate_store as store

        first = publish_candidate(self.preview, root=self.root)
        second = publish_candidate(
            candidate(step_title="Nouvelle génération"),
            root=self.root, expected_selected=first["candidate_sha256"],
        )
        active = second["candidate_sha256"]
        real_replace = store.os.replace
        injected = False

        def replace_then_fail(src, dst):
            nonlocal injected
            real_replace(src, dst)
            if Path(dst).name == "selected.json" and not injected:
                injected = True
                raise OSError("synthetic rollback post-commit error")

        with patch.object(store.os, "replace", side_effect=replace_then_fail):
            with self.assertRaisesRegex(
                GuideRouteContractError,
                "rollback verification failed; original selection restored",
            ):
                rollback_candidate(
                    root=self.root, expected_selected=active,
                    restore_sha256=first["candidate_sha256"],
                )
        self.assertTrue(injected)
        self.assertEqual(selected_candidate(self.root), active)
        self.assertFalse((self.root / ".writer.lock").exists())

    def test_rollback_unrecoverable_error_requires_manual_review(self) -> None:
        from tools import atlas_guide_candidate_store as store

        first = publish_candidate(self.preview, root=self.root)
        second = publish_candidate(
            candidate(step_title="Deuxième génération"),
            root=self.root, expected_selected=first["candidate_sha256"],
        )
        current = second["candidate_sha256"]
        real_atomic = store._atomic_file
        writes = 0

        def corrupt_then_fail_recovery(path, contents):
            nonlocal writes
            if path.name != "selected.json":
                return real_atomic(path, contents)
            writes += 1
            if writes == 1:
                real_atomic(path, contents)
                path.write_text('{"damaged": true}', encoding="utf-8")
                return
            raise OSError("synthetic persistent disk failure")

        with patch.object(store, "_atomic_file", side_effect=corrupt_then_fail_recovery):
            with self.assertRaisesRegex(
                GuideRouteContractError, "manual review required"
            ):
                rollback_candidate(
                    root=self.root, expected_selected=current,
                    restore_sha256=first["candidate_sha256"],
                )
        self.assertEqual(writes, 2)
        # Neither the requested rollback nor a successful recovery is claimed.
        with self.assertRaises(GuideRouteContractError):
            selected_candidate(self.root)
        self.assertFalse((self.root / ".writer.lock").exists())

    def test_generation_validation_parses_the_exact_hashed_bytes(self) -> None:
        first = publish_candidate(self.preview, root=self.root)
        digest = first["candidate_sha256"]
        generation = self.root / "generations" / (digest + ".json")
        original_read_text = Path.read_text

        def forbid_reopening_generation(path, *args, **kwargs):
            if path == generation:
                self.fail("generation re-opened after SHA-256 validation")
            return original_read_text(path, *args, **kwargs)

        with patch.object(Path, "read_text", forbid_reopening_generation):
            self.assertEqual(selected_candidate(self.root), digest)
            self.assertEqual(
                publish_candidate(
                    self.preview, root=self.root, expected_selected=digest
                )["candidate_sha256"], digest
            )
            self.assertEqual(
                rollback_candidate(
                    root=self.root, expected_selected=digest,
                    restore_sha256=digest,
                )["candidate_sha256"], digest
            )

    def test_tampered_immutable_generation_is_rejected(self) -> None:
        first = publish_candidate(self.preview, root=self.root)
        path = self.root / "generations" / (first["candidate_sha256"] + ".json")
        path.write_text("{}")
        with self.assertRaisesRegex(GuideRouteContractError, "SHA mismatch"):
            selected_candidate(self.root)
        with self.assertRaises(GuideRouteContractError):
            rollback_candidate(root=self.root, expected_selected=first["candidate_sha256"])

    def test_selected_pointer_rejects_duplicate_keys_and_nonfinite_values(self) -> None:
        first = publish_candidate(self.preview, root=self.root)
        selected = self.root / "selected.json"
        original = selected.read_text(encoding="utf-8")
        for entry in (
            f'"candidate_sha256": "{first["candidate_sha256"]}"',
            '"extra": NaN',
            '"extra": Infinity',
            '"extra": -Infinity',
            '"extra": 1e9999',
        ):
            with self.subTest(entry=entry):
                malformed = original.rstrip()[:-1] + ", " + entry + "}\n"
                selected.write_text(malformed, encoding="utf-8")
                with self.assertRaisesRegex(
                    GuideRouteContractError, "invalid store file"
                ):
                    selected_candidate(self.root)
                selected.write_text(original, encoding="utf-8")
                self.assertEqual(
                    selected_candidate(self.root), first["candidate_sha256"]
                )

    def test_content_addressed_generation_rejects_ambiguous_json(self) -> None:
        import hashlib

        first = publish_candidate(self.preview, root=self.root)
        generation = self.root / "generations" / (first["candidate_sha256"] + ".json")
        original = generation.read_text(encoding="utf-8")
        pointer = self.root / "selected.json"
        for entry in (
            '"guide_count": 1',
            '"extra": NaN',
            '"extra": 1e9999',
        ):
            with self.subTest(entry=entry):
                # Even an attacker who recomputes the filename digest must
                # not get a valid candidate from ambiguous JSON content.
                malformed = original.rstrip()[:-1] + ", " + entry + "}\n"
                digest = hashlib.sha256(malformed.encode("utf-8")).hexdigest()
                (self.root / "generations" / (digest + ".json")).write_bytes(
                    malformed.encode("utf-8")
                )
                pointer.write_text(json.dumps({
                    "format": "atlas-guide-candidate-store/v1",
                    "candidate_sha256": digest,
                    "runtime_activation": False,
                }), encoding="utf-8")
                with self.assertRaisesRegex(
                    GuideRouteContractError, "invalid store file"
                ):
                    selected_candidate(self.root)

    def test_partial_candidate_must_obey_both_declared_limits(self) -> None:
        # An API caller can mutate preview metadata without using importer CLI.
        source = {
            "schema_version": 1, "rights_verified": True,
            "reference_verified": True, "complete": False,
            "guides": [
                {"guide_id": str(i), "title": f"Fictional guide {i}",
                 "steps": [{
                     "source_step_id": "one", "title": "Fictional stage",
                     "actions": [{"action_id": "talk", "kind": "talk",
                                  "text": "Synthetic action"}],
                 }]}
                for i in (1, 2)
            ],
        }
        partial = prepare_preview(
            source, expected_guides=3, expected_steps=3, partial=True
        )
        for field in ("expected_guide_count", "expected_step_count"):
            forged = copy.deepcopy(partial)
            forged[field] = 1
            with self.subTest(field=field), self.assertRaisesRegex(
                GuideRouteContractError, "partial candidate exceeds"
            ):
                publish_candidate(forged, root=self.root)
            self.assertFalse(self.root.exists())
        accepted = publish_candidate(partial, root=self.root)
        self.assertEqual(selected_candidate(self.root), accepted["candidate_sha256"])
        self.assertFalse(accepted["certified"])

    def test_all_zero_digests_never_count_as_source_or_selection(self) -> None:
        forged = copy.deepcopy(self.preview)
        forged["source_sha256"] = "0" * 64
        with self.assertRaisesRegex(GuideRouteContractError, "source SHA-256"):
            publish_candidate(forged, root=self.root)
        self.assertFalse(self.root.exists())

        original = publish_candidate(self.preview, root=self.root)
        digest = original["candidate_sha256"]
        with self.assertRaisesRegex(GuideRouteContractError, "restore_sha256"):
            rollback_candidate(
                root=self.root, expected_selected=digest,
                restore_sha256="0" * 64,
            )
        self.assertEqual(selected_candidate(self.root), digest)

        selection = self.root / "selected.json"
        prior = selection.read_text(encoding="utf-8")
        selection.write_text(json.dumps({
            "format": "atlas-guide-candidate-store/v1",
            "candidate_sha256": "0" * 64,
            "runtime_activation": False,
        }), encoding="utf-8")
        with self.assertRaisesRegex(GuideRouteContractError, "selection"):
            selected_candidate(self.root)
        selection.write_text(prior, encoding="utf-8")
        self.assertEqual(selected_candidate(self.root), digest)

    def test_staging_rejects_undeclared_preview_metadata(self) -> None:
        # A forged flag must never travel inside a v1 immutable candidate.
        for field, value in (
            ("runtime_activation", True),
            ("certification_status", "CERTIFIED"),
            ("trusted_source", True),
        ):
            bad = copy.deepcopy(self.preview)
            bad[field] = value
            with self.subTest(field=field), self.assertRaisesRegex(
                GuideRouteContractError, "unexpected/missing candidate preview fields"
            ):
                publish_candidate(bad, root=self.root)
            self.assertFalse(self.root.exists())

    def test_candidate_root_marker_requires_literal_false_in_reads_and_writes(self) -> None:
        from tools import atlas_guide_candidate_store as store

        receipt = publish_candidate(self.preview, root=self.root)
        digest = receipt["candidate_sha256"]
        marker = self.root / store._ROOT_MARKER
        original = marker.read_bytes()
        pointer = (self.root / "selected.json").read_bytes()
        for value in (0, 0.0):
            with self.subTest(value=value):
                payload = json.loads(original)
                payload["runtime_activation"] = value
                marker.write_text(json.dumps(payload), encoding="utf-8")
                for operation in (
                    lambda: selected_candidate(self.root),
                    lambda: read_selected_preview(root=self.root, expected_selected=digest),
                    lambda: publish_candidate(
                        self.preview, root=self.root, expected_selected=digest,
                    ),
                    lambda: rollback_candidate(root=self.root, expected_selected=digest),
                ):
                    with self.assertRaisesRegex(GuideRouteContractError, "candidate directory marker"):
                        operation()
                self.assertEqual((self.root / "selected.json").read_bytes(), pointer)
                self.assertFalse((self.root / ".writer.lock").exists())
        marker.write_bytes(original)
        self.assertEqual(selected_candidate(self.root), digest)

    def test_selected_metadata_cannot_claim_extra_status(self) -> None:
        record = publish_candidate(self.preview, root=self.root)
        selected = self.root / "selected.json"
        original = json.loads(selected.read_text(encoding="utf-8"))
        for field, value in (
            ("certified", True),
            ("runtime_activation_claim", True),
            ("source_rights_verified", True),
        ):
            forged = dict(original)
            forged[field] = value
            selected.write_text(json.dumps(forged), encoding="utf-8")
            with self.subTest(field=field), self.assertRaisesRegex(
                GuideRouteContractError, "invalid selection marker"
            ):
                selected_candidate(self.root)
        selected.write_text(json.dumps(original), encoding="utf-8")
        self.assertEqual(selected_candidate(self.root), record["candidate_sha256"])

    def test_incomplete_or_fake_certificate_is_rejected(self) -> None:
        for field, value in (("certified", True), ("mode", "APPLY"),
                             ("guide_count", 123), ("status", "CERTIFIED")):
            malformed = copy.deepcopy(self.preview)
            malformed[field] = value
            with self.subTest(field=field), self.assertRaises(GuideRouteContractError):
                publish_candidate(malformed, root=self.root)
        self.assertFalse(self.root.exists())

    def test_action_count_and_false_numeric_metadata_never_published(self) -> None:
        for field, value in (
            ("action_count", 999),
            ("action_count", True),
            ("step_count", True),
            ("guide_count", True),
            ("expected_guide_count", 0),
            ("expected_step_count", "1"),
            ("is_partial", "false"),
        ):
            malformed = copy.deepcopy(self.preview)
            malformed[field] = value
            with self.subTest(field=field, value=value), self.assertRaises(
                GuideRouteContractError
            ):
                publish_candidate(malformed, root=self.root)
        self.assertFalse(self.root.exists())

    def test_failed_atomic_generation_write_leaves_no_partial_named_file(self) -> None:
        with patch("tools.atlas_guide_candidate_store.os.replace",
                   side_effect=OSError("injected IO failure")):
            with self.assertRaisesRegex(OSError, "injected IO failure"):
                publish_candidate(self.preview, root=self.root)
        self.assertEqual(list((self.root / "generations").glob("*.json")), [])
        self.assertEqual(
            list((self.root / "generations").glob(".atlas-stage-*")), []
        )
        self.assertEqual(selected_candidate(self.root), "NONE")
        result = publish_candidate(self.preview, root=self.root)
        self.assertEqual(selected_candidate(self.root), result["candidate_sha256"])

    def test_selected_metadata_symlink_cannot_escape_store(self) -> None:
        first = publish_candidate(self.preview, root=self.root)
        selected = self.root / "selected.json"
        saved_content = selected.read_text(encoding="utf-8")
        outside = Path(self.temp.name) / "outside-sensitive.json"
        outside.write_text(saved_content, encoding="utf-8")
        selected.unlink()
        try:
            selected.symlink_to(outside)
        except OSError:
            self.skipTest("Windows symlinks unavailable to this test user")
        with self.assertRaisesRegex(GuideRouteContractError, "symlink"):
            publish_candidate(
                self.preview, root=self.root,
                expected_selected=first["candidate_sha256"],
            )
        self.assertEqual(outside.read_text(encoding="utf-8"), saved_content)

    def test_generation_directory_symlink_cannot_write_outside(self) -> None:
        self.root.mkdir()
        marker = self.root / ".atlas-guide-candidates-v1.json"
        marker.write_text(
            json.dumps({"format": "atlas-guide-candidate-store/v1",
                        "runtime_activation": False}),
            encoding="utf-8",
        )
        outside = Path(self.temp.name) / "unrelated-user-folder"
        outside.mkdir()
        try:
            (self.root / "generations").symlink_to(
                outside, target_is_directory=True
            )
        except OSError:
            self.skipTest("Windows directory symlinks unavailable to test user")
        with self.assertRaisesRegex(GuideRouteContractError, "symlink"):
            publish_candidate(self.preview, root=self.root)
        self.assertEqual(list(outside.iterdir()), [])

    def test_manual_title_cannot_diverge_from_source_title(self) -> None:
        altered = copy.deepcopy(self.preview)
        altered["routes"][0]["steps"][0]["manual_title"] = "Falsified UI title"
        with self.assertRaisesRegex(GuideRouteContractError, "stage title"):
            publish_candidate(altered, root=self.root)
        self.assertFalse(self.root.exists())

    def test_canonical_route_rebuild_blocks_forged_header_index_and_flags(self) -> None:
        for mutation in ("page_index", "guide_label", "manual_manifest",
                         "stage_source", "route_model", "extra_route_flag"):
            bad = copy.deepcopy(self.preview)
            route = bad["routes"][0]
            card = route["steps"][0]
            if mutation == "page_index":
                card["index"] = 800
            elif mutation == "guide_label":
                card["manual_chapter_label"] = "Fake alternate header"
            elif mutation == "manual_manifest":
                route["manual_manifest"] = True
            elif mutation == "stage_source":
                card["manual_source"] = False
            elif mutation == "route_model":
                route["route_model"] = "other_renderer"
            else:
                route["certified"] = True
            with self.subTest(mutation=mutation), self.assertRaisesRegex(
                GuideRouteContractError, "canonical source-to-UI projection"
            ):
                publish_candidate(bad, root=self.root)
        self.assertFalse(self.root.exists())

    def test_original_guide_metadata_must_remain_consistent(self) -> None:
        bad = copy.deepcopy(self.preview)
        bad["routes"][0]["source_guide_metadata"]["title"] = "Other title"
        with self.assertRaises(GuideRouteContractError):
            publish_candidate(bad, root=self.root)
        bad = copy.deepcopy(self.preview)
        bad["routes"][0]["source_guide_metadata"]["guide_id"] = 123
        with self.assertRaises(GuideRouteContractError):
            publish_candidate(bad, root=self.root)
        self.assertFalse(self.root.exists())

    def test_candidate_stage_identity_must_match_original_source(self) -> None:
        for change in ("stage", "chapter", "source_step", "missing_actions"):
            malformed = copy.deepcopy(self.preview)
            stage = malformed["routes"][0]["steps"][0]
            if change == "stage":
                stage["manual_stage_id"] = "source:99:wrong"
            elif change == "chapter":
                stage["manual_chapter_id"] = "different-route"
            elif change == "source_step":
                stage["manual_runtime_metadata"]["source_step"]["source_step_id"] = "wrong"
            else:
                stage["manual_runtime_metadata"]["source_step"]["actions"] = None
            with self.subTest(change=change), self.assertRaises(
                GuideRouteContractError
            ):
                publish_candidate(malformed, root=self.root)
        self.assertFalse(self.root.exists())

    def test_ui_projection_cannot_drop_rewrite_or_hide_source_action(self) -> None:
        for change in ("missing_row", "missing_line", "wrong_text",
                       "wrong_action_id", "wrong_source_action"):
            malformed = copy.deepcopy(self.preview)
            stage = malformed["routes"][0]["steps"][0]
            rows = stage["manual_sections"]["now"]
            if change == "missing_row":
                rows.clear()
            elif change == "missing_line":
                stage["manual_lines"].clear()
            elif change == "wrong_text":
                rows[0]["text"] = "Not in source"
                stage["manual_lines"][0]["text"] = "Not in source"
            elif change == "wrong_action_id":
                rows[0]["source_action_id"] = "rogue"
                stage["manual_lines"][0]["source_action_id"] = "rogue"
            else:
                rows[0]["source_action"]["text"] = "falsified"
                stage["manual_lines"][0]["source_action"]["text"] = "falsified"
            with self.subTest(change=change), self.assertRaises(
                GuideRouteContractError
            ):
                publish_candidate(malformed, root=self.root)
        self.assertFalse(self.root.exists())

    def test_preparation_resources_and_travel_cannot_be_lost_in_projection(self) -> None:
        source = {
            "schema_version": 1, "rights_verified": True,
            "reference_verified": True, "complete": True,
            "guides": [{"guide_id": 99, "title": "SYNTHETIC",
                        "steps": [{
                            "source_step_id": "s", "title": "Fake scene",
                            "coordinates": [-1, 2],
                            "actions": [
                                {"action_id": "prep", "kind": "prepare",
                                 "text": "Prepare synthetic item",
                                 "items": [{"name": "Fake item", "quantity": 2}]},
                                {"action_id": "go", "kind": "travel",
                                 "text": "Travel [-1,2]", "coordinates": [-1, 2]},
                                {"action_id": "battle", "kind": "combat",
                                 "text": "Fight synthetic monster",
                                 "monsters": [{"name": "Fake monster", "quantity": 1}]},
                            ],
                        }]}],
        }
        source_preview = prepare_preview(source, expected_guides=1, expected_steps=1)
        accepted = publish_candidate(source_preview, root=self.root)
        self.assertEqual(accepted["status"], "CANDIDATE_STORED_NOT_ACTIVE")
        # Each alteration must fail without modifying a previous generation.
        for alteration in ("resource_names", "preparation", "travel_position",
                           "wrong_section", "wrong_kind", "step_position"):
            with tempfile.TemporaryDirectory() as scratch:
                root = Path(scratch) / "candidates"
                bad = copy.deepcopy(source_preview)
                card = bad["routes"][0]["steps"][0]
                if alteration == "resource_names":
                    card["manual_resource_names"] = []
                elif alteration == "preparation":
                    card["a_preparer"] = []
                elif alteration == "travel_position":
                    card["manual_sections"]["now"][0]["position"] = "[9,9]"
                elif alteration == "wrong_section":
                    card["manual_sections"]["opportunity"].append(
                        card["manual_sections"]["now"].pop(0)
                    )
                    card["manual_lines"] = [
                        row for section in ("now", "opportunity", "keep", "boss", "before_leave")
                        for row in card["manual_sections"][section]
                    ]
                elif alteration == "wrong_kind":
                    card["manual_sections"]["now"][1]["kind"] = "action"
                else:
                    card["manual_route_position"] = "9,9"
                with self.subTest(alteration=alteration), self.assertRaises(
                    GuideRouteContractError
                ):
                    publish_candidate(bad, root=root)
                self.assertFalse(root.exists())
        self.assertEqual(
            selected_candidate(self.root), accepted["candidate_sha256"]
        )

    def test_foreign_existing_folder_is_not_adopted(self) -> None:
        self.root.mkdir()
        (self.root / "sensitive-user-data.json").write_text("{}")
        with self.assertRaisesRegex(GuideRouteContractError, "unmanaged"):
            publish_candidate(self.preview, root=self.root)
        self.assertTrue((self.root / "sensitive-user-data.json").exists())

    def test_missing_rollback_generation_fails_closed(self) -> None:
        first = publish_candidate(self.preview, root=self.root)
        with self.assertRaisesRegex(GuideRouteContractError, "missing"):
            rollback_candidate(root=self.root, expected_selected=first["candidate_sha256"],
                               restore_sha256="b" * 64)
        self.assertEqual(selected_candidate(self.root), first["candidate_sha256"])

    def test_stale_publish_to_uninitialized_root_never_creates_store(self) -> None:
        for expected in ("a" * 64, "b" * 64):
            with self.subTest(expected=expected), self.assertRaisesRegex(
                GuideRouteContractError, "stale candidate selection"
            ):
                publish_candidate(self.preview, root=self.root, expected_selected=expected)
            self.assertFalse(self.root.exists())

    def test_rollback_to_uninitialized_root_does_not_create_managed_store(self) -> None:
        with self.assertRaisesRegex(GuideRouteContractError, "missing managed"):
            rollback_candidate(root=self.root, expected_selected="NONE")
        self.assertFalse(self.root.exists())
        self.root.mkdir()
        sentinel = self.root / "foreign-user.json"
        sentinel.write_text('{"untouched": true}', encoding="utf-8")
        with self.assertRaisesRegex(GuideRouteContractError, "missing managed"):
            rollback_candidate(root=self.root, expected_selected="NONE")
        self.assertEqual(sentinel.read_text(encoding="utf-8"), '{"untouched": true}')
        self.assertEqual([path.name for path in self.root.iterdir()], ["foreign-user.json"])

    def test_invalid_publish_cas_pointer_is_rejected_before_store_creation(self) -> None:
        for token in (None, True, "", "../outside", "ABC" * 21 + "A", "a" * 63):
            with self.subTest(pointer=token), self.assertRaisesRegex(
                GuideRouteContractError, "expected_selected"
            ):
                publish_candidate(self.preview, root=self.root, expected_selected=token)
            self.assertFalse(self.root.exists())

    def test_invalid_rollback_pointers_never_change_selection(self) -> None:
        first = publish_candidate(self.preview, root=self.root)
        for token in (None, True, "", "../outside", "A" * 64, "a" * 63):
            with self.subTest(pointer=token):
                with self.assertRaisesRegex(GuideRouteContractError, "restore_sha256"):
                    rollback_candidate(root=self.root,
                                       expected_selected=first["candidate_sha256"],
                                       restore_sha256=token)
                with self.assertRaisesRegex(GuideRouteContractError, "expected_selected"):
                    rollback_candidate(root=self.root, expected_selected=token)
                self.assertEqual(selected_candidate(self.root), first["candidate_sha256"])

    def test_dangling_selection_symlink_cannot_be_taken_as_none(self) -> None:
        first = publish_candidate(self.preview, root=self.root)
        selected = self.root / "selected.json"
        selected.unlink()
        try:
            selected.symlink_to(self.root / "nonexistent-outside-pointer.json")
        except OSError:
            self.skipTest("Windows symlinks unavailable to this test user")
        with self.assertRaisesRegex(GuideRouteContractError, "symlink"):
            selected_candidate(self.root)
        with self.assertRaisesRegex(GuideRouteContractError, "symlink"):
            publish_candidate(self.preview, root=self.root,
                              expected_selected=first["candidate_sha256"])
        with self.assertRaisesRegex(GuideRouteContractError, "symlink"):
            rollback_candidate(root=self.root,
                               expected_selected=first["candidate_sha256"])
        self.assertTrue(selected.is_symlink())

    def test_boolean_schema_version_does_not_enter_candidate_store(self) -> None:
        malformed = copy.deepcopy(self.preview)
        malformed["schema_version"] = True
        with self.assertRaisesRegex(GuideRouteContractError, "dry-run importer"):
            publish_candidate(malformed, root=self.root)
        self.assertFalse(self.root.exists())

    def test_candidate_store_rejects_source_tree_roots_before_any_write(self) -> None:
        checkout = Path(__file__).resolve().parents[1]
        for folder in ("app", "tools", "tests", "docs", "scripts",
                       ".github", "local_dofus_data", "APP"):
            candidate_root = checkout / folder / "__synthetic_stage_must_not_exist__"
            with self.subTest(folder=folder), self.assertRaisesRegex(
                GuideRouteContractError, "outside repository sources"
            ):
                publish_candidate(self.preview, root=candidate_root)
            self.assertFalse(candidate_root.exists())

    def test_candidate_store_rejects_parent_traversal_before_write(self) -> None:
        checkout = Path(__file__).resolve().parents[1]
        destinations = (
            checkout / "artifacts" / ".." / "app" / "__synthetic_stage_no_write__",
            Path(self.temp.name) / "safe" / ".." / "other",
        )
        for destination in destinations:
            with self.subTest(destination=str(destination)), self.assertRaisesRegex(
                GuideRouteContractError, "parent traversal"
            ):
                publish_candidate(self.preview, root=destination)
        self.assertFalse((checkout / "app" / "__synthetic_stage_no_write__").exists())
        self.assertFalse((Path(self.temp.name) / "other").exists())

    def test_repo_artifacts_candidate_root_is_accepted_without_creating_it(self) -> None:
        from tools.atlas_guide_candidate_store import _safe_root
        checkout = Path(__file__).resolve().parents[1]
        permitted = checkout / "artifacts" / "__synthetic_stage_not_written__"
        self.assertEqual(_safe_root(permitted), permitted.absolute())
        self.assertFalse(permitted.exists())

    def test_artifacts_root_itself_is_not_a_candidate_store(self) -> None:
        checkout = Path(__file__).resolve().parents[1]
        root = checkout / "artifacts"
        from tools.atlas_guide_candidate_store import _safe_root
        with self.assertRaisesRegex(
            GuideRouteContractError, "outside repository sources"
        ):
            _safe_root(root)
        # A managed root is allowed only below artifacts/<dedicated-dir>.
        dedicated = root / "__synthetic_stage_no_write__"
        self.assertEqual(_safe_root(dedicated), dedicated.absolute())
        self.assertFalse(dedicated.exists())

    def test_case_variant_protected_store_root_does_not_write(self) -> None:
        forbidden = Path(self.temp.name) / "DATA" / "candidates"
        with self.assertRaisesRegex(GuideRouteContractError, "data/save/cache"):
            publish_candidate(self.preview, root=forbidden)
        self.assertFalse(forbidden.parent.exists())


    def test_junctioned_candidate_root_or_parent_is_rejected_before_write(self) -> None:
        # A Windows junction can redirect artifacts/ into application data,
        # even though Path.is_symlink() reports False for that directory.
        for redirected in (self.root, self.root.parent):
            with self.subTest(redirected=str(redirected)):
                with patch.object(
                    Path, "is_junction", autospec=True,
                    side_effect=lambda path, blocked=redirected: path == blocked,
                ):
                    with self.assertRaisesRegex(
                        GuideRouteContractError, "symlink",
                    ):
                        publish_candidate(self.preview, root=self.root)
                self.assertFalse(self.root.exists())

    def test_junctioned_generation_folder_rejects_read_and_publish(self) -> None:
        receipt = publish_candidate(self.preview, root=self.root)
        selected = receipt["candidate_sha256"]
        generation_folder = self.root / "generations"
        with patch.object(
            Path, "is_junction", autospec=True,
            side_effect=lambda path: path == generation_folder,
        ):
            with self.assertRaisesRegex(GuideRouteContractError, "symlink"):
                selected_candidate(self.root)
            with self.assertRaisesRegex(GuideRouteContractError, "symlink"):
                publish_candidate(
                    self.preview, root=self.root, expected_selected=selected,
                )
        self.assertEqual(selected_candidate(self.root), selected)
        self.assertFalse((self.root / ".writer.lock").exists())

    def test_source_quantity_scope_round_trip_is_verified_in_candidate(self) -> None:
        source = {
            "schema_version": 1, "rights_verified": True,
            "reference_verified": True, "complete": True,
            "guides": [{
                "guide_id": 99, "title": "Guide fictif",
                "steps": [{
                    "source_step_id": "step-1", "title": "Préparation",
                    "actions": [{
                        "action_id": "prepare-1", "kind": "prepare",
                        "text": "Préparer deux poudres",
                        "items": [{
                            "name": "Poudre fictive", "item_id": 123, "quantity": 2,
                            "consumption": "consumable",
                            "quantity_scope": "party_shared",
                        }],
                    }, {
                        "action_id": "talk-2", "kind": "talk",
                        "text": "Parler à un PNJ fictif",
                    }],
                }],
            }],
        }
        preview = prepare_preview(source, expected_guides=1, expected_steps=1)
        self.assertEqual(
            preview["routes"][0]["steps"][0]["a_preparer"][0]["quantity_scope"],
            "party_shared",
        )
        result = publish_candidate(preview, root=self.root)
        self.assertEqual(result["status"], "CANDIDATE_STORED_NOT_ACTIVE")
        altered = copy.deepcopy(preview)
        altered["routes"][0]["steps"][0]["a_preparer"][0]["quantity_scope"] = "per_character"
        with self.assertRaisesRegex(
            GuideRouteContractError, "preparation panel differs from source items"
        ):
            publish_candidate(altered, root=self.root)

    def test_unbounded_pointer_and_nested_metadata_are_fail_closed(self):
        published = publish_candidate(self.preview, root=self.root)
        selected = self.root / "selected.json"
        original = selected.read_bytes()
        for malformed in (b" " * (16 * 1024 + 1),
                          ("[" * 1600 + "0" + "]" * 1600).encode("utf-8")):
            with self.subTest(size=len(malformed)):
                selected.write_bytes(malformed)
                with self.assertRaises(GuideRouteContractError):
                    selected_candidate(self.root)
        selected.write_bytes(original)
        self.assertEqual(selected_candidate(self.root), published["candidate_sha256"])

    def test_generation_byte_limit_blocks_publish_and_existing_generation(self):
        with patch("tools.atlas_guide_candidate_store._MAX_CANDIDATE_BYTES", 32):
            with self.assertRaisesRegex(GuideRouteContractError, "exceeds"):
                publish_candidate(self.preview, root=self.root)
            self.assertFalse(self.root.exists())
        published = publish_candidate(self.preview, root=self.root)
        with patch("tools.atlas_guide_candidate_store._MAX_CANDIDATE_BYTES", 32):
            with self.assertRaisesRegex(GuideRouteContractError, "oversized"):
                selected_candidate(self.root)
        self.assertEqual(selected_candidate(self.root), published["candidate_sha256"])


if __name__ == "__main__":
    unittest.main()
