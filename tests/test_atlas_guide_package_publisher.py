"""Synthetic, Qt-free certification-gated package preparation regressions.

Only fictional source routes and local temp directories are exercised.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.modules.encyclopedia.services.guide_trusted_source_package import (
    GuidePackageEntry,
    GuideTrustedSourcePackage,
)
from tools.atlas_guide_candidate_store import (
    publish_candidate, rollback_candidate, selected_candidate,
)
from tools.atlas_guide_importer import prepare_preview
from tools import atlas_guide_package_publisher as publisher
from tools.atlas_guide_package_publisher import (
    GuidePackagePublishBlocked, install_attested_guide_package,
    prepare_attested_guide_package, rollback_installed_guide_package,
    selected_installed_guide_package,
)

HEAD = "a" * 40
GUIDE = "source_guide:fictional-pilot"
CERT = "synthetic-witness-only:fictional-pilot"


def source() -> dict:
    return {
        "schema_version": 1, "rights_verified": True,
        "reference_verified": True, "complete": True,
        "guides": [{
            "guide_id": "fictional-pilot", "title": "Synthetic test route",
            "steps": [{
                "source_step_id": "step-one", "title": "Fictional starting point",
                "coordinates": [4, -7],
                "actions": [{
                    "action_id": "travel", "kind": "travel",
                    "text": "Aller en [4,-7]", "coordinates": [4, -7],
                }],
            }],
        }],
    }


class GuidePackagePublisherTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = self.root / "candidates"
        self.out = self.root / "package-one"
        self.install = self.root / "installed"
        self.preview = prepare_preview(
            source(), expected_guides=1, expected_steps=1,
        )
        self.staged = publish_candidate(self.preview, root=self.store)
        self.calls = []
        self.grant = True

    def witness(self, guide_id, digest, source_sha, head, certificate):
        self.calls.append((guide_id, digest, source_sha, head, certificate))
        return (self.grant and guide_id == GUIDE and head == HEAD
                and certificate == CERT and source_sha == self.preview["source_sha256"]
                and isinstance(digest, str) and len(digest) == 64)

    def args(self, **overrides):
        params = {
            "candidate_root": self.store,
            "expected_selected": self.staged["candidate_sha256"],
            "route_id": GUIDE, "destination": self.out,
            "build_head_sha": HEAD, "certificate_ref": CERT,
            "witness": self.witness,
        }
        params.update(overrides)
        return params

    def test_prepares_one_bounded_canonical_route_without_activation(self):
        before = copy.deepcopy(self.preview)
        result = prepare_attested_guide_package(**self.args())
        self.assertEqual(self.preview, before)
        self.assertEqual(result["status"], "PACKAGE_PREPARED_NOT_INSTALLED")
        self.assertFalse(result["runtime_activation"])
        self.assertFalse(result["certified"])
        self.assertEqual(result["candidate_sha256"], self.staged["candidate_sha256"])
        self.assertEqual(result["route_id"], GUIDE)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()),
                         ["fictional-pilot.json"])
        self.assertEqual(selected_candidate(self.store), self.staged["candidate_sha256"])
        self.assertFalse((self.root / "progress.json").exists())
        self.assertGreaterEqual(len(self.calls), 3)

        entry = GuidePackageEntry(**result["entry"])
        self.assertEqual(
            hashlib.sha256((self.out / entry.filename).read_bytes()).hexdigest(),
            result["package_sha256"],
        )
        loader = GuideTrustedSourcePackage(
            self.out, {GUIDE: entry}, build_head_sha=HEAD,
            witness=self.witness,
        )
        route = loader.load_route(GUIDE)
        self.assertEqual(route, self.preview["routes"][0])
        self.assertTrue(loader.authorize(GUIDE, route))
        self.grant = False
        self.assertFalse(loader.authorize(GUIDE, route))

    def test_untrusted_or_stale_certificates_refuse_before_write(self):
        for overrides in (
            {"witness": None}, {"witness": lambda *args: 1},
            {"witness": lambda *args: False},
            {"build_head_sha": "0" * 40},
            {"certificate_ref": ""},
            {"route_id": "source_guide:unknown"},
            {"expected_selected": "b" * 64},
        ):
            with self.subTest(overrides=list(overrides)):
                with self.assertRaises(GuidePackagePublishBlocked):
                    prepare_attested_guide_package(**self.args(**overrides))
                self.assertFalse(self.out.exists())

    def test_revoked_after_preflight_never_publishes(self):
        calls = 0

        def witness(*args):
            nonlocal calls
            calls += 1
            return calls == 1

        with self.assertRaises(GuidePackagePublishBlocked):
            prepare_attested_guide_package(**self.args(witness=witness))
        self.assertFalse(self.out.exists())
        self.assertEqual(selected_candidate(self.store), self.staged["candidate_sha256"])

    def test_revoked_post_copy_cleans_exclusively_created_package(self):
        calls = 0

        def witness(*args):
            nonlocal calls
            calls += 1
            # Preflight, scratch load, pre-publication accept; reject final load.
            return calls <= 3

        with self.assertRaises(GuidePackagePublishBlocked):
            prepare_attested_guide_package(**self.args(witness=witness))
        self.assertFalse(self.out.exists())
        self.assertFalse(list(self.root.glob(".atlas-guide-package-*")))

    def test_post_copy_rollback_preserves_foreign_file(self):
        foreign = self.out / "foreign.txt"

        def witness(*args):
            if self.out.exists():
                foreign.write_text("external content", encoding="utf-8")
                return False
            return self.witness(*args)

        with self.assertRaises(GuidePackagePublishBlocked):
            prepare_attested_guide_package(**self.args(witness=witness))
        self.assertEqual(foreign.read_text(encoding="utf-8"), "external content")
        self.assertEqual(selected_candidate(self.store), self.staged["candidate_sha256"])

    def test_post_copy_rollback_preserves_replaced_route(self):
        route = self.out / "fictional-pilot.json"

        def witness(*args):
            if route.exists():
                route.rename(self.root / "original-route.json")
                route.write_text("external replacement", encoding="utf-8")
                return False
            return self.witness(*args)

        with self.assertRaises(GuidePackagePublishBlocked):
            prepare_attested_guide_package(**self.args(witness=witness))
        self.assertEqual(route.read_text(encoding="utf-8"), "external replacement")

    def test_post_copy_rollback_preserves_in_place_route_changes(self):
        route = self.out / "fictional-pilot.json"
        modified = b""

        def witness(*args):
            nonlocal modified
            if route.exists():
                original = route.read_bytes()
                before = route.stat()
                modified = b"!" + original[1:]
                route.write_bytes(modified)
                os.utime(route, ns=(before.st_atime_ns, before.st_mtime_ns))
                return False
            return self.witness(*args)

        with self.assertRaises(GuidePackagePublishBlocked):
            prepare_attested_guide_package(**self.args(witness=witness))
        self.assertTrue(modified)
        self.assertEqual(route.read_bytes(), modified)

    def test_generation_rollback_preserves_foreign_file(self):
        prepared = prepare_attested_guide_package(**self.args())
        for after_pointer in (False, True):
            with self.subTest(after_pointer=after_pointer):
                install_root = self.install.with_name(f"install-{after_pointer}")
                generation = install_root / "generations" / prepared["package_sha256"]
                foreign = generation / "foreign.txt"

                def witness(*args):
                    if (generation / "entry.json").exists():
                        selected = json.loads((install_root / "selected.json").read_bytes())
                        published = selected["selected_sha256"] == prepared["package_sha256"]
                        if published == after_pointer:
                            foreign.write_text("external content", encoding="utf-8")
                            return False
                    return self.witness(*args)

                with self.assertRaises(GuidePackagePublishBlocked):
                    install_attested_guide_package(
                        prepared=prepared, install_root=install_root,
                        build_head_sha=HEAD, witness=witness,
                    )
                self.assertEqual(foreign.read_text(encoding="utf-8"), "external content")
                self.assertEqual(selected_installed_guide_package(
                    install_root=install_root, build_head_sha=HEAD, witness=self.witness,
                )["selected_sha256"], "NONE")

    def test_generation_rollback_preserves_modified_route(self):
        prepared = prepare_attested_guide_package(**self.args())
        generation = self.install / "generations" / prepared["package_sha256"]
        route = generation / prepared["entry"]["filename"]
        modified = b"external content"

        def witness(*args):
            if (generation / "entry.json").exists():
                route.write_bytes(modified)
                return False
            return self.witness(*args)

        with self.assertRaises(GuidePackagePublishBlocked):
            install_attested_guide_package(
                prepared=prepared, install_root=self.install,
                build_head_sha=HEAD, witness=witness,
            )
        self.assertEqual(route.read_bytes(), modified)
        self.assertEqual(selected_installed_guide_package(
            install_root=self.install, build_head_sha=HEAD, witness=self.witness,
        )["selected_sha256"], "NONE")

    def test_changed_source_before_generation_leaves_no_partial_generation(self):
        prepared = prepare_attested_guide_package(**self.args())
        route = self.out / prepared["entry"]["filename"]
        generation = self.install / "generations" / prepared["package_sha256"]
        original = publisher._verify_installed_generation

        def mutate_after_old_selection(*args, **kwargs):
            result = original(*args, **kwargs)
            if args[1] == "NONE":
                route.write_bytes(b"changed source")
            return result

        with patch.object(publisher, "_verify_installed_generation", mutate_after_old_selection):
            with self.assertRaises(GuidePackagePublishBlocked):
                install_attested_guide_package(
                    prepared=prepared, install_root=self.install,
                    build_head_sha=HEAD, witness=self.witness,
                )
        self.assertFalse(generation.exists())
        self.assertEqual(route.read_bytes(), b"changed source")
        self.assertEqual(selected_installed_guide_package(
            install_root=self.install, build_head_sha=HEAD, witness=self.witness,
        )["selected_sha256"], "NONE")

    def test_stale_selection_after_attestation_refuses_without_destination(self):
        def change_selection(*args):
            rollback_candidate(
                root=self.store,
                expected_selected=self.staged["candidate_sha256"],
                restore_sha256="NONE",
            )
            return True

        with self.assertRaises(GuidePackagePublishBlocked):
            prepare_attested_guide_package(**self.args(witness=change_selection))
        self.assertFalse(self.out.exists())
        self.assertEqual(selected_candidate(self.store), "NONE")

    def test_witness_cannot_change_selection_at_publication_boundaries(self):
        for mutation_call in (3, 4):
            with self.subTest(mutation_call=mutation_call):
                if selected_candidate(self.store) == "NONE":
                    self.staged = publish_candidate(
                        self.preview, root=self.store, expected_selected="NONE",
                    )
                calls = 0

                def witness(*args):
                    nonlocal calls
                    calls += 1
                    if calls == mutation_call:
                        rollback_candidate(
                            root=self.store,
                            expected_selected=self.staged["candidate_sha256"],
                            restore_sha256="NONE",
                        )
                    return self.witness(*args)

                with self.assertRaises(GuidePackagePublishBlocked):
                    prepare_attested_guide_package(**self.args(witness=witness))
                self.assertEqual(selected_candidate(self.store), "NONE")
                self.assertFalse(self.out.exists())

    def test_never_adopts_overwrites_or_deletes_existing_package(self):
        self.out.mkdir()
        previous = self.out / "keep.json"
        previous.write_text('{"original": true}', encoding="utf-8")
        with self.assertRaisesRegex(GuidePackagePublishBlocked, "new dedicated directory"):
            prepare_attested_guide_package(**self.args())
        self.assertEqual(previous.read_text(encoding="utf-8"), '{"original": true}')

    def test_atomic_file_failure_cleans_new_destination(self):
        with patch("tools.atlas_guide_package_publisher.os.replace",
                   side_effect=OSError("synthetic disk failure")):
            with self.assertRaises(GuidePackagePublishBlocked):
                prepare_attested_guide_package(**self.args())
        self.assertFalse(self.out.exists())
        self.assertEqual(selected_candidate(self.store), self.staged["candidate_sha256"])
        self.assertFalse(list(self.root.glob(".atlas-guide-package-*")))

    def test_wrong_or_multi_guide_candidate_is_not_a_package(self):
        with self.assertRaises(GuidePackagePublishBlocked):
            prepare_attested_guide_package(
                **self.args(route_id="source_guide:fictional-other"),
            )
        second = source()["guides"][0]
        another = copy.deepcopy(second)
        another["guide_id"] = "fictional-second"
        alternative = source()
        alternative["guides"].append(another)
        multi = prepare_preview(
            alternative, expected_guides=2, expected_steps=2,
        )
        candidate_sha = publish_candidate(
            multi, root=self.store, expected_selected=self.staged["candidate_sha256"],
        )["candidate_sha256"]
        with self.assertRaisesRegex(GuidePackagePublishBlocked, "one complete"):
            prepare_attested_guide_package(
                **self.args(expected_selected=candidate_sha),
            )
        self.assertFalse(self.out.exists())

    def test_partial_preview_cannot_cross_trusted_package_gate(self):
        incomplete = source()
        incomplete["complete"] = False
        partial = prepare_preview(
            incomplete, expected_guides=95, expected_steps=7705, partial=True,
        )
        candidate_sha = publish_candidate(
            partial, root=self.store, expected_selected=self.staged["candidate_sha256"],
        )["candidate_sha256"]
        with self.assertRaisesRegex(GuidePackagePublishBlocked, "one complete"):
            prepare_attested_guide_package(
                **self.args(expected_selected=candidate_sha),
            )
        self.assertFalse(self.out.exists())

    def test_unsafe_paths_and_candidate_store_overlap_refuse_without_writes(self):
        for path in (
            self.store,
            self.store / "packages",
            self.root,
            self.root / "data" / "guide.json",
            self.root / "saves" / "package",
            self.root / "artifacts" / ".." / "source",
        ):
            with self.subTest(path=str(path)):
                with self.assertRaises(GuidePackagePublishBlocked):
                    prepare_attested_guide_package(
                        **self.args(destination=path),
                    )
        self.assertFalse((self.root / "data").exists())
        self.assertFalse((self.root / "saves").exists())

    def test_junction_parent_refuses_on_non_windows_ci_too(self):
        alias = self.root / "linked"
        output = alias / "bundle"
        original = Path.is_junction
        with patch.object(Path, "is_junction",
                          lambda path: path == alias or original(path)):
            with self.assertRaises(GuidePackagePublishBlocked):
                prepare_attested_guide_package(
                    **self.args(destination=output),
                )
        self.assertFalse(alias.exists())

    def test_source_file_sha_and_separate_witness_remain_required(self):
        result = prepare_attested_guide_package(**self.args())
        entry = GuidePackageEntry(**result["entry"])
        file = self.out / entry.filename
        file.write_bytes(file.read_bytes() + b" ")
        package = GuideTrustedSourcePackage(
            self.out, {GUIDE: entry}, build_head_sha=HEAD, witness=self.witness,
        )
        with self.assertRaises(ValueError):
            package.load_route(GUIDE)
        self.assertFalse(package.authorize(GUIDE, self.preview["routes"][0]))

    def test_transactional_install_rechecks_and_never_activates_runtime(self):
        prepared = prepare_attested_guide_package(**self.args())
        result = install_attested_guide_package(
            prepared=prepared, install_root=self.install,
            build_head_sha=HEAD, witness=self.witness,
        )
        self.assertEqual(result["status"], "PACKAGE_INSTALLED_NOT_ACTIVATED")
        self.assertEqual(result["previous_sha256"], "NONE")
        self.assertEqual(result["selected_sha256"], prepared["package_sha256"])
        self.assertFalse(result["certified"])
        self.assertFalse(result["runtime_activation"])
        selected = selected_installed_guide_package(
            install_root=self.install, build_head_sha=HEAD, witness=self.witness,
        )
        self.assertEqual(selected["selected_sha256"], prepared["package_sha256"])
        self.assertFalse((self.root / "progress.json").exists())
        self.assertTrue(self.out.is_dir())

    def test_install_stale_selection_and_revocation_fail_without_store_creation(self):
        prepared = prepare_attested_guide_package(**self.args())
        for expected, witness in (("b" * 64, self.witness), ("NONE", lambda *args: False)):
            with self.subTest(expected=expected):
                with self.assertRaises(GuidePackagePublishBlocked):
                    install_attested_guide_package(
                        prepared=prepared, install_root=self.install,
                        expected_selected=expected,
                        build_head_sha=HEAD, witness=witness,
                    )
        self.assertFalse(self.install.exists())

    def test_initialization_failure_can_retry_without_an_incomplete_store(self):
        prepared = prepare_attested_guide_package(**self.args())
        original = publisher._atomic_document

        for failed_file in (publisher._INSTALL_SELECTED, publisher._INSTALL_MARKER):
            with self.subTest(failed_file=failed_file):
                install_root = self.install.with_name(f"install-{failed_file}")

                def fail_initial_document(path, payload):
                    if path.name == failed_file:
                        with self.assertRaises(GuidePackagePublishBlocked):
                            selected_installed_guide_package(
                                install_root=install_root,
                                build_head_sha=HEAD, witness=self.witness,
                            )
                        raise OSError("synthetic initialization failure")
                    original(path, payload)

                with patch.object(publisher, "_atomic_document", fail_initial_document):
                    with self.assertRaisesRegex(GuidePackagePublishBlocked, "initialize"):
                        install_attested_guide_package(
                            prepared=prepared, install_root=install_root,
                            build_head_sha=HEAD, witness=self.witness,
                        )
                self.assertFalse(install_root.exists())
                installed = install_attested_guide_package(
                    prepared=prepared, install_root=install_root,
                    build_head_sha=HEAD, witness=self.witness,
                )
                self.assertEqual(installed["selected_sha256"], prepared["package_sha256"])
                self.assertFalse(installed["runtime_activation"])

    def test_initialization_rollback_keeps_unrelated_files(self):
        prepared = prepare_attested_guide_package(**self.args())
        foreign = self.install / "foreign.txt"
        original = publisher._atomic_document

        def fail_before_marker(path, payload):
            if path.name == publisher._INSTALL_MARKER:
                foreign.write_text("external content", encoding="utf-8")
                raise OSError("synthetic marker failure")
            original(path, payload)

        with patch.object(publisher, "_atomic_document", fail_before_marker):
            with self.assertRaisesRegex(GuidePackagePublishBlocked, "initialize"):
                install_attested_guide_package(
                    prepared=prepared, install_root=self.install,
                    build_head_sha=HEAD, witness=self.witness,
                )
        self.assertEqual(foreign.read_text(encoding="utf-8"), "external content")
        self.assertEqual(list(self.install.iterdir()), [foreign])

    def test_install_overlap_is_rejected_before_creating_nested_store(self):
        prepared = prepare_attested_guide_package(**self.args())
        nested = self.out / "nested-install"
        with self.assertRaisesRegex(GuidePackagePublishBlocked, "must be separate"):
            install_attested_guide_package(
                prepared=prepared, install_root=nested,
                build_head_sha=HEAD, witness=self.witness,
            )
        self.assertFalse(nested.exists())

    def test_reinstall_verified_generation_after_rollback_without_overwrite(self):
        prepared = prepare_attested_guide_package(**self.args())
        installed = install_attested_guide_package(
            prepared=prepared, install_root=self.install,
            build_head_sha=HEAD, witness=self.witness,
        )
        digest = installed["selected_sha256"]
        generation = self.install / "generations" / digest
        files = {f.name: f.read_bytes() for f in generation.iterdir()}
        rollback_installed_guide_package(
            install_root=self.install, expected_selected=digest,
            build_head_sha=HEAD, witness=self.witness,
        )
        result = install_attested_guide_package(
            prepared=prepared, install_root=self.install,
            build_head_sha=HEAD, witness=self.witness,
        )
        self.assertEqual(result["selected_sha256"], digest)
        self.assertEqual({f.name: f.read_bytes() for f in generation.iterdir()}, files)
        # Exact CAS is still mandatory on a repeated installation.
        with self.assertRaisesRegex(GuidePackagePublishBlocked, "Stale"):
            install_attested_guide_package(
                prepared=prepared, install_root=self.install,
                build_head_sha=HEAD, witness=self.witness,
            )
        route = generation / prepared["entry"]["filename"]
        rollback_installed_guide_package(
            install_root=self.install, expected_selected=digest,
            build_head_sha=HEAD, witness=self.witness,
        )
        route.write_bytes(route.read_bytes() + b" ")
        with self.assertRaises(GuidePackagePublishBlocked):
            install_attested_guide_package(
                prepared=prepared, install_root=self.install,
                build_head_sha=HEAD, witness=self.witness,
            )
        self.assertTrue(route.read_bytes().endswith(b" "))
        self.assertEqual(selected_installed_guide_package(
            install_root=self.install, build_head_sha=HEAD, witness=self.witness,
        )["selected_sha256"], "NONE")

    def test_metadata_size_and_type_checks_are_strict(self):
        prepared = prepare_attested_guide_package(**self.args())
        install_attested_guide_package(
            prepared=prepared, install_root=self.install,
            build_head_sha=HEAD, witness=self.witness,
        )
        path = self.install / "selected.json"
        original = json.loads(path.read_text(encoding="utf-8"))
        for payload in (dict(original, format=True), dict(original, format=1.0)):
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaises(GuidePackagePublishBlocked):
                selected_installed_guide_package(
                    install_root=self.install, build_head_sha=HEAD, witness=self.witness,
                )
        path.write_bytes(b" " * (16 * 1024 + 1))
        with self.assertRaisesRegex(GuidePackagePublishBlocked, "metadata size"):
            selected_installed_guide_package(
                install_root=self.install, build_head_sha=HEAD, witness=self.witness,
            )

    def test_installed_read_rejects_metadata_changed_by_witness(self):
        prepared = prepare_attested_guide_package(**self.args())
        installed = install_attested_guide_package(
            prepared=prepared, install_root=self.install,
            build_head_sha=HEAD, witness=self.witness,
        )
        digest = installed["selected_sha256"]
        selection = self.install / "selected.json"
        entry_file = self.install / "generations" / digest / "entry.json"
        marker = self.install / publisher._INSTALL_MARKER
        for target in (selection, entry_file, marker):
            with self.subTest(target=target.name):
                original = target.read_bytes()

                def witness(*args):
                    target.write_bytes(b"{}")
                    return self.witness(*args)

                with self.assertRaises(GuidePackagePublishBlocked):
                    selected_installed_guide_package(
                        install_root=self.install, build_head_sha=HEAD, witness=witness,
                    )
                target.write_bytes(original)

    def test_installed_read_rejects_foreign_root_file_created_by_witness(self):
        prepared = prepare_attested_guide_package(**self.args())
        install_attested_guide_package(
            prepared=prepared, install_root=self.install,
            build_head_sha=HEAD, witness=self.witness,
        )
        foreign = self.install / "foreign.json"

        def witness(*args):
            foreign.write_text("{}", encoding="utf-8")
            return self.witness(*args)

        with self.assertRaises(GuidePackagePublishBlocked):
            selected_installed_guide_package(
                install_root=self.install, build_head_sha=HEAD, witness=witness,
            )
        self.assertTrue(foreign.is_file())

    def test_installed_selection_rejects_unexpected_metadata(self):
        prepared = prepare_attested_guide_package(**self.args())
        install_attested_guide_package(
            prepared=prepared, install_root=self.install,
            build_head_sha=HEAD, witness=self.witness,
        )
        selected_file = self.install / "selected.json"
        payload = json.loads(selected_file.read_text(encoding="utf-8"))
        payload["ignored_override"] = True
        selected_file.write_text(
            json.dumps(payload, sort_keys=True), encoding="utf-8",
        )
        with self.assertRaisesRegex(
                GuidePackagePublishBlocked, "selection contract"):
            selected_installed_guide_package(
                install_root=self.install,
                build_head_sha=HEAD,
                witness=self.witness,
            )

    def test_post_install_failure_restores_pointer_and_removes_new_generation(self):
        prepared = prepare_attested_guide_package(**self.args())
        original = publisher._verify_installed_generation
        calls = 0

        def fail_after_pointer(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 3:
                raise GuidePackagePublishBlocked("synthetic post-pointer failure")
            return original(*args, **kwargs)

        with patch.object(publisher, "_verify_installed_generation", fail_after_pointer):
            with self.assertRaisesRegex(GuidePackagePublishBlocked, "post-pointer"):
                install_attested_guide_package(
                    prepared=prepared, install_root=self.install,
                    build_head_sha=HEAD, witness=self.witness,
                )
        selected = selected_installed_guide_package(
            install_root=self.install, build_head_sha=HEAD, witness=self.witness,
        )
        self.assertEqual(selected["selected_sha256"], "NONE")
        self.assertEqual(list((self.install / "generations").iterdir()), [])

    def test_unreadable_published_pointer_restores_previous_selection(self):
        prepared = prepare_attested_guide_package(**self.args())
        original = publisher._atomic_document

        def truncate_published_selection(path, payload):
            original(path, payload)
            if (path.name == "selected.json"
                    and payload["selected_sha256"] == prepared["package_sha256"]):
                path.write_bytes(b"{")

        with patch.object(publisher, "_atomic_document", truncate_published_selection):
            with self.assertRaisesRegex(GuidePackagePublishBlocked, "Invalid installed package metadata"):
                install_attested_guide_package(
                    prepared=prepared, install_root=self.install,
                    build_head_sha=HEAD, witness=self.witness,
                )
        selected = selected_installed_guide_package(
            install_root=self.install, build_head_sha=HEAD, witness=self.witness,
        )
        self.assertEqual(selected["selected_sha256"], "NONE")
        self.assertEqual(list((self.install / "generations").iterdir()), [])

    def test_ambiguous_pointer_replace_is_detected_and_rolled_back(self):
        prepared = prepare_attested_guide_package(**self.args())
        original = publisher._atomic_document
        injected = False

        def replace_then_fail(path, payload):
            nonlocal injected
            original(path, payload)
            if (path.name == "selected.json"
                    and payload.get("selected_sha256") != "NONE"
                    and not injected):
                injected = True
                raise OSError("synthetic success then failure")

        with patch.object(publisher, "_atomic_document", replace_then_fail):
            with self.assertRaises(GuidePackagePublishBlocked):
                install_attested_guide_package(
                    prepared=prepared, install_root=self.install,
                    build_head_sha=HEAD, witness=self.witness,
                )
        selected = selected_installed_guide_package(
            install_root=self.install, build_head_sha=HEAD, witness=self.witness,
        )
        self.assertEqual(selected["selected_sha256"], "NONE")
        self.assertEqual(list((self.install / "generations").iterdir()), [])

    def test_concurrent_install_lock_is_never_removed_by_loser(self):
        prepared = prepare_attested_guide_package(**self.args())
        publisher._managed_install_root(self.install, initialize=True)
        lock = self.install / ".install.lock"
        lock.write_text("other transaction", encoding="utf-8")
        with self.assertRaisesRegex(GuidePackagePublishBlocked, "already running"):
            install_attested_guide_package(
                prepared=prepared, install_root=self.install,
                build_head_sha=HEAD, witness=self.witness,
            )
        self.assertEqual(lock.read_text(encoding="utf-8"), "other transaction")

    def test_install_lock_does_not_mislabel_body_file_collision(self):
        publisher._managed_install_root(self.install, initialize=True)
        with self.assertRaisesRegex(FileExistsError, "generation collision"):
            with publisher._install_locked(self.install):
                raise FileExistsError("generation collision")
        self.assertFalse((self.install / publisher._INSTALL_LOCK).exists())

    def test_explicit_installed_rollback_is_cas_and_post_verified(self):
        prepared = prepare_attested_guide_package(**self.args())
        installed = install_attested_guide_package(
            prepared=prepared, install_root=self.install,
            build_head_sha=HEAD, witness=self.witness,
        )
        with self.assertRaisesRegex(GuidePackagePublishBlocked, "Stale"):
            rollback_installed_guide_package(
                install_root=self.install, expected_selected="b" * 64,
                build_head_sha=HEAD, witness=self.witness,
            )
        rollback = rollback_installed_guide_package(
            install_root=self.install,
            expected_selected=installed["selected_sha256"],
            build_head_sha=HEAD, witness=self.witness,
        )
        self.assertEqual(rollback["status"], "INSTALLED_PACKAGE_ROLLED_BACK")
        self.assertEqual(rollback["selected_sha256"], "NONE")
        selected = selected_installed_guide_package(
            install_root=self.install, build_head_sha=HEAD, witness=self.witness,
        )
        self.assertEqual(selected["status"], "NO_PACKAGE_INSTALLED")

    def test_rollback_deselects_revoked_package_without_reauthorizing_it(self):
        installed = install_attested_guide_package(
            prepared=prepare_attested_guide_package(**self.args()),
            install_root=self.install, build_head_sha=HEAD, witness=self.witness,
        )
        installed_sha = installed["selected_sha256"]

        def revoked(*_evidence):
            return False

        rollback_installed_guide_package(
            install_root=self.install, expected_selected=installed_sha,
            build_head_sha=HEAD, witness=revoked,
        )
        selected = selected_installed_guide_package(
            install_root=self.install, build_head_sha=HEAD, witness=revoked,
        )
        self.assertEqual(selected["selected_sha256"], "NONE")
        self.assertTrue((self.install / "generations" / installed_sha).is_dir())
        with self.assertRaises(GuidePackagePublishBlocked):
            rollback_installed_guide_package(
                install_root=self.install, expected_selected="NONE",
                restore_sha256=installed_sha, build_head_sha=HEAD, witness=revoked,
            )
        selected = selected_installed_guide_package(
            install_root=self.install, build_head_sha=HEAD, witness=revoked,
        )
        self.assertEqual(selected["selected_sha256"], "NONE")

    def test_explicit_rollback_stops_recovery_if_store_is_no_longer_managed(self):
        installed = install_attested_guide_package(
            prepared=prepare_attested_guide_package(**self.args()), install_root=self.install,
            build_head_sha=HEAD, witness=self.witness,
        )
        installed_sha = installed["selected_sha256"]
        rollback_installed_guide_package(
            install_root=self.install, expected_selected=installed_sha,
            build_head_sha=HEAD, witness=self.witness,
        )
        pointer = self.install / publisher._INSTALL_SELECTED
        foreign = self.install / "foreign.txt"

        def witness(*evidence):
            if json.loads(pointer.read_bytes())["selected_sha256"] == installed_sha:
                foreign.write_text("external content", encoding="utf-8")
            return self.witness(*evidence)

        with self.assertRaisesRegex(GuidePackagePublishBlocked, "manual review required"):
            rollback_installed_guide_package(
                install_root=self.install, expected_selected="NONE", restore_sha256=installed_sha,
                build_head_sha=HEAD, witness=witness,
            )
        self.assertEqual(foreign.read_text(encoding="utf-8"), "external content")
        self.assertEqual(json.loads(pointer.read_bytes())["selected_sha256"], installed_sha)
        with self.assertRaisesRegex(GuidePackagePublishBlocked, "Foreign file"):
            selected_installed_guide_package(
                install_root=self.install, build_head_sha=HEAD, witness=self.witness,
            )

    def test_install_two_generations_then_restore_previous_verified_package(self):
        prepared_one = prepare_attested_guide_package(**self.args())
        installed_one = install_attested_guide_package(
            prepared=prepared_one, install_root=self.install,
            build_head_sha=HEAD, witness=self.witness,
        )
        changed_source = source()
        changed_source["guides"][0]["steps"][0]["actions"][0]["text"] = (
            "Aller prudemment en [4,-7]"
        )
        preview_two = prepare_preview(
            changed_source, expected_guides=1, expected_steps=1,
        )
        staged_two = publish_candidate(
            preview_two, root=self.store,
            expected_selected=self.staged["candidate_sha256"],
        )
        out_two = self.root / "package-two"

        def both_sources(guide_id, digest, source_sha, head, certificate):
            return (guide_id == GUIDE and head == HEAD and certificate == CERT
                    and source_sha in {
                        self.preview["source_sha256"], preview_two["source_sha256"],
                    }
                    and isinstance(digest, str) and len(digest) == 64)

        prepared_two = prepare_attested_guide_package(
            candidate_root=self.store,
            expected_selected=staged_two["candidate_sha256"],
            route_id=GUIDE, destination=out_two,
            build_head_sha=HEAD, certificate_ref=CERT, witness=both_sources,
        )
        installed_two = install_attested_guide_package(
            prepared=prepared_two, install_root=self.install,
            expected_selected=installed_one["selected_sha256"],
            build_head_sha=HEAD, witness=both_sources,
        )
        self.assertNotEqual(
            installed_two["selected_sha256"], installed_one["selected_sha256"],
        )
        restored = rollback_installed_guide_package(
            install_root=self.install,
            expected_selected=installed_two["selected_sha256"],
            restore_sha256=installed_one["selected_sha256"],
            build_head_sha=HEAD, witness=both_sources,
        )
        self.assertEqual(restored["selected_sha256"], installed_one["selected_sha256"])
        selected = selected_installed_guide_package(
            install_root=self.install, build_head_sha=HEAD, witness=both_sources,
        )
        self.assertEqual(selected["selected_sha256"], installed_one["selected_sha256"])


if __name__ == "__main__":
    unittest.main()
