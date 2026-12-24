"""Flattening contract of the stacked manual route, on a small invented route."""
from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from app.modules.encyclopedia.services.guide_ultime_manual_route import (
    clear_manual_route_cache,
    load_manual_chapter,
)
from tools.guide_base import manual_flatten as flatten

STAGE = lambda sid, title: {"id": sid, "title": title, "route": [{"do": f"Faire {title}"}]}  # noqa: E731

STACK = {
    "manifest_v1.json": {
        "canonical": {
            "chapters": [{"order": 0, "id": "alpha", "file": "alpha_v2.json", "stage_count": 3}],
            "conditional_routes": [{"id": "order_rank20", "file": "order_rank20_v1.json"}],
            "temporal_registry": "temporal_registry_v2.json",
        },
        "superseded": [{"file": "alpha_v1.json", "by": "alpha_v2.json"}],
    },
    "alpha_v1.json": {"route_id": "guide_ultime_manual_alpha_v1", "stages": [STAGE("A-1", "un"), STAGE("A-2", "deux")],
                      "depends_on": ["temporal_registry_v1.json"]},
    "alpha_v2.json": {
        "route_id": "guide_ultime_manual_alpha_v2", "base_file": "alpha_v1.json", "supersedes": "alpha_v1.json",
        "depends_on": ["temporal_registry_v2.json", "order_rank20_v1.json"],
        "stage_patches": {"A-2": {"replace": {"title": "deux bis"}}},
        "insertions": [{"after": "A-2", "stage": STAGE("A-3", "trois")}],
        "rules": ["La prose garde temporal_registry_v1 telle quelle."],
    },
    "order_rank20_v1.json": {"route_id": "order_rank20_v1", "trigger": {"minimum_rank": 20}},
    "temporal_registry_v1.json": {"entries": [{"id": "t1", "wait": 1}]},
    "temporal_registry_v2.json": {"base_file": "temporal_registry_v1.json",
                                  "entry_patches": {"t1": {"wait": 2}}},
    "orphan_v1.json": {"stages": []},
    **{name: {"tool_data": [1]} for name in flatten.EXTRA_FILES},
}


def write_stack(directory: Path) -> None:
    for name, payload in STACK.items():
        (directory / name).write_text(json.dumps(payload), encoding="utf-8")


def run(directory: Path, *args: str) -> tuple[int, dict]:
    out = io.StringIO()
    with redirect_stdout(out):
        code = flatten.main(["--manual-dir", str(directory), *args])
    return code, json.loads(out.getvalue())


class ManualFlattenTests(unittest.TestCase):
    def setUp(self) -> None:
        clear_manual_route_cache()
        self.addCleanup(clear_manual_route_cache)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        write_stack(self.dir)

    def test_check_writes_nothing(self) -> None:
        code, report = run(self.dir)
        self.assertEqual((code, report["status"], report["stages"]), (0, "PASS", 3))
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), sorted(STACK))

    def test_write_keeps_resolved_stages_and_removes_the_stack(self) -> None:
        before = load_manual_chapter(self.dir / "alpha_v2.json")["stages"]
        code, report = run(self.dir, "--write")
        self.assertEqual(code, 0)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), [
            "alpha.json", "dofus_argente_coverage.json", "manifest_v1.json",
            "order_rank20.json", "success_contracts_pandala.json", "temporal_registry.json"])
        self.assertEqual(report["removed"], 8)  # six stacked files and two versioned tool files
        clear_manual_route_cache()
        alpha = load_manual_chapter(self.dir / "alpha.json")
        self.assertEqual(alpha["stages"], before)
        self.assertEqual([s["title"] for s in alpha["stages"]], ["un", "deux bis", "trois"])
        raw = json.loads((self.dir / "alpha.json").read_text(encoding="utf-8"))
        self.assertIs(raw["resolved"], True)
        for key in ("base_file", "supersedes", "stage_patches", "insertions"):
            self.assertNotIn(key, raw)
        self.assertEqual(raw["route_id"], "guide_ultime_manual_alpha_v2")  # ids keyed by saved progress
        self.assertEqual(json.loads((self.dir / "temporal_registry.json").read_text())["entries"],
                         [{"id": "t1", "wait": 2}])

    def test_whole_file_names_are_renamed_prose_is_kept(self) -> None:
        run(self.dir, "--write")
        raw = json.loads((self.dir / "alpha.json").read_text(encoding="utf-8"))
        self.assertEqual(raw["depends_on"], ["temporal_registry.json", "order_rank20.json"])
        self.assertEqual(raw["rules"], ["La prose garde temporal_registry_v1 telle quelle."])
        manifest = json.loads((self.dir / "manifest_v1.json").read_text(encoding="utf-8"))
        canonical = manifest["canonical"]
        self.assertEqual(canonical["chapters"][0]["file"], "alpha.json")
        self.assertEqual(canonical["conditional_routes"][0]["file"], "order_rank20.json")
        self.assertEqual(canonical["temporal_registry"], "temporal_registry.json")
        self.assertNotIn("superseded", manifest)
        self.assertEqual(manifest["storage"]["layout"], "resolved_flat")

    def test_second_run_is_a_no_op(self) -> None:
        run(self.dir, "--write")
        code, report = run(self.dir, "--write")
        self.assertEqual((code, report["status"]), (0, "already_flat"))

    def test_any_reload_difference_writes_nothing(self) -> None:
        real = flatten.flatten

        def lossy(resolved: dict) -> dict:
            flat = real(resolved)
            if flat.get("stages"):
                flat["stages"] = flat["stages"][:-1]
            return flat

        with mock.patch.object(flatten, "flatten", lossy):
            code, report = run(self.dir, "--write")
        self.assertEqual((code, report["status"]), (1, "FAIL"))
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), sorted(STACK))


if __name__ == "__main__":
    unittest.main()
