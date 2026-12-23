"""Mutation of the code merged recently: do its tests notice a wrong version?

    python -m tools.test_audit.nightly --since "24 hours ago"

Finds the application lines changed on this branch since that date, runs the test
modules written since then or measured running those files, with coverage, then
changes those lines one at a time in memory (`mutation`). Nothing is written in the repository outside
 `.ai/runtime`. POSIX only, and `coverage` is required, like the campaign.

The rate is a trend, not a gate: a survivor is a missing check to look at.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
from typing import Any

from tools.atlas_doctor_lib.ci_added_code import added_lines
from tools.atlas_doctor_lib.ci_test_selection import registry_additions, registry_candidates
from tools.test_audit import mutation, mutation_report, runner
from tools.test_audit.runner import RAW, ROOT

REFERENCE_RATE = 0.82  # Campaign of 22/12/2026 (#600).


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                          check=True, timeout=60).stdout


def changed_lines(since: str) -> tuple[str, dict[str, set[int]]]:
    """Base commit and application lines changed on the first-parent history since then."""
    base = _git("rev-list", "-1", "--first-parent", f"--before={since}", "HEAD").strip()
    if not base:
        raise ValueError(f"No commit before {since}")
    return base, {name: lines for name, lines in added_lines(_git, base, "HEAD").items()
                  if name.startswith(("app/", "local_dofus_data/", "main.py", "launch.py"))}


def linked_tests(base: str, files: list[str], budget: float) -> tuple[list[str], list[str]]:
    """Test modules written since then, then those measured running these files, cheapest first."""
    changed = _git("diff", "--name-only", "--diff-filter=AM", base, "HEAD", "--", "tests/test_*.py").split()
    own = {"tests." + Path(path).stem for path in changed}
    candidates = registry_candidates(ROOT, files, own)
    if candidates["status"] != "READ":
        raise ValueError(candidates["reason"])
    chosen = registry_additions(candidates, None, candidate_sha="", budget=budget)
    return sorted({*own, *chosen["added"]}), sorted(chosen["over_budget"])


def summarize(output: Path) -> dict[str, Any]:
    """Rate over decided mutants, and the survivors to look at."""
    plan = {row["id"]: row for row in json.loads((output / "plan.json").read_text(encoding="utf-8"))["mutants"]}
    report = mutation_report.summarize(output, {})
    status = {key: row["status"] for key, row in report["mutants"].items()}
    count = Counter(status.values())
    decided = count["detected"] + count["survived"]
    return {"mutants": len(status), "detected": count["detected"], "survived": count["survived"],
            "undecided": count["undecided"], "never_executed": report["never_executed"],
            "rate": round(count["detected"] / decided, 3) if decided else None, "reference_rate": REFERENCE_RATE,
            "survivors": [{key: plan[name][key] for key in ("file", "line", "function", "operator")}
                          for name in sorted(status) if status[name] == "survived"][:50]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--since", default="24 hours ago")
    parser.add_argument("--test-budget", type=float, default=600, help="measured seconds of tests to select")
    parser.add_argument("--budget", type=float, default=120, help="seconds of mutation per test module")
    parser.add_argument("--plan-only", action="store_true", help="changed lines and linked tests, nothing run")
    parser.add_argument("--output", type=Path, default=RAW / "nightly")
    args = parser.parse_args(argv)
    base, lines = changed_lines(args.since)
    report: dict[str, Any] = {"base_sha": base, "head_sha": _git("rev-parse", "HEAD").strip(),
                              "changed_lines": sum(map(len, lines.values())), "files": sorted(lines)}
    output = args.output.resolve()
    if not lines:
        report["status"] = "NO_APPLICATION_CHANGE"
    else:
        report["test_modules"], report["over_budget"] = linked_tests(base, sorted(lines), args.test_budget)
        report["status"] = "PLANNED"
        if not args.plan_only and report["test_modules"]:
            coverage = output / "coverage"
            coverage.mkdir(parents=True, exist_ok=True)
            runner.campaign([ROOT], report["test_modules"], coverage, with_coverage=True, timeout=600)
            plan = mutation.build_plan(coverage, [ROOT], per_function=6, minimum=0, only=lines)
            tasks = mutation.by_module(plan, coverage, args.budget)
            results = output / "mutation"
            report["failures"] = mutation.campaign(tasks, [ROOT], results, 900)
            (results / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
            report |= summarize(results)
            report["status"] = "MEASURED"
    output.mkdir(parents=True, exist_ok=True)
    (output / "nightly.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
