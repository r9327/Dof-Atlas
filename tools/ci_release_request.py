"""Find the Phase Certification run that allows a requested App release.

The owner asks for a release by hand, so no ``workflow_run`` event exists. This
script looks the run up on GitHub and writes it in the same event shape;
``tools.ci_main_phase_evidence`` stays the only judge of that proof.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import urllib.error
import urllib.request

_REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_SHA = re.compile(r"^[0-9a-f]{40}$")
_RUNS = "actions/workflows/phase-certification.yml/runs"


def select_certification(runs_response: dict, *, source_sha: str) -> dict:
    """Return the latest main push run of this SHA, only if it passed."""
    runs = runs_response.get("workflow_runs") if isinstance(runs_response, dict) else None
    if not isinstance(runs, list):
        raise ValueError("Réponse GitHub illisible pour la certification.")
    matching = [run for run in runs if isinstance(run, dict)
                and run.get("head_sha") == source_sha and run.get("event") == "push"
                and run.get("head_branch") == "main" and type(run.get("id")) is int]
    if not matching:
        raise ValueError(f"main ({source_sha[:12]}) n'a pas encore de certification.")
    latest = max(matching, key=lambda run: run["id"])
    if latest.get("status") != "completed":
        raise ValueError(f"La certification de main ({source_sha[:12]}) tourne encore : "
                         "relancer la synchro quand elle est verte.")
    if latest.get("conclusion") != "success":
        raise ValueError(f"La certification de main ({source_sha[:12]}) n'est pas verte "
                         f"({latest.get('conclusion')}) : réparer avant de publier.")
    return latest


def build_event(*, repository: str, source_sha: str, main_sha: str,
                runs_response: dict) -> dict:
    if not _REPO.fullmatch(repository) or not _SHA.fullmatch(source_sha):
        raise ValueError("Dépôt ou SHA invalide.")
    if main_sha != source_sha:
        raise ValueError("main a avancé depuis la demande : relancer la synchro.")
    run = select_certification(runs_response, source_sha=source_sha)
    return {"repository": run.get("repository"), "workflow_run": run}


def _get(repository: str, path: str, token: str) -> dict:
    if not token:
        raise ValueError("GITHUB_TOKEN en lecture requis.")
    request = urllib.request.Request(
        f"https://api.github.com/repos/{repository}/{path}",
        headers={"Accept": "application/vnd.github+json",
                 "Authorization": "Bearer " + token,
                 "X-GitHub-Api-Version": "2022-11-28",
                 "User-Agent": "Dof-Atlas-Release-Request"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read(3_000_000))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--source-sha", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    args.output.unlink(missing_ok=True)
    try:
        if not _REPO.fullmatch(args.repo) or not _SHA.fullmatch(args.source_sha):
            raise ValueError("Dépôt ou SHA invalide.")
        token = os.getenv("GITHUB_TOKEN", "")
        main_sha = _get(args.repo, "commits/main", token).get("sha", "")
        runs = _get(args.repo, f"{_RUNS}?branch=main&event=push&per_page=50"
                               f"&head_sha={args.source_sha}", token)
        event = build_event(repository=args.repo, source_sha=args.source_sha,
                            main_sha=main_sha, runs_response=runs)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(event), encoding="utf-8")
    except (OSError, ValueError, urllib.error.URLError) as exc:
        print(f"::error::Synchro refusée. {exc}")
        return 2
    print(f"Certification trouvée : {event['workflow_run'].get('html_url')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
