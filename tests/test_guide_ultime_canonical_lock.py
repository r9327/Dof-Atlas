from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools import audit_guide_ultime_canonical_lock as lock_tool
from tools.audit_guide_ultime_canonical_dependencies import (
    BONTA_DEPENDENT_CHAPTERS,
    CANONICAL_BONTA_FILE,
    audit as audit_dependencies,
)
from tools.audit_guide_ultime_canonical_lock import (
    EXPECTED_LOCK_ID,
    EXPECTED_LOCK_SCHEMA_VERSION,
    EXPECTED_STAGE_COUNT,
    LOCK,
    MANIFEST,
    audit,
)


class GuideUltimeCanonicalLockTests(unittest.TestCase):
    def test_flat_route_matches_its_lock(self) -> None:
        report = audit()
        self.assertEqual(report["status"], "PASS", report["errors"])
        self.assertEqual(report["chapter_count"], 13)
        self.assertEqual(report["resolved_stage_count"], EXPECTED_STAGE_COUNT)
        self.assertEqual(report["locked_stage_count"], EXPECTED_STAGE_COUNT)

    def test_lock_identity_is_pinned_outside_json(self) -> None:
        lock = json.loads(LOCK.read_text(encoding="utf-8"))
        self.assertEqual(lock["schema_version"], EXPECTED_LOCK_SCHEMA_VERSION)
        self.assertEqual(lock["lock_id"], EXPECTED_LOCK_ID)

    def test_lock_matches_manifest_order_and_declared_counts(self) -> None:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        lock = json.loads(LOCK.read_text(encoding="utf-8"))
        chapters = sorted(manifest["canonical"]["chapters"], key=lambda row: int(row["order"]))
        self.assertEqual([(r["id"], r["file"]) for r in chapters], [(r["id"], r["file"]) for r in lock["chapters"]])
        for declared, locked in zip(chapters, lock["chapters"]):
            self.assertEqual(declared.get("stage_count"), locked["stage_count"], declared["id"])

    def test_every_designated_file_is_resolved_and_unversioned(self) -> None:
        lock = json.loads(LOCK.read_text(encoding="utf-8"))
        for row in [*lock["chapters"], *lock["supporting_routes"]]:
            with self.subTest(file=row["file"]):
                self.assertNotRegex(row["file"], r"_v\d+\.json$")
                payload = json.loads((lock_tool.BASE / row["file"]).read_text(encoding="utf-8"))
                self.assertIs(payload.get("resolved"), True)
                for key in ("base_file", "stage_patches", "stage_removals", "stage_imports", "insertions"):
                    self.assertNotIn(key, payload)

    def test_supporting_routes_cover_all_manifest_behavior_switches(self) -> None:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        lock = json.loads(LOCK.read_text(encoding="utf-8"))
        canonical = manifest["canonical"]
        support = {str(row["id"]): row for row in lock["supporting_routes"]}
        self.assertTrue({str(row["id"]) for row in canonical["conditional_routes"]}.issubset(support))
        for key in ("temporal_registry", "ocre_capture_registry", "ocre_final_route", "success_contracts"):
            self.assertEqual(support[key]["file"], canonical[key])

    def test_drift_stray_version_and_missing_file_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "manual"
            shutil.copytree(lock_tool.BASE, base)
            patches = (mock.patch.object(lock_tool, "BASE", base),
                       mock.patch.object(lock_tool, "MANIFEST", base / MANIFEST.name),
                       mock.patch.object(lock_tool, "LOCK", base / LOCK.name))
            for patch in patches:
                patch.start()
                self.addCleanup(patch.stop)
            self.assertEqual(audit()["status"], "PASS")

            (base / "incarnam_v3.json").write_text("{}", encoding="utf-8")
            codes = {e["code"] for e in audit()["errors"]}
            self.assertIn("undesignated_files", codes)
            (base / "incarnam_v3.json").unlink()

            path = base / "success_contracts.json"
            path.write_text(path.read_text(encoding="utf-8").replace("\n", "\n ", 1), encoding="utf-8")
            self.assertIn("locked_file_drift", {e["code"] for e in audit()["errors"]})

            path.unlink()
            self.assertIn("locked_file_missing", {e["code"] for e in audit()["errors"]})

    def test_fingerprint_ignores_windows_line_endings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            unix, windows = Path(tmp) / "a.json", Path(tmp) / "b.json"
            unix.write_bytes(b'{\n  "a": 1\n}\n')
            windows.write_bytes(b'{\r\n  "a": 1\r\n}\r\n')
            self.assertEqual(lock_tool.fingerprint(unix), lock_tool.fingerprint(windows))

    def test_canonical_hook_dependencies_never_use_legacy_bonta_snapshots(self) -> None:
        report = audit_dependencies()
        self.assertEqual(report["status"], "PASS", report["errors"])
        by_id = {row["id"]: row for row in report["chapters"]}
        for chapter_id in BONTA_DEPENDENT_CHAPTERS:
            self.assertEqual(by_id[chapter_id]["bonta_dependencies"], [CANONICAL_BONTA_FILE], chapter_id)


if __name__ == "__main__":
    unittest.main()
