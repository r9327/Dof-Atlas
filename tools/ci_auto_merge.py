"""Automatic merge, one pull request at a time (#661). Delivered switched off.

Each run reads GitHub again and does at most one thing: merge the PR that is ready,
or update the next one from main. Nothing is remembered between two runs. Every
doubt means "do nothing". GitHub's own "auto-merge" is not used: it counts a skipped
check as green, ignores the state of main and has no notion of one PR at a time.

Without ``--execute`` nothing is written. PR titles and bodies are untrusted text:
they are matched and escaped, never executed.
"""
from __future__ import annotations

import argparse
from collections.abc import Callable
import datetime as dt
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any
import unicodedata
import urllib.error
import urllib.request

from tools.ci_delivery_guard import REPORT_END, REPORT_START, DeliveryError, enclosed_json
from tools.ci_failure_report import RED, clean
from tools.ci_pr_proof import GitHub, Refused

REPOSITORY = "r9327/Dof-Atlas"
SWITCH = "ATLAS_AUTO_MERGE"
ACTIONS_APP = 15368
PHASE = ".github/workflows/phase-certification.yml"
# Never fewer than these, whatever the ruleset says; the ruleset may only add some.
REQUIRED = {
    "Public PR / Safe Validation": PHASE,
    "Certification Policy / Merge Gate": PHASE,
    "Doctor / CI Verdict": PHASE,
    "Atlas Delivery Guard / Delivery Contract": ".github/workflows/delivery-guard.yml",
}
# The validation of main. An advisory workflow of main is not listed here.
MAIN = {PHASE: "push", ".github/workflows/app-ci.yml": "workflow_run"}
# Permanent source -> Dof-Atlas-App pull request (scripts/windows/app_sync_branch.py).
SYNC_PREFIX = "sync/"
HOLD = re.compile(r"\bpermanent\b|\b(?:ne (?:pas|jamais)|jamais) (?:la |le )?(?:fusionner|merger)\b"
                  r"|\bne jamais fermer, fusionner\b|\bne doit (?:pas|jamais) etre fusionnee?\b"
                  r"|\b(?:do not|don't|never) merge\b|\bno[- ]merge\b")
MERGEABLE = frozenset({"clean", "unstable", "has_hooks"})
# Checks of a new commit take a moment to appear: until then the queue waits for them.
STARTING = dt.timedelta(minutes=15)
# Red for its own reasons (a mergeability GitHub has not computed yet), never a proof.
ADVISORY = frozenset({"PR / Branch Drift (advisory)"})

Fetch = Callable[[str], Any]


def _plain(text: object) -> str:
    folded = unicodedata.normalize("NFKD", str(text or "")).casefold()
    return "".join(char for char in folded if not unicodedata.combining(char)).replace("\u2019", "'")


def excluded(pr: dict[str, Any]) -> str:
    """Why this PR never enters the queue; empty when it may."""
    head, author = pr["head"], pr["user"]
    if pr["state"] != "open" or pr["base"]["ref"] != "main":
        return "ne vise pas main"
    # A marker counts in the title or a label, and in the body when it opens a line.
    marks = [pr["title"], *(label["name"] for label in pr["labels"])]
    openings = [re.sub(r"^\W+", "", line)[:80] for line in str(pr["body"] or "").splitlines()]
    if any(HOLD.search(_plain(text)) for text in marks) or any(
            HOLD.match(_plain(text)) for text in openings):
        return "marquée permanente ou à ne pas fusionner"
    if pr["draft"] is not False:
        return "brouillon"
    if author["type"] != "User" or head["ref"].startswith("dependabot/"):
        return "PR de robot (Dependabot compris)"
    if (head["repo"] or {}).get("full_name") != pr["base"]["repo"]["full_name"]:
        return "vient d'un autre dépôt"
    if head["ref"].startswith(SYNC_PREFIX):
        return "PR de synchro vers Dof-Atlas-App"
    return ""


def _pages(fetch: Fetch, path: str, key: str) -> list[dict[str, Any]]:
    """Every row of a listing; an incomplete answer is a refusal, not a shorter list."""
    rows: list[dict[str, Any]] = []
    for page in range(1, 11):
        answer = fetch(f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}")
        found = answer[key] if key else answer
        rows += found
        if len(found) < 100:
            if key and answer["total_count"] != len(rows):
                raise Refused("INCOMPLETE_LISTING")
            return rows
    raise Refused("OVERSIZED_LISTING")


def _latest(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    return max(rows, key=lambda row: row["id"], default=None)


def _outcome(row: dict[str, Any] | None) -> str:
    """success, pending, absent or the exact bad conclusion: skipped is not green."""
    if row is None:
        return "absent"
    return str(row["conclusion"]) if row["status"] == "completed" else "pending"


def main_state(fetch: Fetch, sha: str) -> tuple[str, str]:
    """GREEN, PENDING or RED for this exact commit of main."""
    runs = _pages(fetch, f"actions/runs?head_sha={sha}", "workflow_runs")
    outcomes = {path: _outcome(_latest([
        run for run in runs if run["path"] == path and run["event"] == event
        and run["head_branch"] == "main"])) for path, event in MAIN.items()}
    detail = ", ".join(f"{path.rsplit('/', 1)[-1]} : {state}" for path, state in outcomes.items())
    if all(state == "success" for state in outcomes.values()):
        return "GREEN", detail
    waiting = all(state in {"success", "pending", "absent"} for state in outcomes.values())
    return "PENDING" if waiting else "RED", detail


def required_checks(fetch: Fetch) -> dict[str, str | None]:
    """Required check -> workflow that must have published it, when known."""
    checks: dict[str, str | None] = dict(REQUIRED)
    for rule in fetch("rules/branches/main"):
        if rule["type"] == "required_status_checks":
            for row in rule["parameters"]["required_status_checks"]:
                checks.setdefault(row["context"], None)
    return checks


def check_states(fetch: Fetch, sha: str, required: dict[str, str | None]
                 ) -> tuple[dict[str, str], dict[str, str]]:
    """Required checks, from the expected workflow only; then the others not finished or red."""
    runs = _pages(fetch, f"actions/runs?head_sha={sha}", "workflow_runs")
    suites = {run["check_suite_id"]: run["path"] for run in runs if run["event"] == "pull_request"}
    rows = _pages(fetch, f"commits/{sha}/check-runs?filter=all", "check_runs")
    states = {}
    for name, path in required.items():
        same = [row for row in rows if row["name"] == name and row["head_sha"] == sha
                and row["app"]["id"] == ACTIONS_APP
                and (path is None or suites.get(row["check_suite"]["id"]) == path)]
        state = _outcome(_latest(same))
        # A job is listed only once its dependencies are done: its workflow still runs.
        if state == "absent" and any(run["status"] != "completed" and run["event"] == "pull_request"
                                     and path in (None, run["path"]) for run in runs):
            state = "pending"
        states[name] = state
    others: dict[tuple[str, Any], list[dict[str, Any]]] = {}
    for row in rows:
        if (path := suites.get(row["check_suite"]["id"])) and row["name"] not in {*required, *ADVISORY}:
            others.setdefault((row["name"], path), []).append(row)
    last = {name: _outcome(_latest(same)) for (name, _path), same in others.items()}
    return states, {name: state for name, state in last.items() if state in {"pending", *RED}}


def _read(fetch: Fetch, number: int, main: str, required: dict[str, str | None],
          now: dt.datetime, pause: Callable[[float], None]) -> dict[str, Any]:
    """One candidate: MERGE, UPDATE, WAIT (holds the queue) or REFUSED."""
    pr = fetch(f"pulls/{number}")
    for _attempt in range(5):  # GitHub computes it on demand, after each move of main.
        if pr["mergeable"] is not None:
            break
        pause(3)
        pr = fetch(f"pulls/{number}")
    head = pr["head"]["sha"]
    row = {"pr": number, "head": head, "title": pr["title"]}
    if reason := excluded(pr):
        return {**row, "verdict": "REFUSED", "reason": reason}
    if pr["mergeable"] is False:
        return {**row, "verdict": "REFUSED", "reason": "en conflit avec main"}
    if pr["mergeable"] is not True:
        return {**row, "verdict": "WAIT", "reason": "GitHub n'a pas encore calculé si elle est fusionnable"}
    compared = fetch(f"compare/{main}...{head}?per_page=1")
    behind = compared["behind_by"]
    states, others = check_states(fetch, head, required)
    bad = {name: state for name, state in states.items() if state != "success"}
    waiting = bool(bad) and set(bad.values()) <= {"pending", "absent"}
    detail = ", ".join(f"{name} : {state}" for name, state in bad.items())
    if behind:
        # An update costs a validation: only a PR that was entirely green deserves one.
        return ({**row, "verdict": "REFUSED", "reason": "en retard sur main et pas verte (" + detail + ")"}
                if bad else {**row, "verdict": "UPDATE", "reason": f"verte, {behind} commit(s) de retard sur main"})
    if waiting:
        pushed = dt.datetime.fromisoformat(fetch(f"commits/{head}")["commit"]["committer"]["date"])
        if "pending" in bad.values() or now - pushed < STARTING:
            return {**row, "verdict": "WAIT", "reason": "à jour, en validation (" + detail + ")"}
    if bad:
        return {**row, "verdict": "REFUSED", "reason": "contrôle obligatoire non réussi (" + detail + ")"}
    if red := sorted(name for name, state in others.items() if state != "pending"):
        return {**row, "verdict": "REFUSED", "reason": "contrôle non obligatoire rouge, à regarder : "
                + ", ".join(clean(name, 80) for name in red[:5])}
    if others:
        return {**row, "verdict": "WAIT", "reason": "contrôles non obligatoires en cours"}
    if pr["mergeable_state"] not in MERGEABLE:
        return {**row, "verdict": "REFUSED",
                "reason": f"GitHub refuse la fusion ({pr['mergeable_state']}) : conversation ouverte ou règle non remplie"}
    return {**row, "verdict": "MERGE", "reason": "Ready, à jour, tous les contrôles obligatoires réussis"}


def decide(fetch: Fetch, now: dt.datetime, pause: Callable[[float], None] = time.sleep) -> dict[str, Any]:
    """The single next action, and why every other open PR is left alone."""
    main = fetch("git/ref/heads/main")["object"]["sha"]
    state, detail = main_state(fetch, main)
    required = required_checks(fetch)
    rows = []
    for listed in sorted(_pages(fetch, "pulls?state=open", ""), key=lambda pr: pr["number"]):
        if reason := excluded(listed):
            rows.append({"pr": listed["number"], "head": listed["head"]["sha"], "title": listed["title"],
                         "verdict": "REFUSED", "reason": reason})
        else:
            rows.append(_read(fetch, listed["number"], main, required, now, pause))
    plan = {"action": "none", "pr": None, "head": None, "main": main, "main_state": state,
            "main_detail": detail, "required": sorted(required), "rows": rows}

    def first(verdict: str) -> dict[str, Any] | None:
        return next((row for row in rows if row["verdict"] == verdict), None)

    ready, busy, late = first("MERGE"), first("WAIT"), first("UPDATE")
    if state == "RED":
        return {**plan, "why": "La validation de main est rouge : tout est arrêté."}
    if ready:
        if state != "GREEN":
            return {**plan, "why": f"#{ready['pr']} attend la fin de la validation de main."}
        return {**plan, "action": "merge", "pr": ready["pr"], "head": ready["head"],
                "why": f"Fusionner #{ready['pr']}."}
    if busy:
        return {**plan, "why": f"#{busy['pr']} est en validation : une PR à la fois."}
    if late:
        # Allowed while main is validated: nothing merges, and the wait is shorter.
        return {**plan, "action": "update", "pr": late["pr"], "head": late["head"],
                "why": f"Mettre à jour #{late['pr']} avec main."}
    return {**plan, "why": "Aucune PR à fusionner ni à mettre à jour."}


# --- Writing: only with --execute, the switch on and the dedicated token ---------

class Writer:
    """The three requests this tool may send, with the owner's dedicated token."""

    def __init__(self, repo: str, token: str) -> None:
        self.url, self.token = f"https://api.github.com/repos/{repo}/", token

    def send(self, method: str, path: str, payload: dict[str, Any]) -> Any:
        request = urllib.request.Request(
            self.url + path, method=method, data=json.dumps(payload).encode(), headers={
                "Accept": "application/vnd.github+json", "Authorization": "Bearer " + self.token,
                "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "Atlas-Auto-Merge"})
        with urllib.request.urlopen(request, timeout=30) as answer:
            return json.loads(answer.read() or b"{}")


def merge(send: Callable[..., Any], number: int, head: str) -> str:
    """GitHub itself refuses if the head moved, main moved or a rule is not met."""
    done = send("PUT", f"pulls/{number}/merge", {"sha": head, "merge_method": "merge"})
    if done.get("merged") is not True:
        raise Refused("NOT_MERGED")
    return f"#{number} fusionnée : {done['sha']}"


def rebound_body(body: str, old: str, new: str) -> str:
    """The same body with its delivery report bound to the new commit."""
    if enclosed_json(body, REPORT_START, REPORT_END).get("head_sha") != old:
        raise Refused("REPORT_NOT_BOUND_TO_THE_PROVEN_COMMIT")
    before, start, rest = body.partition(REPORT_START)
    report, end, after = rest.partition(REPORT_END)
    report, count = re.subn(rf'("head_sha"\s*:\s*"){old}"', rf'\g<1>{new}"', report)
    if count != 1:
        raise Refused("AMBIGUOUS_REPORT")
    return before + start + report + end + after


def update(send: Callable[..., Any], fetch: Fetch, number: int, head: str, main: str,
           pause: Callable[[float], None] = time.sleep) -> str:
    """Merge main into the PR; every check then runs again on the new commit."""
    rebound_body(fetch(f"pulls/{number}")["body"], head, head)  # Refused before any write.
    send("PUT", f"pulls/{number}/update-branch", {"expected_head_sha": head})
    for _attempt in range(20):
        pause(3)
        pr = fetch(f"pulls/{number}")
        if (new := pr["head"]["sha"]) != head:
            break
    else:
        raise Refused("UPDATE_NOT_SEEN")
    # Only the pure merge made by GitHub keeps the report true: same work, new base.
    parents = [row["sha"] for row in fetch(f"commits/{new}")["parents"]]
    if parents != [head, main]:
        raise Refused("UNEXPECTED_COMMIT_AFTER_UPDATE")
    send("PATCH", f"pulls/{number}", {"body": rebound_body(pr["body"], head, new)})
    return f"#{number} mise à jour : {new}"


def render(plan: dict[str, Any], done: str) -> str:
    lines = ["### Fusion automatique", "", f"- Prochaine action : **{plan['why']}**",
             f"- main `{plan['main'][:9]}` : {plan['main_state']} ({plan['main_detail']})",
             f"- {done}", "", "| PR | Titre | Décision | Raison |", "|---|---|---|---|"]
    names = {"MERGE": "fusionner", "UPDATE": "mettre à jour", "WAIT": "attendre", "REFUSED": "ne pas toucher"}
    lines += [f"| #{row['pr']} | {clean(row['title'], 80).replace('|', '/')} | {names[row['verdict']]} | "
              f"{row['reason'].replace('|', '/')} |" for row in plan["rows"]]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="act; without it, simulation only")
    parser.add_argument("--summary", type=Path)
    parser.add_argument("--output", type=Path, help="GitHub step outputs: the action found")
    args = parser.parse_args()
    if os.environ.get("GITHUB_REPOSITORY", REPOSITORY).casefold() != REPOSITORY.casefold():
        print("::error::This tool only works on " + REPOSITORY)
        return 1
    fetch = GitHub(REPOSITORY, os.environ.get("GITHUB_TOKEN", "")).fetch
    done = "Simulation : rien n'a été écrit."
    try:
        plan = decide(fetch, dt.datetime.now(dt.UTC))
        if args.execute:
            token = os.environ.get("ATLAS_MERGE_TOKEN", "")
            if os.environ.get(SWITCH) != "on" or not token:
                done = "Interrupteur coupé ou jeton absent : rien n'a été écrit."
            elif plan["action"] == "merge":
                done = merge(Writer(REPOSITORY, token).send, plan["pr"], plan["head"])
            elif plan["action"] == "update":
                done = update(Writer(REPOSITORY, token).send, fetch, plan["pr"], plan["head"], plan["main"])
            else:
                done = "Rien à faire."
    except (Refused, DeliveryError, KeyError, TypeError, ValueError, OSError) as exc:
        # An HTTP refusal names no secret: the URL and the code only.
        print(f"::error::Automatic merge stopped: {type(exc).__name__} {clean(exc)}")
        return 1
    text = render(plan, done)
    print(text)
    if args.summary:
        with args.summary.open("a", encoding="utf-8") as stream:
            stream.write(text)
    if args.output:
        with args.output.open("a", encoding="utf-8") as stream:
            stream.write(f"action={plan['action']}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
