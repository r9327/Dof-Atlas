"""One comment per red PR: the real cause first, the cascade folded (#628).

Runs only code of main (`pr-failure-report.yml`). Logs, job names and test names
come from the PR: they are untrusted data, cut, escaped and never executed. The
report changes no verdict. This module only reads GitHub and writes a plan; the
publishing job sends it.
"""
from __future__ import annotations

import argparse
from collections.abc import Callable, Iterable
import json
import os
from pathlib import Path
import re
from typing import Any
import unicodedata

from tools.ci_pr_proof import GitHub, Refused

MARK = "<!-- atlas-pr-failure-report:v1 "
AUTHOR = "github-actions[bot]"
CERTIFICATION = ".github/workflows/phase-certification.yml"
RED = frozenset({"failure", "timed_out", "startup_failure"})
MAX_CAUSES, MAX_TESTS, MAX_TEXT, MAX_BODY = 8, 5, 300, 30_000

_STAMP = re.compile(r"^\ufeff?\d{4}-\d\d-\d\dT[\d:.]+Z ?")
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_FAILED = re.compile(r"(?:FAIL|ERROR): (test\w*) \(([\w.]+)\)")
_LOADER = re.compile(r"ERROR: ([\w.]*test_\w+) \(unittest\.loader\._FailedTest")
_FRAME = re.compile(r'\s+File "([^"]+)", line (\d+)')
_SOURCE = re.compile(r"(?:^|[\\/])((?:app|local_dofus_data|scripts|tests|tools)[\\/][\w\\/.-]+\.py)$")
_EXIT = re.compile(r"##\[error\]Process completed with exit code")

Failure = dict[str, Any]


def clean(text: object, limit: int = MAX_TEXT) -> str:
    """One harmless line shown as code: no mention, link, HTML or markup survives."""
    line = " ".join(_ANSI.sub("", str(text)).split())
    line = "".join(char for char in line if unicodedata.category(char)[0] != "C")
    line = line.replace("`", "'").replace("@", "\uff20")
    if len(line) > limit:
        line = line[:limit - 1] + "…"
    return f"`{line}`" if line else "`?`"


# --- Dependencies between jobs -------------------------------------------------

def workflow_jobs(text: str) -> dict[str, dict[str, Any]]:
    """Job id -> displayed name and `needs`, from the YAML of the exact commit."""
    jobs: dict[str, dict[str, Any]] = {}
    current: dict[str, Any] | None = None
    inside = listing = False
    for line in text.splitlines():
        if re.match(r"\S", line) and not line.startswith("#"):
            inside = line.startswith("jobs:")
            continue
        if not inside:
            continue
        if found := re.match(r"  ([\w-]+):\s*(?:#.*)?$", line):
            current = jobs.setdefault(found[1], {"name": found[1], "needs": []})
            listing = False
        elif current is not None and (found := re.match(r"    name:\s*(.+?)\s*$", line)):
            current["name"] = found[1].strip("\"'")
        elif current is not None and (found := re.match(r"    needs:\s*(.*?)\s*(?:#.*)?$", line)):
            current["needs"] = re.findall(r"[\w-]+", found[1])
            listing = not found[1]
        elif listing and current is not None and (found := re.match(r"      - ([\w-]+)", line)):
            current["needs"].append(found[1])
        elif re.match(r"    \S", line):
            listing = False
    return jobs


def _job_id(name: str, jobs: dict[str, dict[str, Any]]) -> str | None:
    for key, row in jobs.items():  # A name may be chosen: ${{ draft && 'a' || 'b' }}.
        if name in (key, row["name"], *re.findall(r"(?:&&|\|\|) '([^']+)'", row["name"])):
            return key
    for key, row in jobs.items():  # Called workflow: "caller / job".
        if name.startswith((key + " / ", row["name"] + " / ")):
            return key
    for key, row in jobs.items():
        parts = re.split(r"\$\{\{.*?\}\}", row["name"])
        if len(parts) > 1 and any(part.strip() for part in parts) and re.fullmatch(
                ".*".join(map(re.escape, parts)), name):
            return key
    return None


def upstream(job: str, jobs: dict[str, dict[str, Any]]) -> set[str]:
    seen: set[str] = set()
    todo = list(jobs[job]["needs"])
    while todo:
        name = todo.pop()
        if name in jobs and name not in seen:
            seen.add(name)
            todo += jobs[name]["needs"]
    return seen


def sort_failures(jobs: list[dict[str, Any]], needs: dict[str, dict[str, Any]],
                  tests_of: Callable[[dict[str, Any]], bool]) -> dict[str, list[dict[str, Any]]]:
    """Split red jobs. Only a failed dependency makes a cascade; any doubt is a cause."""
    ids = {job["id"]: _job_id(job["name"], needs) for job in jobs}
    failed = {ids[job["id"]] for job in jobs if job["conclusion"] in RED}
    stopped = {ids[job["id"]] for job in jobs if job["conclusion"] == "cancelled"}
    out: dict[str, list[dict[str, Any]]] = {"causes": [], "cascade": [], "interrupted": []}
    for job in jobs:
        if job["conclusion"] not in RED:
            continue
        key = ids[job["id"]]
        before = upstream(key, needs) if key else set()
        # A job that failed a test of its own is a cause whatever happened before it.
        if before & failed and not tests_of(job):
            out["cascade"].append(job)
        elif before & stopped and not tests_of(job):
            out["interrupted"].append(job)
        else:
            out["causes"].append(job)
    return out


# --- Reading one log -----------------------------------------------------------

def _lines(log: str) -> list[str]:
    return [_ANSI.sub("", _STAMP.sub("", line)) for line in log.splitlines()
            if "\x1b[36;1m" not in line]  # GitHub echoes the script in this colour.


def _source(path: str) -> str | None:
    found = _SOURCE.search(path)
    return found[1].replace("\\", "/") if found else None


def failed_tests(log: str, exists: Callable[[str], bool]) -> list[Failure]:
    """Tests this log reports as failed, with file, line and message.

    Some tests print the failure of a fake test on purpose: a module absent from
    the commit is not one of its tests.
    """
    lines = _lines(log)
    found: dict[str, Failure] = {}
    for number, line in enumerate(lines):
        match, loader = _FAILED.search(line), _LOADER.search(line)
        if loader:
            name = loader[1]
        elif match:
            name = match[2] if match[2].endswith("." + match[1]) else f"{match[2]}.{match[1]}"
        else:
            continue
        name = name if name.startswith("tests.") else "tests." + name
        path = "/".join(name.split(".")[:2]) + ".py"
        if name in found or not exists(path):
            continue
        row: Failure = {"test": name, "file": path, "line": None, "message": ""}
        traceback = False
        for text in lines[number + 1:number + 400]:
            if text.startswith(("=====", "Ran ")) or _FAILED.search(text) or "##[" in text:
                break
            if text.startswith("Traceback "):
                traceback = True
            elif frame := _FRAME.match(text):
                source = _source(frame[1])
                if source and (source == path or row["file"] != path or row["line"] is None):
                    row["file"], row["line"] = source, int(frame[2])
            elif traceback and re.match(r"[A-Za-z_][\w.]*(?::|$)", text):
                row["message"], traceback = text, False
        found[name] = row
    return list(found.values())


def last_error(log: str) -> str:
    """What the log says at its first error, or nothing."""
    before = ""
    for line in _lines(log):
        if _EXIT.search(line):
            return before
        if "##[error]" in line:
            return line.split("##[error]", 1)[1].strip()
        text = line.strip(" |")
        if re.search(r"[^\W_]", text) and not text.startswith(("##[", "at ")):
            before = text
    return ""


# --- The whole PR --------------------------------------------------------------

def _latest(runs: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for run in sorted(runs, key=lambda row: row["id"]):
        latest[run["path"]] = run
    return latest


def _pages(fetch: Callable[[str], Any], path: str, key: str | None = None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for page in range(1, 11):
        answer = fetch(f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}")
        batch = answer[key] if key else answer
        rows += batch
        if len(batch) < 100:
            return rows
    raise Refused("TOO_MANY_ROWS: " + path)


def examine(run: dict[str, Any], *, jobs: list[dict[str, Any]], workflow: str,
            log: Callable[[int], str], exists: Callable[[str], bool]) -> dict[str, Any]:
    """Causes, cascades and interruptions of one red run."""
    tests: dict[int, list[Failure]] = {}
    logs: dict[int, str] = {}
    for job in jobs:
        if job["conclusion"] in RED:
            logs[job["id"]] = log(job["id"])
            tests[job["id"]] = failed_tests(logs[job["id"]], exists)
    out: dict[str, Any] = sort_failures(jobs, workflow_jobs(workflow), lambda job: bool(tests[job["id"]]))
    out["causes"] = [{
        "job": job["name"], "url": job["html_url"], "tests": tests[job["id"]],
        "step": next((step["name"] for step in job.get("steps") or [] if step["conclusion"] in RED), ""),
        "message": last_error(logs[job["id"]]), "log": bool(logs[job["id"]]),
    } for job in out["causes"]]
    out["cascade"] = [job["name"] for job in out["cascade"]]
    out["interrupted"] = [job["name"] for job in out["interrupted"]]
    out["cancelled"] = [job["name"] for job in jobs if job["conclusion"] == "cancelled"]
    if not out["causes"] and not out["interrupted"]:
        # Nothing explains the red: say so rather than hide it.
        out["causes"] = [{"job": run["name"], "url": run["html_url"], "tests": [], "step": "",
                          "message": "", "log": False}]
    return out


def _certain(cause: dict[str, Any]) -> bool:
    """A message that only points at an artifact explains nothing."""
    return bool(cause["tests"] or (cause["message"] and "see artifacts" not in cause["message"]))


def _headline(cause: dict[str, Any]) -> str:
    link = f"[journal]({cause['url']})" if re.fullmatch(
        r"https://github\.com/[\w./-]+", cause["url"]) else ""
    if cause["tests"]:
        test = cause["tests"][0]
        where = clean(f"{test['file']}:{test['line']}" if test["line"] else test["file"])
        return f"{clean(cause['job'])}, test {clean(test['test'])}, {where} {link}"
    detail = f", étape {clean(cause['step'])}" if cause["step"] else ""
    if cause["message"]:
        return f"{clean(cause['job'])}{detail} : {clean(cause['message'])} {link}"
    return f"{clean(cause['job'])}{detail} {link}"


def _marker(sha: str, red: list[str]) -> str:
    """The hidden state. File names come from the PR: they can neither close it nor mention."""
    state = json.dumps({"sha": sha, "red": red})
    for char in "<>@":
        state = state.replace(char, f"\\u{ord(char):04x}")
    return MARK + state + " -->"


def _fold(title: str, names: list[str]) -> list[str]:
    if not names:
        return []
    return ["", f"<details><summary>{title} ({len(names)})</summary>", "",
            *(f"- {clean(name)}" for name in names), "", "</details>"]


def render(sha: str, reports: list[dict[str, Any]], state: list[str], running: list[str]) -> str:
    """The comment. Its first line after the marker is the cause."""
    causes = sorted((cause for report in reports for cause in report["causes"]),
                    key=lambda cause: (not cause["tests"], not _certain(cause)))
    lines = [_marker(sha, sorted(state))]
    if causes:
        title = "Cause" if _certain(causes[0]) else "Cause non certaine"
        lines.append(f"**{title} :** {_headline(causes[0])}")
    else:
        lines.append("**Aucun échec propre :** des jobs ont été annulés, les contrôles qui en dépendent sont rouges.")
    for number, cause in enumerate(causes[:MAX_CAUSES]):
        if number:
            lines += ["", f"**{'Autre cause' if _certain(cause) else 'Autre cause, non certaine'} :** {_headline(cause)}"]
        for test in cause["tests"][:MAX_TESTS]:
            where = f"{test['file']}:{test['line']}" if test["line"] else "ligne introuvable"
            lines.append(f"- {clean(test['test'])} ({clean(where)}) : {clean(test['message'] or 'message introuvable')}")
        if len(cause["tests"]) > MAX_TESTS:
            lines.append(f"- et {len(cause['tests']) - MAX_TESTS} autres tests dans le journal")
        if not cause["tests"]:
            lines.append("- Aucun test en échec trouvé dans le journal." if cause["log"]
                         else "- Journal indisponible.")
    lines += _fold("Autres causes", [cause["job"] for cause in causes[MAX_CAUSES:]])
    for title, key in (("Rouges en cascade", "cascade"), ("Rouges à cause d'une annulation", "interrupted"),
                       ("Annulés", "cancelled")):
        lines += _fold(title, [name for report in reports for name in report[key]])
    if running:
        lines += ["", "Encore en cours : " + ", ".join(map(clean, running))]
    lines += ["", f"<sub>Commit `{sha[:9]}`. Aide à la lecture seulement : les contrôles GitHub font foi.</sub>"]
    body = "\n".join(lines)
    if len(body) > MAX_BODY:
        raise Refused("OVERSIZED_REPORT")
    return body


def _previous(comments: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, list[str]]:
    for comment in comments:
        body = comment.get("body") or ""
        if (comment.get("user") or {}).get("login") == AUTHOR and body.startswith(MARK):
            try:
                red = json.loads(body[len(MARK):].split(" -->", 1)[0])["red"]
            except (ValueError, KeyError, TypeError):
                red = []
            return comment, [name for name in red if isinstance(name, str)]
    return None, []


def _still_red(before: list[str], latest: dict[str, dict[str, Any]], draft: bool) -> list[str]:
    """Workflows once red that this commit has not proved green yet.

    A workflow made for drafts, or whose files left the PR, never runs again: the
    success of the whole certification on a Ready PR answers for it. A cancelled
    or unfinished run never does.
    """
    def result(path: str) -> str | None:
        run = latest.get(path)
        return "absent" if run is None else run["conclusion"]

    certified = not draft and result(CERTIFICATION) == "success"
    return [path for path in before
            if result(path) != "success" and not (certified and result(path) in ("absent", "skipped"))]


def plan(sha: str, *, fetch: Callable[[str], Any], log: Callable[[int], str],
         text: Callable[[str, str], str | None]) -> dict[str, Any]:
    """What to write on the PR of this commit; `none` as soon as anything differs."""
    nothing = {"action": "none", "sha": sha, "pr": None, "comment_id": None, "body": ""}
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise Refused("INVALID_SHA")
    pulls = [row for row in fetch(f"commits/{sha}/pulls") if row["state"] == "open" and row["head"]["sha"] == sha]
    if len(pulls) != 1:
        return {**nothing, "reason": "Pas une PR ouverte dont c'est le dernier commit"}
    number = int(pulls[0]["number"])
    comment, before = _previous(_pages(fetch, f"issues/{number}/comments"))
    latest = _latest(_pages(fetch, f"actions/runs?head_sha={sha}&event=pull_request", "workflow_runs"))
    red = [run for run in latest.values() if run["conclusion"] in RED]
    running = sorted(run["name"] for run in latest.values() if run["status"] != "completed")
    if not red and comment is None:
        return {**nothing, "reason": "PR jamais rouge"}
    left = _still_red(before, latest, bool(pulls[0].get("draft")))
    if red:
        known: dict[str, bool] = {}

        def exists(path: str) -> bool:
            if path not in known:
                known[path] = text(path, sha) is not None
            return known[path]

        reports = [examine(run, jobs=_pages(fetch, f"actions/runs/{run['id']}/jobs", "jobs"),
                           workflow=text(run["path"], sha) or "", log=log, exists=exists) for run in red]
        body = render(sha, reports, sorted({run["path"] for run in red} | set(left)), running)
    else:
        head = _marker(sha, left) + "\n"
        body = head + (
            f"**En attente :** pas encore de résultat vert sur `{sha[:9]}` pour "
            + ", ".join(clean(path.rsplit("/", 1)[-1]) for path in left) if left else
            f"**Résolu :** chaque contrôle qui était rouge a réussi sur `{sha[:9]}`.")
    if comment is not None and comment["body"] == body:
        return {**nothing, "reason": "Commentaire déjà à jour"}
    return {"action": "update" if comment else "create", "sha": sha, "pr": number,
            "comment_id": int(comment["id"]) if comment else None, "body": body, "reason": ""}


class Reader(GitHub):
    def log(self, job: int) -> str:
        try:
            return self._open(f"actions/jobs/{int(job)}/logs").decode("utf-8", "replace")
        except (OSError, Refused):  # Expired or oversized: the report says so.
            return ""

    def text(self, path: str, sha: str) -> str | None:
        import base64
        import urllib.error
        if not re.fullmatch(r"[\w./-]+", path) or ".." in path:
            return None
        try:
            return base64.b64decode(self.fetch(f"contents/{path}?ref={sha}")["content"]).decode("utf-8")
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
            return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    reader = Reader(args.repo, os.environ.get("GITHUB_TOKEN", ""))
    result = plan(args.sha, fetch=reader.fetch, log=reader.log, text=reader.text)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Failure report: {result['action']} {result['reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
