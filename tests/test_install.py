"""Direct regression tests for transactional release-slot restoration."""
from __future__ import annotations

import hashlib
from pathlib import Path
import tempfile
import unittest

from app.distribution import install
from app.distribution.release_client import UpdateError


class InstallRollbackTests(unittest.TestCase):
    def _pending(self, root: Path, metadata):
        entrypoint = "AtlasApp/AtlasApp.exe"
        old = install.slot_path(root, "v1-legacy") / entrypoint
        old.parent.mkdir(parents=True)
        old.write_bytes(b"MZ-legacy executable")
        candidate = install.slot_path(root, "v2-candidate") / entrypoint
        candidate.parent.mkdir(parents=True)
        candidate.write_bytes(b"MZ-failed")
        state = {
            "active": "v2-candidate", "previous": "v1-legacy", "pending": True,
            "entrypoint": entrypoint, "previous_entrypoint": entrypoint,
            "app_version": "v2", "data_version": "new", "schema_version": 1,
            "source_sha": "b" * 40,
            "entrypoint_size": candidate.stat().st_size,
            "entrypoint_sha256": hashlib.sha256(candidate.read_bytes()).hexdigest(),
            "previous_metadata": metadata,
        }
        install._write_state(root, state)
        return old, candidate, state

    def test_legacy_rollback_never_inherits_failed_candidate_metadata(self):
        for metadata in (None, {}, {"source_sha": "a" * 40, "app_version": "v1"}):
            with self.subTest(metadata=metadata), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                old, candidate, _ = self._pending(root, metadata)
                user = root / "user" / "progress.json"
                user.parent.mkdir()
                user.write_bytes(b'{"quest":42}')
                self.assertTrue(install.rollback_pending(root))
                restored = install.read_state(root)
                self.assertEqual(restored["active"], "v1-legacy")
                self.assertIsNone(restored["previous"])
                self.assertFalse(restored["pending"])
                self.assertEqual(restored["blocked_source_sha"], "b" * 40)
                self.assertEqual(install.active_executable(root), old)
                for key in ("entrypoint_size", "entrypoint_sha256", "data_version", "schema_version"):
                    self.assertNotIn(key, restored)
                for key in ("source_sha", "app_version"):
                    if metadata and key in metadata:
                        self.assertEqual(restored[key], metadata[key])
                    else:
                        self.assertNotIn(key, restored)
                self.assertFalse(install.rollback_pending(root))
                self.assertEqual(install.read_state(root), restored)
                self.assertEqual(old.read_bytes(), b"MZ-legacy executable")
                self.assertEqual(candidate.read_bytes(), b"MZ-failed")
                self.assertEqual(user.read_bytes(), b'{"quest":42}')

    def test_invalid_previous_metadata_refuses_state_change(self):
        for metadata in (False, [], {"active": "v3-foreign"},
                         {"pending": False}, {"entrypoint_size": 5},
                         {"entrypoint_sha256": "bad"}):
            with self.subTest(metadata=metadata), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                old, candidate, state = self._pending(root, metadata)
                state_bytes = (root / "state.json").read_bytes()
                with self.assertRaises(UpdateError):
                    install.rollback_pending(root)
                self.assertEqual((root / "state.json").read_bytes(), state_bytes)
                self.assertEqual(install.read_state(root), state)
                self.assertEqual(old.read_bytes(), b"MZ-legacy executable")
                self.assertEqual(candidate.read_bytes(), b"MZ-failed")


if __name__ == "__main__":
    unittest.main()
