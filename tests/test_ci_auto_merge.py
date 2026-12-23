"""Automatic merge: only what is proven, one PR at a time, off by default (#661)."""
from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
from pathlib import Path
import re
import unittest
from unittest import mock

from scripts.windows import app_sync_branch
from tools import ci_auto_merge as auto

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"
SOURCE = (WORKFLOWS / "auto-merge.yml").read_text(encoding="utf-8")
MAIN, NOW = "f" * 40, dt.datetime(2026, 12, 23, 12, tzinfo=dt.UTC)
GUARD = "Atlas Delivery Guard / Delivery Contract"


def sha(number: int) -> str:
    return f"{number:040x}"


class FakeGitHub:
    """A small repository: every answer has the shape of the real API."""

    def __init__(self) -> None:
        self.prs, self.behind, self.checks, self.suites = {}, {}, {}, {}
        self.commits, self.sent, self.rules = {}, [], []
        self.main_runs = [self.run(path, event) for path, event in auto.MAIN.items()]

    @staticmethod
    def run(path, event, status="completed", conclusion="success", identifier=1):
        return {"id": identifier, "path": path, "event": event, "head_branch": "main",
                "status": status, "conclusion": conclusion, "check_suite_id": identifier}

    def add(self, number, *, behind=0, pushed="2026-12-23T08:00:00Z", **changes):
        report = json.dumps({"schema_version": 1, "head_sha": sha(number)})
        self.prs[number] = {
            "number": number, "state": "open", "draft": False, "title": "Une PR", "labels": [],
            "body": f"Texte\n{auto.REPORT_START}\n{report}\n{auto.REPORT_END}\nFin",
            "user": {"login": "r9327", "type": "User"}, "mergeable": True, "mergeable_state": "clean",
            "base": {"ref": "main", "repo": {"full_name": auto.REPOSITORY}},
            "head": {"ref": f"lot/{number}", "sha": sha(number),
                     "repo": {"full_name": auto.REPOSITORY}}, **changes}
        self.behind[number] = behind
        self.suites[number] = [self.run(path, "pull_request", identifier=index)
                               for index, path in enumerate(sorted(set(auto.REQUIRED.values())), 1)]
        suite = {run["path"]: run["check_suite_id"] for run in self.suites[number]}
        self.checks[number] = [self.check(number, name, suite[path], identifier=index)
                               for index, (name, path) in enumerate(auto.REQUIRED.items(), 1)]
        self.commits[sha(number)] = {"parents": [], "commit": {"committer": {"date": pushed}}}
        return self

    @staticmethod
    def check(number, name, suite, status="completed", conclusion="success", identifier=50, app=auto.ACTIONS_APP):
        return {"id": identifier, "name": name, "head_sha": sha(number), "status": status,
                "conclusion": conclusion, "app": {"id": app}, "check_suite": {"id": suite}}

    def set(self, number, name, **changes):
        next(row for row in self.checks[number] if row["name"] == name).update(changes)

    def fetch(self, path):
        route = path.partition("?")[0]
        if route == "git/ref/heads/main":
            return {"object": {"sha": MAIN}}
        if route == "rules/branches/main":
            return [{"type": "deletion"}, {"type": "required_status_checks", "parameters": {
                "required_status_checks": [{"context": name} for name in self.rules]}}]
        if route == "pulls":
            return list(self.prs.values())
        if route.startswith("pulls/"):
            return self.prs[int(route.split("/")[1])]
        if route == "actions/runs":
            found = re.search(r"head_sha=(\w+)", path)[1]
            rows = self.main_runs if found == MAIN else self.suites[int(found, 16)]
            return {"total_count": len(rows), "workflow_runs": rows}
        if route.endswith("/check-runs"):
            rows = self.checks[int(route.split("/")[1], 16)]
            return {"total_count": len(rows), "check_runs": rows}
        if route.startswith("compare/"):
            return {"behind_by": self.behind[int(route.rpartition(".")[2], 16)]}
        if route.startswith("commits/"):
            return self.commits[route.split("/")[1]]
        raise AssertionError(path)

    def decide(self):
        return auto.decide(self.fetch, NOW, pause=lambda _seconds: None)


class DecisionTests(unittest.TestCase):
    def test_a_ready_current_and_green_pr_is_merged(self):
        plan = FakeGitHub().add(7).decide()
        self.assertEqual((plan["action"], plan["pr"], plan["head"]), ("merge", 7, sha(7)))

    def test_no_required_check_counts_unless_it_succeeded(self):
        for name in auto.REQUIRED:
            for state in ("skipped", "cancelled", "neutral", "failure", "timed_out", "stale", "action_required"):
                with self.subTest(name=name, state=state):
                    github = FakeGitHub().add(7)
                    github.set(7, name, conclusion=state)
                    self.assertEqual(github.decide()["action"], "none")
            with self.subTest(name=name, state="absent"):
                github = FakeGitHub().add(7)
                github.checks[7] = [row for row in github.checks[7] if row["name"] != name]
                self.assertEqual(github.decide()["action"], "none")

    def test_the_last_result_of_a_check_wins(self):
        github = FakeGitHub().add(7)
        github.set(7, GUARD, conclusion="cancelled")
        github.checks[7].append({**github.checks[7][-1], "id": 90, "conclusion": "success"})
        self.assertEqual(github.decide()["action"], "merge")
        github.checks[7].append({**github.checks[7][-1], "id": 91, "conclusion": "failure"})
        self.assertEqual(github.decide()["action"], "none")

    def test_a_check_of_another_app_workflow_or_commit_proves_nothing(self):
        for change in ({"app": {"id": 1}}, {"check_suite": {"id": 99}}, {"head_sha": sha(8)}):
            with self.subTest(change):
                github = FakeGitHub().add(7)
                github.set(7, GUARD, **change)
                self.assertEqual(github.decide()["action"], "none")

    def test_a_check_added_to_the_ruleset_becomes_required(self):
        github = FakeGitHub().add(7)
        github.rules = ["Nouveau contrôle"]
        self.assertEqual(github.decide()["action"], "none")
        github.checks[7].append(github.check(7, "Nouveau contrôle", 1))
        self.assertEqual(github.decide()["action"], "merge")

    def test_a_red_optional_check_stops_the_pr_and_a_running_one_is_awaited(self):
        github = FakeGitHub().add(7)
        github.checks[7].append(github.check(7, "Preuve Qt", 1, conclusion="failure"))
        self.assertEqual(github.decide()["rows"][0]["verdict"], "REFUSED")
        github.set(7, "Preuve Qt", status="in_progress", conclusion=None)
        self.assertEqual(github.decide()["rows"][0]["verdict"], "WAIT")
        github.set(7, "Preuve Qt", status="completed", conclusion="skipped")
        self.assertEqual(github.decide()["action"], "merge")

    def test_conflict_unknown_mergeability_and_ruleset_refusal(self):
        for change in ({"mergeable": False}, {"mergeable": None}, {"mergeable_state": "blocked"},
                       {"mergeable_state": "unknown"}):
            with self.subTest(change):
                self.assertEqual(FakeGitHub().add(7, **change).decide()["action"], "none")

    def test_these_prs_never_enter_the_queue(self):
        fork = {"ref": "x", "sha": sha(7), "repo": {"full_name": "autre/Dof-Atlas"}}
        own = {"sha": sha(7), "repo": {"full_name": auto.REPOSITORY}}
        cases = {
            "draft": {"draft": True},
            "dependabot": {"user": {"login": "dependabot[bot]", "type": "Bot"}},
            "dependabot branch": {"head": {**own, "ref": "dependabot/pip/x"}},
            "fork": {"head": fork}, "deleted fork": {"head": {**fork, "repo": None}},
            "app sync": {"head": {**own, "ref": app_sync_branch.BRANCH}},
            "other base": {"base": {"ref": "autre", "repo": {"full_name": auto.REPOSITORY}}},
            "#422": {"title": "[PR 326] [PERMANENT] Capture UI (suivi permanent, ne pas fusionner)"},
            "title": {"title": "À NE PAS FUSIONNER"}, "english": {"title": "Do not merge yet"},
            "label": {"labels": [{"name": "Ne pas fusionner"}]},
            "body": {"body": "Texte\n- **PERMANENT : ne jamais fermer, fusionner ou passer Ready.**"},
        }
        for name, change in cases.items():
            with self.subTest(name):
                for behind in (0, 3):
                    plan = FakeGitHub().add(7, behind=behind, **change).decide()
                    self.assertEqual((plan["action"], plan["rows"][0]["verdict"]), ("none", "REFUSED"))

    def test_a_body_that_only_mentions_the_rule_is_not_a_marker(self):
        body = "Cette PR exclut les PR marquées « ne pas fusionner »."
        self.assertEqual(FakeGitHub().add(7, body=body).decide()["action"], "merge")


class QueueTests(unittest.TestCase):
    def test_one_pr_is_updated_and_only_the_oldest_green_one(self):
        github = FakeGitHub().add(9, behind=2).add(8, behind=2).add(6, behind=2)
        github.set(6, GUARD, conclusion="failure")
        plan = github.decide()
        self.assertEqual((plan["action"], plan["pr"]), ("update", 8))

    def test_nothing_else_is_updated_while_one_is_validated(self):
        github = FakeGitHub().add(7, behind=1).add(8)
        github.set(8, GUARD, status="in_progress", conclusion=None)
        self.assertEqual(github.decide()["action"], "none")

    def test_the_queue_waits_for_checks_that_are_not_listed_yet(self):
        github = FakeGitHub().add(7, behind=1).add(8, pushed="2026-12-23T11:59:00Z")
        github.checks[8], github.suites[8] = [], []
        self.assertEqual(github.decide()["action"], "none")
        # Never started: it must not block the others for ever.
        github.commits[sha(8)]["commit"]["committer"]["date"] = "2026-12-23T08:00:00Z"
        self.assertEqual((github.decide()["action"], github.decide()["pr"]), ("update", 7))
        # Its workflow still runs: the final checks come last.
        github.suites[8] = [github.run(auto.PHASE, "pull_request", "in_progress", None)]
        self.assertEqual(github.decide()["action"], "none")

    def test_a_ready_pr_goes_before_any_update(self):
        plan = FakeGitHub().add(7, behind=1).add(8).decide()
        self.assertEqual((plan["action"], plan["pr"]), ("merge", 8))

    def test_nothing_merges_unless_main_is_entirely_validated(self):
        for index in range(len(auto.MAIN)):
            for change in ({"status": "in_progress", "conclusion": None}, {"conclusion": "failure"},
                           {"conclusion": "skipped"}, {"conclusion": "cancelled"},
                           {"head_branch": "autre"}, {"event": "workflow_dispatch"}):
                with self.subTest(index=index, change=change):
                    github = FakeGitHub().add(7)
                    github.main_runs[index].update(change)
                    self.assertEqual(github.decide()["action"], "none")

    def test_a_red_main_stops_updates_and_a_running_one_does_not(self):
        github = FakeGitHub().add(7, behind=1)
        github.main_runs[0].update(status="in_progress", conclusion=None)
        self.assertEqual(github.decide()["action"], "update")
        github.main_runs[0].update(status="completed", conclusion="failure")
        self.assertEqual(github.decide()["action"], "none")

    def test_an_incomplete_listing_is_refused(self):
        github = FakeGitHub().add(7)

        def fetch(path):
            answer = github.fetch(path)
            return {**answer, "total_count": 5} if "check-runs" in path else answer
        with self.assertRaises(auto.Refused):
            auto.decide(fetch, NOW, pause=lambda _seconds: None)


class WritingTests(unittest.TestCase):
    def updated(self, parents=None, body=None):
        github, new = FakeGitHub().add(7, behind=1), sha(70)
        if body is not None:
            github.prs[7]["body"] = body
        sent = []

        def send(method, path, payload):
            sent.append((method, path, payload))
            if path.endswith("update-branch"):
                github.prs[7]["head"]["sha"] = new
                github.commits[new] = {"parents": [{"sha": item} for item in parents or [sha(7), MAIN]]}
            return {}
        try:
            auto.update(send, github.fetch, 7, sha(7), MAIN, pause=lambda _seconds: None)
        except (auto.Refused, auto.DeliveryError) as exc:
            return sent, str(exc)
        return sent, ""

    def test_an_update_binds_the_report_to_the_pure_merge_only(self):
        sent, error = self.updated()
        self.assertEqual(error, "")
        self.assertEqual(sent[0], ("PUT", "pulls/7/update-branch", {"expected_head_sha": sha(7)}))
        body = sent[1][2]["body"]
        self.assertEqual(sent[1][:2], ("PATCH", "pulls/7"))
        self.assertEqual(auto.enclosed_json(body, auto.REPORT_START, auto.REPORT_END)["head_sha"], sha(70))
        self.assertTrue(body.startswith("Texte\n") and body.endswith("\nFin"))

    def test_the_report_is_left_alone_after_any_other_commit(self):
        for parents in ([sha(7), sha(9)], [sha(9), MAIN], [sha(7)]):
            with self.subTest(parents):
                sent, error = self.updated(parents)
                self.assertEqual(([row[0] for row in sent], bool(error)), (["PUT"], True))

    def test_nothing_is_sent_when_the_report_is_not_the_proven_one(self):
        for body in ("rien", FakeGitHub().add(9).prs[9]["body"]):
            sent, error = self.updated(body=body)
            self.assertEqual((sent, bool(error)), ([], True))

    def test_a_merge_is_bound_to_the_verified_commit(self):
        sent = []
        auto.merge(lambda *row: sent.append(row) or {"merged": True, "sha": MAIN}, 7, sha(7))
        self.assertEqual(sent, [("PUT", "pulls/7/merge", {"sha": sha(7), "merge_method": "merge"})])
        with self.assertRaises(auto.Refused):
            auto.merge(lambda *_row: {"merged": False}, 7, sha(7))


class SwitchTests(unittest.TestCase):
    def execute(self, *arguments, **environment):
        github, sent = FakeGitHub().add(7), []
        with mock.patch.object(auto.GitHub, "fetch", lambda _self, path: github.fetch(path)), \
                mock.patch.object(auto.Writer, "send", lambda _self, *row: sent.append(row)
                                  or {"merged": True, "sha": MAIN}), \
                mock.patch.dict("os.environ", environment, clear=True), \
                mock.patch("sys.argv", ["ci_auto_merge", *arguments]), \
                contextlib.redirect_stdout(io.StringIO()):
            code = auto.main()
        return code, len(sent)

    def test_it_writes_only_when_asked_switched_on_and_given_its_token(self):
        ready = {"ATLAS_AUTO_MERGE": "on", "ATLAS_MERGE_TOKEN": "x"}
        self.assertEqual(self.execute("--execute", **ready), (0, 1))
        self.assertEqual(self.execute(**ready), (0, 0))
        for value in ("", "off", "ON", "true", "1"):
            self.assertEqual(self.execute("--execute", **{**ready, "ATLAS_AUTO_MERGE": value}), (0, 0))
        self.assertEqual(self.execute("--execute", ATLAS_AUTO_MERGE="on"), (0, 0))
        self.assertEqual(self.execute("--execute", ATLAS_MERGE_TOKEN="x"), (0, 0))

    def test_it_refuses_any_other_repository(self):
        self.assertEqual(self.execute("--execute", ATLAS_AUTO_MERGE="on", ATLAS_MERGE_TOKEN="x",
                                      GITHUB_REPOSITORY="r9327/Dof-Atlas-App"), (1, 0))


class WorkflowTests(unittest.TestCase):
    DECIDE, _, ACT = SOURCE.partition("\n  decide:\n")[2].partition("\n  act:\n")

    def test_the_switch_guards_every_job_and_a_manual_run_only_simulates(self):
        self.assertIn("if: github.event_name == 'workflow_dispatch' || vars.ATLAS_AUTO_MERGE == 'on'", self.DECIDE)
        self.assertIn("github.event_name == 'workflow_run' && vars.ATLAS_AUTO_MERGE == 'on' &&", self.ACT)
        self.assertNotIn("--execute", self.DECIDE)
        self.assertEqual(SOURCE.count("--execute"), 1)
        self.assertIn("ATLAS_AUTO_MERGE: ${{ vars.ATLAS_AUTO_MERGE }}", self.ACT)

    def test_the_write_token_stays_in_the_protected_job_of_main(self):
        self.assertNotIn("secrets.", self.DECIDE)
        self.assertEqual(re.findall(r"secrets\.\w+", SOURCE), ["secrets.ATLAS_MERGE_TOKEN"])
        self.assertIn("    environment: auto-merge\n", self.ACT)
        self.assertNotRegex(SOURCE, r":\s*write\b|write-all")
        self.assertEqual(SOURCE.count("ref: ${{ github.event.repository.default_branch }}"),
                         SOURCE.count("uses: actions/checkout@"))
        self.assertNotIn("github.event.workflow_run", SOURCE)
        for path in WORKFLOWS.glob("*.yml"):
            if path.name != "auto-merge.yml":
                self.assertNotIn("ATLAS_MERGE_TOKEN", path.read_text(encoding="utf-8"), path.name)

    def test_only_trusted_events_and_one_decision_at_a_time(self):
        events = SOURCE.partition("\non:\n")[2].partition("\npermissions:")[0]
        self.assertEqual(re.findall(r"(?m)^  ([a-z_]+):", events), ["workflow_run", "workflow_dispatch"])
        self.assertIn("  group: atlas-auto-merge\n  cancel-in-progress: false\n", SOURCE)

    def test_every_workflow_that_can_unblock_the_queue_is_watched(self):
        watched = re.findall(r"(?m)^      - (.+)$", SOURCE.partition("types: [completed]")[0])
        expected = set()
        for path in WORKFLOWS.glob("*.yml"):
            source = path.read_text(encoding="utf-8")
            events = source.partition("\non:")[2].partition("\njobs:")[0]
            relative = f".github/workflows/{path.name}"
            if re.search(r"(?m)^  pull_request:", events) or relative in auto.MAIN:
                expected.add(re.search(r"(?m)^name: (.+)$", source)[1].strip("\"'"))
        self.assertEqual(sorted(watched), sorted(expected))

    def test_every_workflow_of_main_is_validation_or_known_as_advisory(self):
        pushed = {f".github/workflows/{path.name}" for path in WORKFLOWS.glob("*.yml")
                  if re.search(r"(?m)^  push:", path.read_text(encoding="utf-8"))}
        self.assertEqual(pushed - set(auto.MAIN), {".github/workflows/scoped-pr-ci.yml"})

    def test_the_required_names_are_the_real_ones(self):
        for name, path in auto.REQUIRED.items():
            source = (WORKFLOWS / Path(path).name).read_text(encoding="utf-8")
            self.assertRegex(source, rf"name: .*{re.escape(name)}", name)


if __name__ == "__main__":
    unittest.main()
