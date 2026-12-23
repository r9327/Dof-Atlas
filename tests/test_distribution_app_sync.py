import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.windows import app_sync_branch as sync_branch

ROOT = Path(__file__).resolve().parents[1]


def git(folder, *args):
    return subprocess.run(["git", *args], cwd=folder, check=True, text=True,
                          capture_output=True).stdout.strip()


def write(folder, files):
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


class AppSyncBranchTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name)
        self.source, self.remote, self.app = base / "dev", base / "remote.git", base / "app"
        for folder in (self.source, self.app):
            folder.mkdir()
            git(folder, "init", "-q", "-b", "main")
            git(folder, "config", "user.name", "t")
            git(folder, "config", "user.email", "t@example.invalid")
        git(base, "init", "-q", "--bare", str(self.remote))
        write(self.source, {"main.py": "import app.core\n", "launch.py": "", "app/__init__.py": "",
                            "app/core.py": "VALUE = 2\n", "tools/private.py": ""})
        self.sha = self.commit(self.source, "source")
        # App: a permanent branch that diverged long ago from the published main.
        write(self.app, {"README.md": "app\n", "main.py": "old\n", "app/core.py": "VALUE = 0\n"})
        self.commit(self.app, "first release")
        git(self.app, "remote", "add", "origin", str(self.remote))
        git(self.app, "checkout", "-q", "-b", sync_branch.BRANCH)
        write(self.app, {"app/core.py": "VALUE = 'branch'\n", "stale.txt": "left over\n"})
        self.old_head = self.commit(self.app, "old sync")
        git(self.app, "checkout", "-q", "main")
        write(self.app, {"app/core.py": "VALUE = 1\n", "README.md": "app v2\n"})
        self.published = self.commit(self.app, "second release")
        git(self.app, "push", "-q", "origin", "main", sync_branch.BRANCH)
        git(self.app, "checkout", "-q", sync_branch.BRANCH)

    def commit(self, folder, message):
        git(folder, "add", "-A")
        git(folder, "commit", "-q", "-m", message)
        return git(folder, "rev-parse", "HEAD")

    def remote_ref(self, name):
        return git(self.remote, "rev-parse", f"refs/heads/{name}")

    def test_branch_receives_the_exact_source_and_keeps_its_history(self):
        head = sync_branch.sync(self.source, self.app, self.sha)
        self.assertEqual(self.remote_ref(sync_branch.BRANCH), head)
        files = git(self.app, "ls-tree", "-r", "--name-only", head).splitlines()
        self.assertEqual(files, ["README.md", "SOURCE_PROVENANCE.json", "app/__init__.py",
                                 "app/core.py", "launch.py", "main.py"])
        self.assertEqual(git(self.app, "show", f"{head}:app/core.py"), "VALUE = 2")
        self.assertEqual(git(self.app, "show", f"{head}:README.md"), "app v2")
        for parent in (self.old_head, self.published):
            git(self.app, "merge-base", "--is-ancestor", parent, head)

    def test_app_main_is_untouched_so_the_pull_request_stays_open(self):
        head = sync_branch.sync(self.source, self.app, self.sha)
        self.assertEqual(self.remote_ref("main"), self.published)
        with self.assertRaises(subprocess.CalledProcessError):
            git(self.app, "merge-base", "--is-ancestor", head, self.published)

    def test_a_second_sync_of_the_same_source_still_works(self):
        first = sync_branch.sync(self.source, self.app, self.sha)
        second = sync_branch.sync(self.source, self.app, self.sha)
        self.assertNotEqual(first, second)
        self.assertEqual(git(self.app, "diff", "--name-only", first, second), "")

    def test_outcome_is_an_empty_commit_with_the_run_link(self):
        head = sync_branch.sync(self.source, self.app, self.sha)
        for published, words in ((False, "échec, version précédente conservée"),
                                 (True, "EXE vert, publiée")):
            sync_branch.record(self.app, self.sha, published=published, run_url="https://run/1")
            message = git(self.app, "log", "-1", "--format=%B")
            self.assertIn(words, message)
            self.assertIn("https://run/1", message)
            self.assertEqual("Réparer dans r9327/Dof-Atlas" in message, not published)
        self.assertEqual(git(self.app, "diff", "--name-only", head, "HEAD"), "")
        self.assertEqual(self.remote_ref(sync_branch.BRANCH), git(self.app, "rev-parse", "HEAD"))

    def test_another_branch_or_sha_is_refused(self):
        with self.assertRaises(ValueError):
            sync_branch.sync(self.source, self.app, "HEAD")
        git(self.app, "checkout", "-q", "main")
        with self.assertRaises(RuntimeError):
            sync_branch.sync(self.source, self.app, self.sha)
        with self.assertRaises(RuntimeError):
            sync_branch.record(self.app, self.sha, published=True, run_url="x")

    def test_workflow_uses_the_same_permanent_branch(self):
        workflow = (ROOT / ".github/workflows/atlas-windows-distribution.yml").read_text(encoding="utf-8")
        self.assertEqual(workflow.count(f"ref: {sync_branch.BRANCH}\n"), 2)
        source = Path(sync_branch.__file__).read_text(encoding="utf-8")
        for forbidden in ('"--force', '"-f"', '"rebase"', "pulls/"):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
