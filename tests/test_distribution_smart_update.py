"""Smart installer: verified local reuse, ReFS CoW isolation and parallel transfers.

All tests use synthetic files: no network, no frozen Atlas binaries.
"""
from __future__ import annotations

from dataclasses import replace
import hashlib
import io
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.distribution import install, release_client
from app.distribution.install import (
    _copy_unchanged_verified, install_release, mark_healthy, read_state,
    rollback_pending, slot_path,
)
from app.distribution.manifest import DeltaManifest, ReleaseFile, parse_manifest
from app.distribution.release_client import RemoteRelease, UpdateError, download_archive
from scripts.windows.package_release import package_release

class Response(io.BytesIO):
    def __init__(self, payload: bytes, status: int = 200, headers=None):
        super().__init__(payload)
        self.status = status
        self.headers = headers or {}


def multipart_fixture(root: Path):
    app = root / "frozen"
    app.mkdir()
    (app / "AtlasApp.exe").write_bytes(b"MZ" + bytes(range(256)) * 8)
    with (
        patch("scripts.windows.package_release._MAX_GITHUB_RELEASE_ASSET_BYTES", 120),
        patch("scripts.windows.package_release._CHUNK_BYTES", 90),
    ):
        archive, metadata = package_release(
            app, root / "release", "a" * 40, "1.0", "2026.10", 1
        )
    manifest = parse_manifest(metadata.read_bytes())
    prefix = "https://github.com/r9327/Dof-Atlas-App/releases/download/v1/"
    remote = RemoteRelease(
        "v1", "", manifest.archive_size, manifest,
        part_urls=tuple(prefix + part.name for part in manifest.archive_parts),
    )
    return archive, manifest, remote



class ReuseInstallerTests(unittest.TestCase):
    def _package(self, root: Path, sha: str, version: str, *, change: bytes,
                 entrypoint: bytes = b"MZ-unchanged-release-entrypoint"):
        app = root / "frozen"
        app.mkdir(exist_ok=True)
        (app / "AtlasApp.exe").write_bytes(entrypoint)
        (app / "same.dat").write_bytes(b"unchanged immutable reference bytes" * 100)
        (app / "changed.dat").write_bytes(change)
        archive, manifest_path = package_release(
            app, root / version, sha, version, "2026.10", 1,
        )
        return archive, parse_manifest(manifest_path.read_bytes())

    def test_full_update_reuses_verified_file_and_preserves_rollback(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            first, original = self._package(root, "a" * 40, "v1", change=b"old")
            target = root / "runtime"
            self.assertTrue(install_release(target, first, original))
            mark_healthy(target)
            old_slot = read_state(target)["active"]
            second, newer = self._package(root, "b" * 40, "v2", change=b"new")
            reused: list[str] = []
            original_copy = install._copy_unchanged_verified

            def tracked(source, destination, entry, progress=None):
                reused.append(entry.path)
                return original_copy(source, destination, entry, progress)

            with patch.object(install, "_copy_unchanged_verified", side_effect=tracked):
                self.assertTrue(install_release(target, second, newer))
            self.assertIn("AtlasApp/same.dat", reused)
            self.assertIn("AtlasApp/AtlasApp.exe", reused)
            self.assertNotIn("AtlasApp/changed.dat", reused)  # no wasted copy
            latest_slot = slot_path(target, read_state(target)["active"])
            self.assertEqual((latest_slot / "AtlasApp/changed.dat").read_bytes(), b"new")
            self.assertEqual(
                (slot_path(target, old_slot) / "AtlasApp/changed.dat").read_bytes(), b"old"
            )
            self.assertTrue(rollback_pending(target))
            self.assertEqual(read_state(target)["active"], old_slot)

    def test_antivirus_locked_slot_activation_keeps_active_release_and_progress(self):
        """An OS sharing violation must never switch active state or lose data."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first, original = self._package(root, "a" * 40, "v1", change=b"old")
            runtime = root / "runtime"
            self.assertTrue(install_release(runtime, first, original))
            mark_healthy(runtime)
            before = read_state(runtime)
            progress = runtime / "user" / "quest_progress.json"
            progress.parent.mkdir(parents=True)
            progress.write_bytes(b'{"quest":42}')

            second, newer = self._package(root, "b" * 40, "v2", change=b"new")
            original_replace = install.os.replace

            def deny_locked_activation(source, destination):
                candidate = Path(source)
                installed = Path(destination)
                if (candidate.name.startswith(".atlas-install-")
                        and installed.parent == runtime / "versions"):
                    raise PermissionError("WinError 32: antivirus holds target")
                return original_replace(source, destination)

            with patch.object(install.os, "replace", side_effect=deny_locked_activation):
                with self.assertRaises(UpdateError):
                    install_release(runtime, second, newer)

            self.assertEqual(read_state(runtime), before)
            self.assertEqual(progress.read_bytes(), b'{"quest":42}')
            self.assertEqual(
                (slot_path(runtime, before["active"]) / "AtlasApp/changed.dat").read_bytes(),
                b"old",
            )
            self.assertFalse(list(runtime.glob(".atlas-install-*")))
            self.assertFalse(
                slot_path(runtime, f"{newer.app_version}-{newer.source_sha[:12]}").exists()
            )

            # Releasing the lock allows a normal retry; no corrupted slot was
            # promoted and no rollback/progress metadata was sacrificed.
            self.assertTrue(install_release(runtime, second, newer))
            self.assertEqual(read_state(runtime)["previous"], before["active"])
            self.assertEqual(progress.read_bytes(), b'{"quest":42}')

    def test_invalid_new_zip_preserves_active_state_and_progress(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            first, original = self._package(root, "a" * 40, "v1", change=b"old")
            runtime = root / "runtime"
            self.assertTrue(install_release(runtime, first, original))
            mark_healthy(runtime)
            before = read_state(runtime)
            progress = runtime / "user" / "quest_progress.json"
            progress.parent.mkdir(parents=True)
            progress.write_text('{"quest":12}', encoding="utf-8")
            second, newer = self._package(root, "b" * 40, "v2", change=b"new")
            second.write_bytes(b"corrupted zip")
            with self.assertRaises(UpdateError):
                install_release(runtime, second, newer)
            self.assertEqual(read_state(runtime), before)
            self.assertEqual(progress.read_text(encoding="utf-8"), '{"quest":12}')
            self.assertEqual(
                (slot_path(runtime, before["active"]) / "AtlasApp/changed.dat").read_bytes(),
                b"old",
            )
            self.assertFalse(list(runtime.glob(".atlas-install-*")))

    def test_verified_identical_version_never_reopens_an_archive(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            archive, manifest = self._package(root, "a" * 40, "v1", change=b"old")
            runtime = root / "runtime"
            self.assertTrue(install_release(runtime, archive, manifest))
            mark_healthy(runtime)
            before = read_state(runtime)
            archive.write_bytes(b"no longer a valid archive")
            with patch.object(install.zipfile, "ZipFile",
                              side_effect=AssertionError("should not unpack same version")):
                self.assertFalse(install_release(runtime, archive, manifest))
            self.assertEqual(read_state(runtime), before)
            self.assertFalse(list(runtime.glob(".atlas-install-*")))

    def test_state_write_failure_is_recoverable_without_losing_old_slot(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            first, original = self._package(root, "a" * 40, "v1", change=b"old")
            runtime = root / "runtime"
            self.assertTrue(install_release(runtime, first, original))
            mark_healthy(runtime)
            before = read_state(runtime)
            progress = runtime / "user" / "achievements.json"
            progress.parent.mkdir(parents=True)
            progress.write_text('{"achievement":7}', encoding="utf-8")
            second, newer = self._package(root, "b" * 40, "v2", change=b"new")
            with patch.object(install, "_write_state", side_effect=OSError("simulated full disk")):
                with self.assertRaises(UpdateError):
                    install_release(runtime, second, newer)
            self.assertEqual(read_state(runtime), before)
            self.assertEqual(progress.read_text(encoding="utf-8"), '{"achievement":7}')
            self.assertEqual(
                (slot_path(runtime, before["active"]) / "AtlasApp/changed.dat").read_bytes(),
                b"old",
            )
            self.assertFalse(list(runtime.glob(".atlas-install-*")))
            # The fully verified orphaned slot is reused directly: no second
            # decompress, no ZIP read and no multi-GB file copy.
            orphan = slot_path(runtime, f"{newer.app_version}-{newer.source_sha[:12]}")
            self.assertTrue(orphan.is_dir())
            with (
                patch.object(install.zipfile, "ZipFile",
                             side_effect=AssertionError("redundant archive extraction")),
                patch.object(install, "_copy_unchanged_verified",
                             side_effect=AssertionError("redundant staging copy")),
            ):
                self.assertTrue(install_release(runtime, second, newer))
            self.assertTrue(read_state(runtime)["pending"])
            self.assertTrue(rollback_pending(runtime))
            self.assertEqual(read_state(runtime)["active"], before["active"])
            self.assertEqual(progress.read_text(encoding="utf-8"), '{"achievement":7}')

    def test_launcher_recovers_verified_full_slot_without_network_or_extraction(self):
        from app.distribution import launcher

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            first, original = self._package(root, "a" * 40, "v1", change=b"old")
            runtime = root / "runtime"
            install_release(runtime, first, original)
            mark_healthy(runtime)
            stable_slot = read_state(runtime)["active"]
            profile = runtime / "user" / "character-progress.json"
            profile.parent.mkdir()
            profile.write_bytes(b'{"quest":99}')
            second, newer = self._package(root, "b" * 40, "v2", change=b"new")
            with patch.object(install, "_write_state", side_effect=OSError("disk full")):
                with self.assertRaises(UpdateError):
                    install_release(runtime, second, newer)
            self.assertEqual(read_state(runtime)["active"], stable_slot)
            steps: list[tuple[str, int]] = []
            remote = RemoteRelease("v2", "https://example.invalid/unused",
                                   second.stat().st_size, newer)
            with (
                patch.object(launcher, "ROOT", runtime),
                patch.object(launcher, "_LOCATION_ERROR", None),
                patch.object(launcher, "_logger", return_value=MagicMock()),
                patch.object(launcher, "_run_lock", return_value=MagicMock()),
                patch.object(launcher, "SingleInstanceGuard") as guard,
                patch.object(launcher, "recover_data_packs_on_launch"),
                patch.object(launcher, "latest_release", return_value=remote),
                patch.object(launcher, "download_archive",
                             side_effect=AssertionError("redundant network transfer")),
                patch.object(launcher, "ensure_space",
                             side_effect=AssertionError("redundant space reservation")),
                patch.object(launcher, "install_release",
                             side_effect=AssertionError("redundant extraction")),
                patch.object(launcher, "_launch_with_health", return_value=True) as launched,
                patch.object(launcher, "schedule_launcher_upgrade"),
                patch.object(launcher, "cleanup_verified_runtime", return_value=(0, 0)),
            ):
                guard.return_value.acquire.return_value = True
                launcher.run_update(lambda title, pct: steps.append((title, pct)))
            self.assertEqual(read_state(runtime)["source_sha"], newer.source_sha)
            self.assertFalse(read_state(runtime)["pending"])
            self.assertEqual(read_state(runtime)["previous"], stable_slot)
            self.assertTrue(any("recuperee" in title for title, _ in steps))
            self.assertEqual(steps[-1][1], 100)
            launched.assert_called_once()
            self.assertEqual(profile.read_bytes(), b'{"quest":99}')

    def test_orphan_slot_must_be_fully_verified_before_reuse(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            first, original = self._package(root, "a" * 40, "v1", change=b"old")
            runtime = root / "runtime"
            self.assertTrue(install_release(runtime, first, original))
            mark_healthy(runtime)
            stable = read_state(runtime)
            profile = runtime / "user" / "progress.json"
            profile.parent.mkdir()
            profile.write_text('{"quests":42}', encoding="utf-8")
            second, newer = self._package(root, "b" * 40, "v2", change=b"new")
            with patch.object(install, "_write_state", side_effect=OSError("disk full")):
                with self.assertRaises(UpdateError):
                    install_release(runtime, second, newer)
            orphan = slot_path(runtime, f"{newer.app_version}-{newer.source_sha[:12]}")
            # Same-size corruption must not pass a size-only shortcut.
            (orphan / "AtlasApp/changed.dat").write_bytes(b"bad")
            with (
                patch.object(install.zipfile, "ZipFile",
                             side_effect=AssertionError("must reject before extraction")),
                self.assertRaisesRegex(UpdateError, "Conflicting existing installation slot"),
            ):
                install_release(runtime, second, newer)
            self.assertFalse(list(runtime.glob(".atlas-install-*")))
            self.assertEqual(read_state(runtime), stable)
            self.assertEqual(profile.read_text(encoding="utf-8"), '{"quests":42}')

    def test_pending_rollback_is_idempotent_and_restores_metadata(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            first, original = self._package(root, "a" * 40, "v1", change=b"old", entrypoint=b"MZ-old")
            runtime = root / "runtime"
            install_release(runtime, first, original)
            mark_healthy(runtime)
            old = read_state(runtime)
            second, newer = self._package(root, "b" * 40, "v2", change=b"new", entrypoint=b"MZ-new release")
            install_release(runtime, second, newer)
            self.assertTrue(rollback_pending(runtime))
            rolled_back = read_state(runtime)
            self.assertFalse(rolled_back["pending"])
            self.assertEqual(rolled_back["active"], old["active"])
            self.assertEqual(rolled_back["source_sha"], old["source_sha"])
            self.assertEqual(rolled_back["entrypoint_size"], old["entrypoint_size"])
            self.assertEqual(rolled_back["entrypoint_sha256"], old["entrypoint_sha256"])
            self.assertEqual(install.active_executable(runtime).read_bytes(), b"MZ-old")
            self.assertEqual(rolled_back["blocked_source_sha"], newer.source_sha)
            self.assertFalse(rollback_pending(runtime))
            self.assertEqual(read_state(runtime), rolled_back)

    def test_failed_first_install_never_remains_active_and_keeps_user_data(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            runtime = root / "runtime"
            package, candidate = self._package(root, "a" * 40, "v1", change=b"bad")
            self.assertTrue(install_release(runtime, package, candidate))
            pending = read_state(runtime)
            unacknowledged = slot_path(runtime, pending["active"])
            self.assertTrue(unacknowledged.is_dir())
            self.assertTrue(pending["pending"])
            profile = runtime / "user" / "characters.json"
            profile.parent.mkdir()
            profile.write_bytes(b'{"level":200}')

            self.assertFalse(rollback_pending(runtime))
            failed = read_state(runtime)
            self.assertIsNone(failed["active"])
            self.assertIsNone(failed["previous"])
            self.assertFalse(failed["pending"])
            self.assertEqual(failed["blocked_source_sha"], candidate.source_sha)
            self.assertNotIn("entrypoint", failed)
            self.assertNotIn("source_sha", failed)
            self.assertIsNone(install.active_executable(runtime))
            self.assertTrue(unacknowledged.is_dir(), "Failed EXE remains for diagnosis")
            self.assertEqual(profile.read_bytes(), b'{"level":200}')
            self.assertFalse(rollback_pending(runtime))
            self.assertEqual(read_state(runtime), failed)

            corrected, fixed = self._package(root, "b" * 40, "v2", change=b"fixed")
            self.assertTrue(install_release(runtime, corrected, fixed))
            self.assertEqual(read_state(runtime)["source_sha"], fixed.source_sha)
            self.assertEqual(read_state(runtime)["previous"], None)
            mark_healthy(runtime)
            self.assertFalse(read_state(runtime)["pending"])
            self.assertEqual(profile.read_bytes(), b'{"level":200}')

    def test_first_launch_crash_marks_release_blocked_without_backup(self):
        from app.distribution import launcher

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            runtime = root / "runtime"
            package, candidate = self._package(root, "a" * 40, "v1", change=b"bad")
            remote = RemoteRelease("v1", "https://example.invalid/unused",
                                   package.stat().st_size, candidate)
            # Model the real *first* run: no pending slot at startup, then
            # download/install creates pending before the child crashes.
            self.assertIsNone(read_state(runtime)["active"])
            with (
                patch.object(launcher, "ROOT", runtime),
                patch.object(launcher, "_logger", return_value=MagicMock()),
                patch.object(launcher, "_run_lock", return_value=MagicMock()),
                patch.object(launcher, "SingleInstanceGuard") as guard,
                patch.object(launcher, "recover_data_packs_on_launch"),
                patch.object(launcher, "latest_release", return_value=remote),
                patch.object(launcher, "ensure_space"),
                patch.object(launcher, "download_archive", return_value=package) as download,
                patch.object(launcher, "_launch_with_health", return_value=False) as launch,
                patch.object(launcher, "mark_healthy",
                             side_effect=AssertionError("crash is never healthy")),
            ):
                guard.return_value.acquire.return_value = True
                with self.assertRaisesRegex(UpdateError, "n'a pas confirme son demarrage"):
                    launcher.run_update(lambda *_: None)
            download.assert_called_once()
            launch.assert_called_once()
            state = read_state(runtime)
            self.assertIsNone(state["active"])
            self.assertFalse(state["pending"])
            self.assertEqual(state["blocked_source_sha"], candidate.source_sha)

    def test_launcher_refuses_blocked_first_install_without_launch_or_download(self):
        from app.distribution import launcher

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            runtime = root / "runtime"
            package, candidate = self._package(root, "a" * 40, "v1", change=b"bad")
            install_release(runtime, package, candidate)
            self.assertFalse(rollback_pending(runtime))
            remote = RemoteRelease("v1", "https://example.invalid/unused",
                                   package.stat().st_size, candidate)
            with (
                patch.object(launcher, "ROOT", runtime),
                patch.object(launcher, "_logger", return_value=MagicMock()),
                patch.object(launcher, "_run_lock", return_value=MagicMock()),
                patch.object(launcher, "SingleInstanceGuard") as guard,
                patch.object(launcher, "recover_data_packs_on_launch"),
                patch.object(launcher, "latest_release", return_value=remote),
                patch.object(launcher, "download_archive",
                             side_effect=AssertionError("blocked release must not download")),
                patch.object(launcher, "_launch_with_health",
                             side_effect=AssertionError("failed EXE must not start")),
            ):
                guard.return_value.acquire.return_value = True
                with self.assertRaisesRegex(UpdateError, "a deja echoue"):
                    launcher.run_update(lambda *_: None)
            self.assertIsNone(read_state(runtime)["active"])
            self.assertEqual(read_state(runtime)["blocked_source_sha"], candidate.source_sha)

    def test_legacy_blocked_first_install_is_not_launched_as_healthy(self):
        from app.distribution import launcher

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            runtime = root / "runtime"
            package, candidate = self._package(root, "a" * 40, "v1", change=b"bad")
            install_release(runtime, package, candidate)
            legacy = read_state(runtime)
            legacy["pending"] = False
            legacy["blocked_source_sha"] = legacy["source_sha"]
            install._write_state(runtime, legacy)
            self.assertIsNone(install.active_executable(runtime))
            profile = runtime / "user" / "characters.json"
            profile.parent.mkdir()
            profile.write_bytes(b'{"dofus":2}')
            remote = RemoteRelease("v1", "https://example.invalid/unused",
                                   package.stat().st_size, candidate)
            messages = []
            with (
                patch.object(launcher, "ROOT", runtime),
                patch.object(launcher, "_logger", return_value=MagicMock()),
                patch.object(launcher, "_run_lock", return_value=MagicMock()),
                patch.object(launcher, "SingleInstanceGuard") as guard,
                patch.object(launcher, "recover_data_packs_on_launch"),
                patch.object(launcher, "latest_release", return_value=remote),
                patch.object(launcher, "download_archive",
                             side_effect=AssertionError("blocked version cannot download")),
                patch.object(launcher, "_launch_with_health",
                             side_effect=AssertionError("blocked EXE cannot spawn")),
            ):
                guard.return_value.acquire.return_value = True
                with self.assertRaisesRegex(UpdateError, "a deja echoue"):
                    launcher.run_update(lambda label, _pct: messages.append(label))
            self.assertIn("Version non validee bloquee", messages)
            state = read_state(runtime)
            self.assertIsNone(state["active"])
            self.assertFalse(state["pending"])
            self.assertEqual(state["blocked_source_sha"], candidate.source_sha)
            self.assertEqual(profile.read_bytes(), b'{"dofus":2}')
            self.assertFalse(rollback_pending(runtime))

    def test_rollback_rejects_damaged_old_exe_without_changing_state(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            first, original = self._package(root, "a" * 40, "v1", change=b"old")
            runtime = root / "runtime"
            install_release(runtime, first, original)
            mark_healthy(runtime)
            stable = read_state(runtime)
            profile = runtime / "user" / "progress.json"
            profile.parent.mkdir()
            profile.write_bytes(b'{"quests":23}')
            second, newer = self._package(root, "b" * 40, "v2", change=b"new")
            install_release(runtime, second, newer)
            pending = read_state(runtime)
            prior_exe = slot_path(runtime, stable["active"]) / "AtlasApp/AtlasApp.exe"
            original_bytes = prior_exe.read_bytes()
            try:
                prior_exe.write_bytes(b"MZ-corrupt")
                with self.assertRaisesRegex(UpdateError, "Previous rollback executable is corrupt"):
                    rollback_pending(runtime)
                self.assertEqual(read_state(runtime), pending)
                self.assertEqual(profile.read_bytes(), b'{"quests":23}')
            finally:
                prior_exe.write_bytes(original_bytes)
            self.assertTrue(rollback_pending(runtime))
            self.assertEqual(read_state(runtime)["active"], stable["active"])

    def test_rollback_rejects_missing_previous_exe(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            first, original = self._package(root, "a" * 40, "v1", change=b"old")
            runtime = root / "runtime"
            install_release(runtime, first, original)
            mark_healthy(runtime)
            old = read_state(runtime)["active"]
            second, newer = self._package(root, "b" * 40, "v2", change=b"new")
            install_release(runtime, second, newer)
            pending = read_state(runtime)
            (slot_path(runtime, old) / "AtlasApp/AtlasApp.exe").unlink()
            with self.assertRaisesRegex(UpdateError, "Previous rollback executable is missing"):
                rollback_pending(runtime)
            self.assertEqual(read_state(runtime), pending)

    def test_legacy_slot_without_index_avoids_speculative_full_copies(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            first, original = self._package(root, "a" * 40, "v1", change=b"old")
            target = root / "runtime"
            install_release(target, first, original)
            mark_healthy(target)
            old_slot = slot_path(target, read_state(target)["active"])
            (old_slot / ".atlas-file-index.json").unlink()
            second, newer = self._package(root, "b" * 40, "v2", change=b"new")
            with patch.object(
                install, "_copy_unchanged_verified",
                side_effect=AssertionError("legacy metadata must not trigger trial copies"),
            ):
                self.assertTrue(install_release(target, second, newer))

    def test_corrupted_reusable_file_falls_back_to_full_zip(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            first, original = self._package(root, "a" * 40, "v1", change=b"old")
            target = root / "runtime"
            install_release(target, first, original)
            mark_healthy(target)
            old_file = slot_path(target, read_state(target)["active"]) / "AtlasApp/same.dat"
            old_file.write_bytes(b"local damage")
            second, newer = self._package(root, "b" * 40, "v2", change=b"new")
            self.assertTrue(install_release(target, second, newer))
            current = slot_path(target, read_state(target)["active"]) / "AtlasApp/same.dat"
            self.assertEqual(current.read_bytes(), b"unchanged immutable reference bytes" * 100)

    def test_clone_result_is_rehashed_and_old_file_remains_independent(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            old, copied = root / "source.bin", root / "target.bin"
            old.write_bytes(b"immutable" * 300)
            entry = ReleaseFile("dummy", old.stat().st_size, hashlib.sha256(old.read_bytes()).hexdigest())

            def fake_cow(source, destination, size):
                self.assertEqual(size, entry.size)
                destination.write_bytes(source.read_bytes())  # emulate independent clone
                return True

            with patch.object(install, "clone_unchanged_cow", side_effect=fake_cow):
                _copy_unchanged_verified(old, copied, entry)
            old.write_bytes(b"changed after clone")
            self.assertEqual(copied.read_bytes(), b"immutable" * 300)

    def test_bad_clone_sha_never_becomes_installed(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            src, dest = root / "src", root / "dst"
            src.write_bytes(b"good")
            entry = ReleaseFile("x", 4, hashlib.sha256(b"good").hexdigest())
            def corrupt_clone(source, destination, size):
                destination.write_bytes(b"evil")
                return True
            with patch.object(install, "clone_unchanged_cow", side_effect=corrupt_clone):
                with self.assertRaisesRegex(UpdateError, "Cloned base file"):
                    _copy_unchanged_verified(src, dest, entry)

    def test_unsupported_windows_clone_is_optional_and_never_blocks(self):
        from app.distribution import file_clone
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            src, dest = root / "source", root / "dest"
            src.write_bytes(b"good")
            with (
                patch.object(file_clone.os, "name", "nt"),
                patch.object(file_clone, "_clone_unchanged_cow_impl",
                             side_effect=OSError("unsupported FSCTL")),
            ):
                self.assertFalse(file_clone.clone_unchanged_cow(src, dest, 4))
            self.assertFalse(dest.exists())

    def test_nonwindows_clone_never_hardlinks_or_allocates(self):
        from app.distribution.file_clone import clone_unchanged_cow
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            src, dst = root / "original", root / "cloned"
            src.write_bytes(b"source")
            with patch("app.distribution.file_clone.os.name", "posix"):
                self.assertFalse(clone_unchanged_cow(src, dst, 6))
            self.assertFalse(dst.exists())


class CleanupSafetyTests(unittest.TestCase):
    def test_keep_rollback_and_current_cache_remove_only_known_stale_files(self):
        from app.distribution.cleanup import cleanup_verified_runtime
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            first, original = ReuseInstallerTests()._package(root, "a" * 40, "v1", change=b"old")
            runtime = root / "runtime"
            install_release(runtime, first, original)
            mark_healthy(runtime)
            first_slot = read_state(runtime)["active"]
            second, newer = ReuseInstallerTests()._package(root, "b" * 40, "v2", change=b"new")
            install_release(runtime, second, newer)
            self.assertEqual(cleanup_verified_runtime(runtime), (0, 0))  # pending
            mark_healthy(runtime)
            third, latest = ReuseInstallerTests()._package(root, "c" * 40, "v3", change=b"newer")
            install_release(runtime, third, latest)
            mark_healthy(runtime)
            state = read_state(runtime)
            self.assertEqual(state["previous"], "v2-" + "b" * 12)
            caches = runtime / "downloads"
            caches.mkdir()
            stale = caches / ("a" * 20 + ".zip")
            stale.write_bytes(b"stale")
            current = caches / ("c" * 20 + ".zip")
            current.write_bytes(b"repair cache")
            unrelated = caches / "personal.zip"
            unrelated.write_bytes(b"keep")
            old_slot = slot_path(runtime, first_slot)
            self.assertTrue(old_slot.is_dir())
            self.assertEqual(cleanup_verified_runtime(runtime), (1, 1))
            self.assertFalse(old_slot.exists())
            self.assertTrue(slot_path(runtime, state["previous"]).is_dir())
            self.assertTrue(slot_path(runtime, state["active"]).is_dir())
            self.assertFalse(stale.exists())
            self.assertEqual(current.read_bytes(), b"repair cache")
            self.assertEqual(unrelated.read_bytes(), b"keep")

    def test_cleanup_removes_valid_stale_multipart_cache_but_keeps_current(self):
        from app.distribution.cleanup import cleanup_verified_runtime
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            first, manifest = ReuseInstallerTests()._package(
                root, "a" * 40, "v1", change=b"old"
            )
            runtime = root / "runtime"
            install_release(runtime, first, manifest)
            mark_healthy(runtime)
            downloads = runtime / "downloads"
            stale = downloads / ("b" * 20 + "-parts")
            stale.mkdir(parents=True)
            (stale / "atlas-windows.part0000").write_bytes(b"verified old part")
            (stale / "atlas-windows.part0001.download").write_bytes(b"resumable old part")
            current = downloads / ("a" * 20 + "-parts")
            current.mkdir()
            (current / "atlas-windows.part0000.download").write_bytes(b"active cache")
            self.assertEqual(cleanup_verified_runtime(runtime), (0, 1))
            self.assertFalse(stale.exists())
            self.assertTrue((current / "atlas-windows.part0000.download").is_file())

    def test_install_killed_half_way_leaves_nothing_after_the_next_healthy_launch(self):
        from app.distribution.cleanup import cleanup_verified_runtime
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            first, manifest = ReuseInstallerTests()._package(root, "a" * 40, "v1", change=b"old")
            runtime = root / "runtime"
            install_release(runtime, first, manifest)
            second, newer = ReuseInstallerTests()._package(root, "b" * 40, "v2", change=b"new")
            # A killed process never reaches the installer's own cleanup.
            with patch.object(install, "_commit_verified_slot", side_effect=OSError("power cut")), \
                    patch.object(install.os, "replace", side_effect=OSError("power cut")), \
                    patch.object(install.shutil, "rmtree"):
                with self.assertRaises(install.UpdateError):
                    install_release(runtime, second, newer)
            stage, = runtime.glob(".atlas-install-*")
            self.assertTrue((stage / "AtlasApp" / "AtlasApp.exe").is_file())
            foreign = runtime / ".atlas-install-perso_01"
            foreign.mkdir()
            (foreign / "notes.txt").write_text("keep")
            user = runtime / "user"
            user.mkdir()
            (user / "progress.json").write_text("{}")
            self.assertEqual(cleanup_verified_runtime(runtime), (0, 0))  # pending
            self.assertTrue(stage.is_dir())
            mark_healthy(runtime)
            self.assertEqual(cleanup_verified_runtime(runtime), (0, 1))
            self.assertFalse(stage.exists())
            self.assertTrue((foreign / "notes.txt").is_file())
            self.assertTrue((user / "progress.json").is_file())
            self.assertTrue(install.active_executable(runtime).is_file())

    def test_cleanup_refuses_unknown_part_cache_contents(self):
        from app.distribution.cleanup import cleanup_verified_runtime
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            first, manifest = ReuseInstallerTests()._package(root, "a" * 40, "v1", change=b"old")
            runtime = root / "runtime"
            install_release(runtime, first, manifest)
            mark_healthy(runtime)
            cache = runtime / "downloads" / ("b" * 20 + "-parts")
            cache.mkdir(parents=True)
            (cache / "foreign.txt").write_text("preserve")
            self.assertEqual(cleanup_verified_runtime(runtime), (0, 0))
            self.assertEqual((cache / "foreign.txt").read_text(), "preserve")

    def test_install_location_rejects_junction_like_root(self):
        from app.distribution import install_location
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "chosen"
            with patch.object(install_location, "_linked",
                              side_effect=lambda item: item == root):
                with self.assertRaisesRegex(UpdateError, "lien symbolique"):
                    install_location._valid_root(root)

    def test_cleanup_never_removes_unmarked_directories(self):
        from app.distribution.cleanup import cleanup_verified_runtime
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            first, original = ReuseInstallerTests()._package(root, "a" * 40, "v1", change=b"old")
            runtime = root / "runtime"
            install_release(runtime, first, original)
            mark_healthy(runtime)
            custom = runtime / "versions" / "unknown-custom"
            custom.mkdir()
            (custom / "notes").write_text("mine")
            cleanup_verified_runtime(runtime)
            self.assertTrue((custom / "notes").is_file())


class ParallelTransferTests(unittest.TestCase):
    def _small_delta_release(self, root: Path):
        _, manifest, _ = multipart_fixture(root)
        payload = b"synthetic verified differential payload"
        delta = DeltaManifest(
            "b" * 40, hashlib.sha256(payload).hexdigest(), len(payload),
            ("AtlasApp/AtlasApp.exe",),
        )
        release = RemoteRelease(
            "v1", "", manifest.archive_size, replace(manifest, delta=delta),
            delta_url="https://github.com/r9327/Dof-Atlas-App/releases/download/v1/atlas-delta.zip",
        )
        return release, payload

    def test_complete_corrupt_cached_delta_redownloads_in_place(self):
        # A full-size corrupt cache must not force the much larger full ZIP.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            release, payload = self._small_delta_release(root)
            cache = root / "cache"
            cache.mkdir()
            cached = cache / (release.manifest.source_sha[:20] + ".delta.zip.part")
            cached.write_bytes(b"X" * len(payload))
            with patch.object(
                release_client, "_open", return_value=Response(payload)
            ) as request:
                actual = download_archive(release, cache, differential=True)
            self.assertEqual(actual.read_bytes(), payload)
            request.assert_called_once_with(release.delta_url, {})

    def test_complete_valid_cached_delta_needs_no_network(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            release, payload = self._small_delta_release(root)
            cache = root / "cache"
            cache.mkdir()
            cached = cache / (release.manifest.source_sha[:20] + ".delta.zip.part")
            cached.write_bytes(payload)
            with patch.object(
                release_client, "_open", side_effect=AssertionError("Unexpected network")
            ):
                actual = download_archive(release, cache, differential=True)
            self.assertEqual(actual.read_bytes(), payload)

    def test_newly_downloaded_corrupt_delta_is_never_accepted(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            release, payload = self._small_delta_release(root)
            cache = root / "cache"
            with patch.object(
                release_client, "_open", return_value=Response(b"X" * len(payload))
            ):
                with self.assertRaisesRegex(UpdateError, "SHA-256 mismatch"):
                    download_archive(release, cache, differential=True)
            cached = cache / (release.manifest.source_sha[:20] + ".delta.zip.part")
            self.assertFalse(cached.exists())

    def test_multipart_network_bytes_and_verified_cache_zero_transfer(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            archive, manifest, remote = multipart_fixture(root)
            payloads = {
                url: (archive.parent / part.name).read_bytes()
                for url, part in zip(remote.part_urls, manifest.archive_parts)
            }
            events = []

            def record(name, **metrics):
                events.append((name, metrics))

            with (
                patch.object(release_client, "_open", side_effect=lambda url, headers=None: Response(payloads[url])),
                patch.object(release_client, "record_startup_event", side_effect=record),
            ):
                self.assertEqual(download_archive(remote, root / "cache").read_bytes(), archive.read_bytes())
                self.assertEqual(download_archive(remote, root / "cache").read_bytes(), archive.read_bytes())
            measured = [metrics for name, metrics in events if name == "multipart_archive_ready"]
            self.assertEqual(len(measured), 2)
            self.assertEqual(measured[0]["network_bytes"], sum(map(len, payloads.values())))
            self.assertEqual(measured[0]["cached_bytes"], 0)
            self.assertEqual(measured[1]["network_bytes"], 0)
            self.assertEqual(measured[1]["cached_bytes"], manifest.archive_size)

    def test_multipart_resume_only_counts_new_network_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            archive, manifest, remote = multipart_fixture(root)
            payloads = {
                url: (archive.parent / part.name).read_bytes()
                for url, part in zip(remote.part_urls, manifest.archive_parts)
            }
            part = manifest.archive_parts[0]
            prefix = len(payloads[remote.part_urls[0]]) // 2
            parts_dir = root / "cache" / (manifest.source_sha[:20] + "-parts")
            parts_dir.mkdir(parents=True)
            (parts_dir / (part.name + ".download")).write_bytes(payloads[remote.part_urls[0]][:prefix])
            events = []

            def serve(url, headers=None):
                if url == remote.part_urls[0]:
                    self.assertEqual(headers, {"Range": f"bytes={prefix}-"})
                    return Response(
                        payloads[url][prefix:], status=206,
                        headers={"Content-Range": f"bytes {prefix}-{part.size - 1}/{part.size}"},
                    )
                return Response(payloads[url])

            with (
                patch.object(release_client, "_open", side_effect=serve),
                patch.object(release_client, "record_startup_event",
                             side_effect=lambda name, **metrics: events.append((name, metrics))),
            ):
                self.assertEqual(download_archive(remote, root / "cache").read_bytes(), archive.read_bytes())
            measured = [m for name, m in events if name == "multipart_archive_ready"]
            self.assertEqual(len(measured), 1)
            self.assertEqual(measured[0]["network_bytes"], sum(map(len, payloads.values())) - prefix)
            self.assertEqual(measured[0]["cached_bytes"], prefix)

    def test_corrupt_complete_cached_part_redownloads_during_same_launch(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            archive, manifest, remote = multipart_fixture(root)
            payloads = {
                url: (archive.parent / part.name).read_bytes()
                for url, part in zip(remote.part_urls, manifest.archive_parts)
            }
            first_part = manifest.archive_parts[0]
            parts_dir = root / "cache" / (manifest.source_sha[:20] + "-parts")
            parts_dir.mkdir(parents=True)
            (parts_dir / (first_part.name + ".download")).write_bytes(b"X" * first_part.size)
            events = []

            with (
                patch.object(release_client, "_open",
                             side_effect=lambda url, headers=None: Response(payloads[url])),
                patch.object(release_client, "record_startup_event",
                             side_effect=lambda name, **metrics: events.append((name, metrics))),
            ):
                result = download_archive(remote, root / "cache")
            self.assertEqual(result.read_bytes(), archive.read_bytes())
            measured = [m for name, m in events if name == "multipart_archive_ready"]
            self.assertEqual(len(measured), 1)
            self.assertEqual(measured[0]["network_bytes"], sum(map(len, payloads.values())))
            self.assertEqual(measured[0]["cached_bytes"], 0)

    def test_retry_within_same_launch_not_counted_as_prior_cache(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            archive, manifest, remote = multipart_fixture(root)
            payloads = {
                url: (archive.parent / part.name).read_bytes()
                for url, part in zip(remote.part_urls, manifest.archive_parts)
            }
            first_url = remote.part_urls[0]
            prefix = len(payloads[first_url]) // 2
            attempts = 0
            events = []

            class DropsAfterFirstBlock(Response):
                def read(self, n=-1):
                    if self.tell() == 0:
                        return super().read(prefix)
                    raise OSError("synthetic interrupted first transfer")

            def serve(url, headers=None):
                nonlocal attempts
                if url != first_url:
                    return Response(payloads[url])
                attempts += 1
                if attempts == 1:
                    return DropsAfterFirstBlock(payloads[url])
                self.assertEqual(headers, {"Range": f"bytes={prefix}-"})
                part_size = len(payloads[url])
                return Response(
                    payloads[url][prefix:], status=206,
                    headers={"Content-Range": f"bytes {prefix}-{part_size - 1}/{part_size}"},
                )

            with (
                patch.object(release_client, "_open", side_effect=serve),
                patch.object(release_client.time, "sleep", return_value=None),
                patch.object(release_client, "record_startup_event",
                             side_effect=lambda name, **metrics: events.append((name, metrics))),
            ):
                result = download_archive(remote, root / "cache")
            self.assertEqual(attempts, 2)
            self.assertEqual(result.read_bytes(), archive.read_bytes())
            measured = [m for name, m in events if name == "multipart_archive_ready"]
            self.assertEqual(len(measured), 1)
            self.assertEqual(measured[0]["network_bytes"], sum(map(len, payloads.values())))
            self.assertEqual(measured[0]["cached_bytes"], 0)

    def test_full_part_then_socket_failure_is_not_counted_as_old_cache(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            archive, manifest, remote = multipart_fixture(root)
            payloads = {
                url: (archive.parent / part.name).read_bytes()
                for url, part in zip(remote.part_urls, manifest.archive_parts)
            }
            first_url = remote.part_urls[0]
            requests = []
            events = []

            class FullPartThenDisconnects(Response):
                def read(self, n=-1):
                    if self.tell() == 0:
                        return super().read(n)
                    raise OSError("connection failed after full body")

            def serve(url, headers=None):
                requests.append((url, headers))
                if url == first_url:
                    return FullPartThenDisconnects(payloads[url])
                return Response(payloads[url])

            with (
                patch.object(release_client, "_open", side_effect=serve),
                patch.object(release_client.time, "sleep", return_value=None),
                patch.object(release_client, "record_startup_event",
                             side_effect=lambda name, **metrics: events.append((name, metrics))),
            ):
                result = download_archive(remote, root / "cache")
            self.assertEqual(result.read_bytes(), archive.read_bytes())
            self.assertEqual(sum(1 for url, _ in requests if url == first_url), 1)
            measured = [m for name, m in events if name == "multipart_archive_ready"]
            self.assertEqual(len(measured), 1)
            self.assertEqual(measured[0]["network_bytes"], sum(map(len, payloads.values())))
            self.assertEqual(measured[0]["cached_bytes"], 0)

    def test_ignored_range_does_not_count_discarded_cached_prefix(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            archive, manifest, remote = multipart_fixture(root)
            payloads = {
                url: (archive.parent / part.name).read_bytes()
                for url, part in zip(remote.part_urls, manifest.archive_parts)
            }
            first_url = remote.part_urls[0]
            prefix = len(payloads[first_url]) // 2
            parts_dir = root / "cache" / (manifest.source_sha[:20] + "-parts")
            parts_dir.mkdir(parents=True)
            (parts_dir / (manifest.archive_parts[0].name + ".download")).write_bytes(payloads[first_url][:prefix])
            events = []

            def serve(url, headers=None):
                if url == first_url:
                    self.assertEqual(headers, {"Range": f"bytes={prefix}-"})
                return Response(payloads[url], status=200)

            with (
                patch.object(release_client, "_open", side_effect=serve),
                patch.object(release_client, "record_startup_event",
                             side_effect=lambda name, **metrics: events.append((name, metrics))),
            ):
                result = download_archive(remote, root / "cache")
            self.assertEqual(result.read_bytes(), archive.read_bytes())
            measured = [m for name, m in events if name == "multipart_archive_ready"]
            self.assertEqual(len(measured), 1)
            self.assertEqual(measured[0]["network_bytes"], sum(map(len, payloads.values())))
            self.assertEqual(measured[0]["cached_bytes"], 0)

    def test_parallel_multipart_is_bounded_and_sha_verified(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            archive, manifest, remote = multipart_fixture(root)
            payloads = {
                url: (archive.parent / part.name).read_bytes()
                for url, part in zip(remote.part_urls, manifest.archive_parts)
            }
            lock = threading.Lock()
            active = 0
            max_active = 0
            barrier = threading.Barrier(2, timeout=5)
            progress = []

            def serve(url, headers=None):
                nonlocal active, max_active
                with lock:
                    active += 1
                    max_active = max(max_active, active)
                try:
                    barrier.wait() if url in remote.part_urls[:2] else None
                    return Response(payloads[url])
                finally:
                    with lock:
                        active -= 1

            with (
                patch.object(release_client, "_PARALLEL_MIN_BYTES", 0),
                patch.object(release_client, "_MAX_PARALLEL_PARTS", 2),
                patch.object(release_client, "_open", side_effect=serve),
            ):
                result = download_archive(remote, root / "cache", lambda n, total: progress.append(n))
            self.assertEqual(result.read_bytes(), archive.read_bytes())
            self.assertEqual(max_active, 2)
            self.assertEqual(progress[-1], manifest.archive_size)
            self.assertEqual(progress, sorted(progress))
            with patch.object(release_client, "_open", side_effect=AssertionError("network")):
                self.assertEqual(download_archive(remote, root / "cache"), result)

    def test_ignored_range_restarts_part_without_rewinding_progress(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            archive, manifest, remote = multipart_fixture(root)
            payloads = {
                url: (archive.parent / part.name).read_bytes()
                for url, part in zip(remote.part_urls, manifest.archive_parts)
            }
            first_url = remote.part_urls[0]
            attempts = 0
            progress = []

            class InterruptedResponse(Response):
                def __init__(self, payload):
                    super().__init__(payload)
                    self._first = True

                def read(self, n=-1):
                    if self._first:
                        self._first = False
                        return super().read(max(1, len(self.getvalue()) // 2))
                    raise OSError("synthetic connection drop")

            def serve(url, headers=None):
                nonlocal attempts
                if url == first_url:
                    attempts += 1
                    if attempts == 1:
                        return InterruptedResponse(payloads[url])
                    self.assertEqual(
                        headers,
                        {"Range": f"bytes={len(payloads[url]) // 2}-"},
                    )
                    # The server disregards Range and sends a full HTTP 200.
                    return Response(payloads[url], status=200)
                return Response(payloads[url])

            with (
                patch.object(release_client, "_MAX_PARALLEL_PARTS", 1),
                patch.object(release_client, "time") as fake_time,
                patch.object(release_client, "_open", side_effect=serve),
            ):
                result = download_archive(
                    remote, root / "cache",
                    lambda done, total: progress.append(done),
                )
                fake_time.sleep.assert_called()
            self.assertEqual(attempts, 2)
            self.assertEqual(result.read_bytes(), archive.read_bytes())
            self.assertEqual(progress, sorted(progress))
            self.assertEqual(progress[-1], manifest.archive_size)

    def test_corrupted_parallel_part_does_not_create_full_archive(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            archive, manifest, remote = multipart_fixture(root)
            payloads = {
                url: (archive.parent / part.name).read_bytes()
                for url, part in zip(remote.part_urls, manifest.archive_parts)
            }
            payloads[remote.part_urls[0]] = b"X" * len(payloads[remote.part_urls[0]])
            with (
                patch.object(release_client, "_PARALLEL_MIN_BYTES", 0),
                patch.object(release_client, "_MAX_PARALLEL_PARTS", 2),
                patch.object(release_client, "_open", side_effect=lambda u, h=None: Response(payloads[u])),
            ):
                with self.assertRaises(UpdateError):
                    download_archive(remote, root / "cache")
            self.assertFalse((root / "cache" / ("a" * 20 + ".zip")).exists())


class FrozenCandidateWorkflowTests(unittest.TestCase):
    def test_windows_candidate_is_verified_and_only_a_request_reads_the_publisher_token(self):
        workflow = (
            Path(__file__).resolve().parents[1] /
            ".github/workflows/atlas-windows-distribution.yml"
        ).read_text(encoding="utf-8")
        # A candidate is only an unpublished exact-SHA artifact; the Stable
        # release path requires an explicit request on a certified main.
        self.assertIn("Validate full candidate ZIP and manifest integrity", workflow)
        self.assertIn("Upload unmerged full Windows distribution candidate", workflow)
        self.assertIn("atlas-windows-full-candidate-", workflow)
        # A candidate may only read the previous public manifest.
        # Actual frozen delta must be independently checked and preserved as a
        # candidate artifact, never published from a review branch.
        self.assertIn("inputs.publish == true && secrets.ATLAS_DISTRIBUTION_TOKEN || github.token", workflow)
        self.assertIn("DELTA_NOT_GENERATED:", workflow)
        self.assertIn("_verify_delta_members(delta_path, manifest)", workflow)
        self.assertIn("            dist-release/atlas-delta.zip", workflow)
        self.assertIn("if: inputs.publish == true", workflow)
        self.assertIn("--repo r9327/Dof-Atlas-App", workflow)


if __name__ == "__main__":
    unittest.main()
