"""The LFS cache saves time and is never trusted (#590, 11/n)."""
from __future__ import annotations

import hashlib
import io
import os
import re
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tools import ci_lfs_cache as cache

ROOT = Path(__file__).resolve().parents[1]


class LfsCacheTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def commit(self, files: dict[str, str]) -> str:
        for name, text in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        for args in (["init", "-q"], ["add", "-A"],
                     ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                      "commit", "-qm", "x"]):
            subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)
        return cache.cache_key(self.root)

    def test_the_key_follows_the_images_of_data_and_nothing_else(self) -> None:
        first = self.commit({"data/a.png": "oid 1", "data/b.json": "1", "app/c.png": "1"})
        self.assertRegex(first, r"^atlas-lfs-data-v1-[0-9a-f]{64}$")
        self.assertEqual(self.commit({"data/b.json": "2", "app/c.png": "2"}), first)
        self.assertNotEqual(self.commit({"data/a.png": "oid 2"}), first)

    def test_without_any_image_there_is_no_key(self) -> None:
        with self.assertRaisesRegex(ValueError, "No LFS file"):
            self.commit({"data/b.json": "1"})

    def test_a_restored_object_with_other_bytes_is_deleted(self) -> None:
        good = hashlib.sha256(b"image").hexdigest()
        for name, data in ((good, b"image"), ("a" * 64, b"forged"), ("readme", b"x")):
            path = self.root / name[:2] / name[2:4] / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.assertEqual(cache.verify(self.root), {"kept": 1, "refused": 2})
        self.assertEqual([path.name for path in self.root.rglob("*") if path.is_file()], [good])
        self.assertEqual(cache.verify(self.root / "absent"), {"kept": 0, "refused": 0})

    def test_a_cache_that_cannot_be_entirely_verified_is_dropped(self) -> None:
        objects = self.root / ".git/lfs/objects"
        objects.mkdir(parents=True)
        (objects / "x").write_bytes(b"x")
        before = os.getcwd()
        self.addCleanup(os.chdir, before)
        os.chdir(self.root)
        with patch.object(cache, "verify", side_effect=PermissionError), redirect_stdout(io.StringIO()):
            self.assertEqual(cache.main(["verify"]), 0)
        self.assertFalse(objects.exists())

    def test_the_command_hands_the_key_to_the_workflow(self) -> None:
        output = self.root / "out"
        with patch.dict(os.environ, {"GITHUB_OUTPUT": str(output)}), redirect_stdout(io.StringIO()):
            self.assertEqual(cache.main(["key"]), 0)
        self.assertEqual(output.read_text(encoding="utf-8"), f"key={cache.cache_key(ROOT)}\n")

    def test_suffixes_are_those_of_gitattributes(self) -> None:
        listed = re.findall(r"(?m)^\*(\.\w+) filter=lfs", (ROOT / ".gitattributes").read_text(encoding="utf-8"))
        self.assertEqual(sorted(listed), sorted(cache.SUFFIXES))


class WiringTests(unittest.TestCase):
    SOURCE = (ROOT / ".github/workflows/phase-certification.yml").read_text(encoding="utf-8")

    def step(self, name: str) -> str:
        return self.SOURCE.split(f"      - name: {name}\n", 1)[1].split("\n      - name: ", 1)[0]

    def test_restored_objects_are_verified_before_the_unchanged_pull(self) -> None:
        names = ("Name the exact LFS images", "Restore the LFS images", "Verify the restored LFS images",
                 "Materialize certification LFS fixtures", "Keep the LFS images for the next certifications")
        places = [self.SOURCE.index(f"      - name: {name}\n") for name in names]
        self.assertEqual(places, sorted(places))
        self.assertIn('git lfs pull --include="data/**" --exclude=""', self.step(names[3]))
        self.assertIn("python -m tools.ci_lfs_cache verify", self.step(names[2]))
        for name in names[:3]:  # A cache problem never fails the certification.
            self.assertIn("continue-on-error: true", self.step(name))

    def test_only_main_writes_the_cache_and_only_after_a_real_download(self) -> None:
        self.assertEqual(self.SOURCE.count("uses: actions/cache/save@"), 1)
        self.assertNotRegex(self.SOURCE, r"uses: actions/cache@")
        condition = re.search(r"if: (.+)", self.step("Keep the LFS images for the next certifications"))[1]
        self.assertIn("github.event_name == 'push' && github.ref == 'refs/heads/main'", condition)
        self.assertIn("steps.lfs.outcome == 'success'", condition)
        self.assertIn("steps.lfs_cache.outputs.cache-hit != 'true'", condition)


if __name__ == "__main__":
    unittest.main()
