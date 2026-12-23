"""Keep the permanent DEV -> APP pull request (Dof-Atlas-App#4) up to date.

``sync`` puts the exact source on the PR branch before the EXE is built.
``record`` adds the outcome as an empty commit, visible in the PR timeline.
Neither closes, merges, rebases or force-pushes: the PR stays open and Draft.
"""
from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path

from .certify_app_export import certify
from .export_app_repository import export

BRANCH = "sync/dev271-launcher-branding-20261027"
_SHA = re.compile(r"[a-f0-9]{40}\Z")


def _git(repository: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repository, check=True, text=True,
                          capture_output=True, encoding="utf-8").stdout.strip()


def _check(repository: Path, source_sha: str) -> None:
    if not _SHA.fullmatch(source_sha):
        raise ValueError("Invalid immutable source SHA")
    if _git(repository, "branch", "--show-current") != BRANCH:
        raise RuntimeError("Not on the permanent DEV -> APP branch")


def sync(root: Path, repository: Path, source_sha: str) -> str:
    """Replace the branch content by the App main content plus the exact source."""
    _check(repository, source_sha)
    _git(repository, "fetch", "--quiet", "origin", "main")
    # The mirror is generated: keep both histories, take no content from the old branch.
    _git(repository, "merge", "--no-ff", "--no-commit", "-s", "ours", "FETCH_HEAD")
    _git(repository, "read-tree", "-u", "--reset", "FETCH_HEAD")
    export(root, repository, source_sha)
    certify(root, repository, source_sha)
    _git(repository, "add", "-A")
    _git(repository, "commit", "--quiet", "--allow-empty", "-m",
         f"sync: version {source_sha[:12]} à construire\n\nSource : r9327/Dof-Atlas@{source_sha}")
    _git(repository, "push", "--quiet", "origin", f"HEAD:{BRANCH}")
    return _git(repository, "rev-parse", "HEAD")


def record(repository: Path, source_sha: str, *, published: bool, run_url: str) -> str:
    """Write the outcome on the pull request branch, without touching its content."""
    _check(repository, source_sha)
    title = (f"version {source_sha[:12]} : EXE vert, publiée" if published else
             f"version {source_sha[:12]} : échec, version précédente conservée")
    detail = ("" if published else
              "\nRéparer dans r9327/Dof-Atlas puis relancer la synchro.")
    _git(repository, "commit", "--quiet", "--allow-empty", "-m",
         f"{title}\n\nDétail : {run_url}{detail}")
    _git(repository, "push", "--quiet", "origin", f"HEAD:{BRANCH}")
    return title


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("sync", "record"):
        command = commands.add_parser(name)
        command.add_argument("--repository", type=Path, required=True)
        command.add_argument("--source-sha", required=True)
    commands.choices["sync"].add_argument("--root", type=Path, default=Path("."))
    commands.choices["record"].add_argument("--published", choices=("true", "false"), required=True)
    commands.choices["record"].add_argument("--run-url", required=True)
    args = parser.parse_args()
    if args.command == "sync":
        print("PR #4 updated:", sync(args.root, args.repository, args.source_sha))
    else:
        print(record(args.repository, args.source_sha,
                     published=args.published == "true", run_url=args.run_url))


if __name__ == "__main__":
    main()
