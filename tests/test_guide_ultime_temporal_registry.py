from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from app.modules.encyclopedia.services.guide_ultime_temporal_registry import load_temporal_registry

ROOT = Path(__file__).resolve().parents[1]
ROUTE_BASE = ROOT / "data" / "routes" / "guide_ultime_manual"


class GuideUltimeTemporalRegistryTests(unittest.TestCase):
    def _write(self, root: Path, name: str, payload: dict) -> Path:
        path = root / name
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return path

    def test_entry_patch_deep_merges_without_losing_base_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root, "base.json", {
                "schema_version": 1,
                "entries": [
                    {"id": "pandawushu", "type": "fixed_delay_chain", "delay_policy": {"after": "Rokwa", "hours": 24}},
                    {"id": "weekly", "type": "weekly"},
                ],
            })
            path = self._write(root, "v2.json", {
                "schema_version": 2,
                "base_file": "base.json",
                "entry_patches": {
                    "pandawushu": {
                        "delay_policy": {"separate_intro_wait": True},
                        "intro_wait_policy": {"default_kamas": 50000},
                    }
                },
            })
            resolved = load_temporal_registry(path)
            entries = {row["id"]: row for row in resolved["entries"]}
            self.assertEqual(set(entries), {"pandawushu", "weekly"})
            self.assertEqual(entries["pandawushu"]["delay_policy"]["after"], "Rokwa")
            self.assertEqual(entries["pandawushu"]["delay_policy"]["hours"], 24)
            self.assertTrue(entries["pandawushu"]["delay_policy"]["separate_intro_wait"])
            self.assertEqual(entries["pandawushu"]["intro_wait_policy"]["default_kamas"], 50000)
            self.assertEqual(resolved["_resolved_from"], ["base.json", "v2.json"])

    def test_entry_insertion_appends_new_timer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root, "base.json", {"entries": [{"id": "known", "type": "daily"}]})
            path = self._write(root, "v2.json", {
                "base_file": "base.json",
                "entry_insertions": [{"id": "frigost_vaccine_expiry", "type": "fixed_delay", "days": 7}],
            })
            resolved = load_temporal_registry(path)
            entries = {row["id"]: row for row in resolved["entries"]}
            self.assertEqual(set(entries), {"known", "frigost_vaccine_expiry"})
            self.assertEqual(entries["frigost_vaccine_expiry"]["days"], 7)
            self.assertEqual(resolved["_resolved_from"], ["base.json", "v2.json"])

    def test_duplicate_entry_insertion_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root, "base.json", {"entries": [{"id": "known", "type": "daily"}]})
            path = self._write(root, "v2.json", {"base_file": "base.json", "entry_insertions": [{"id": "known", "type": "weekly"}]})
            with self.assertRaises(ValueError):
                load_temporal_registry(path)

    def test_insertion_without_id_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root, "base.json", {"entries": [{"id": "known"}]})
            path = self._write(root, "v2.json", {"base_file": "base.json", "entry_insertions": [{"type": "weekly"}]})
            with self.assertRaises(ValueError):
                load_temporal_registry(path)

    def test_unknown_entry_patch_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root, "base.json", {"entries": [{"id": "known"}]})
            path = self._write(root, "v2.json", {"base_file": "base.json", "entry_patches": {"typo": {"delay": 24}}})
            with self.assertRaises(KeyError):
                load_temporal_registry(path)

    def test_composition_cycle_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root, "a.json", {"base_file": "b.json", "entry_patches": {}})
            path = self._write(root, "b.json", {"base_file": "a.json", "entry_patches": {}})
            with self.assertRaises(ValueError):
                load_temporal_registry(path)


if __name__ == "__main__":
    unittest.main()
