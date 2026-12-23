"""Static-debt ratchet: Ruff, Vulture, Pyright and Atlas architecture findings may only go down.

The analysers read their configuration from ``pyproject.toml``. This tool
runs them, groups findings as ``tool -> rule -> file -> count`` and compares
each rule's total with ``tools/static_debt_baseline.json``. A rule whose total
grows (or a rule absent from the baseline) is a regression: exit 1. The
``atlas`` tool adds the blocking architecture rules of
``tools/atlas_doctor_lib/architecture_rules.py`` (layers, UI through Atlas
components, 1 000-line cap); its size rule is compared file by file.

The baseline is never raised. ``--tighten`` rewrites it only for rules whose
total did not grow, so fixed debt is locked in; ``--write-baseline`` only
records tools that the baseline does not hold yet. A tool upgrade therefore needs a
deliberate, reviewed baseline change.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any, Iterable

from tools.atlas_doctor_lib import architecture_rules

TOOL_SPEC = {
    "schema_version": 1,
    "id": "static_debt",
    "role": "static-analysis and architecture debt ratchet (Ruff, Vulture, Pyright, Atlas rules)",
    "capabilities": ["validation", "static_analysis", "debt_ratchet"],
    "modes": ["check", "tighten", "write_baseline"],
    "cost_hint": "expensive",
    "side_effects": "repo_mutation_explicit",
    "structured_output": True,
    "canonical": True,
    "recommended_tests": ["tests.test_static_debt"],
    "target_scopes": ["pyproject.toml", "tools/static_debt_baseline.json",
                      "tools/atlas_doctor_lib/architecture_rules.py"],
}

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "tools" / "static_debt_baseline.json"
PYRIGHT = ROOT / "tools" / "static_debt_node" / "node_modules" / ".bin" / "pyright"
SCHEMA_VERSION = 1
TOOLS = ("ruff", "vulture", "pyright", "atlas")
VERSIONS = {"ruff": "0.17.3", "vulture": "2.16", "pyright": "1.1.414",
            "atlas": architecture_rules.RULES_VERSION}
RUFF_PATHS = ("app", "tools", "tests", "scripts", "main.py", "launch.py", "sitecustomize.py")
_VULTURE_LINE = re.compile(r"^(?P<path>.+?):\d+: (?P<message>.+?) \(\d+% confidence")
_VULTURE_RULES = (
    ("unused import", "unused-import"),
    ("unused variable", "unused-variable"),
    ("unused attribute", "unused-attribute"),
    ("unused class", "unused-class"),
    ("unused function", "unused-function"),
    ("unused method", "unused-method"),
    ("unused property", "unused-property"),
    ("unreachable code", "unreachable-code"),
    ("redundant if-condition", "redundant-if-condition"),
)

Findings = dict[str, dict[str, dict[str, int]]]


def _relative(path: str, root: Path) -> str:
    candidate = Path(path)
    if candidate.is_absolute():
        try:
            candidate = candidate.resolve().relative_to(root.resolve())
        except ValueError:
            pass
    return candidate.as_posix()


def _group(rows: Iterable[tuple[str, str]]) -> dict[str, dict[str, int]]:
    grouped: dict[str, Counter[str]] = {}
    for rule, path in rows:
        grouped.setdefault(rule, Counter())[path] += 1
    return {rule: dict(sorted(paths.items())) for rule, paths in sorted(grouped.items())}


def parse_ruff(text: str, root: Path = ROOT) -> dict[str, dict[str, int]]:
    rows = json.loads(text or "[]")
    return _group((row.get("code") or "syntax-error", _relative(row["filename"], root))
                  for row in rows)


def _vulture_rule(message: str) -> str:
    for prefix, rule in _VULTURE_RULES:
        if message.startswith(prefix):
            return rule
    if message.startswith("unsatisfiable"):
        return "unsatisfiable-condition"
    return "other"


def parse_vulture(text: str, root: Path = ROOT) -> dict[str, dict[str, int]]:
    rows = []
    for line in text.splitlines():
        match = _VULTURE_LINE.match(line.strip())
        if match:
            rows.append((_vulture_rule(match["message"]), _relative(match["path"], root)))
    return _group(rows)


def parse_pyright(text: str, root: Path = ROOT) -> dict[str, dict[str, int]]:
    payload = json.loads(text)
    return _group((row.get("rule") or "unclassified", _relative(row["file"], root))
                  for row in payload.get("generalDiagnostics", [])
                  if row.get("severity") in {"error", "warning"})


def _run(command: list[str], root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, cwd=root, capture_output=True, text=True,
                          encoding="utf-8", check=False)


def tool_version(tool: str, root: Path = ROOT, pyright: Path = PYRIGHT) -> str:
    if tool == "atlas":
        return architecture_rules.RULES_VERSION
    if tool == "pyright":
        output = _run([str(pyright), "--version"], root).stdout
    else:
        output = _run([sys.executable, "-m", tool, "--version"], root).stdout
    match = re.search(r"\d+(?:\.\d+)+", output)
    return match.group(0) if match else ""


def collect(tool: str, root: Path = ROOT, pyright: Path = PYRIGHT) -> dict[str, dict[str, int]]:
    if tool == "ruff":
        result = _run([sys.executable, "-m", "ruff", "check", "--no-cache", "--exit-zero",
                       "--output-format", "json", *RUFF_PATHS], root)
        if result.returncode != 0:
            raise RuntimeError(f"ruff failed: {result.stderr.strip()}")
        return parse_ruff(result.stdout, root)
    if tool == "vulture":
        result = _run([sys.executable, "-m", "vulture"], root)
        if result.returncode not in {0, 3}:
            raise RuntimeError(f"vulture failed: {result.stderr.strip()}")
        return parse_vulture(result.stdout, root)
    if tool == "pyright":
        result = _run([str(pyright), "--outputjson", "--pythonpath", sys.executable], root)
        if result.returncode not in {0, 1}:
            raise RuntimeError(f"pyright failed: {result.stderr.strip() or result.stdout[:400]}")
        return parse_pyright(result.stdout, root)
    if tool == "atlas":
        return architecture_rules.collect(root)
    raise ValueError(f"unknown tool: {tool}")


def _total(paths: dict[str, int]) -> int:
    return sum(paths.values())


def compare(baseline: Findings, current: Findings, tools: Iterable[str]) -> dict[str, Any]:
    """Rule totals may not grow (per-file rules: no file may grow); name the grown files."""
    regressions: list[dict[str, Any]] = []
    improvements: list[dict[str, Any]] = []
    for tool in tools:
        old_rules, new_rules = baseline.get(tool, {}), current.get(tool, {})
        for rule in sorted(set(old_rules) | set(new_rules)):
            old, new = old_rules.get(rule, {}), new_rules.get(rule, {})
            row = {"tool": tool, "rule": rule, "baseline": _total(old), "current": _total(new)}
            grown = [{"path": path, "baseline": old.get(path, 0), "current": count}
                     for path, count in sorted(new.items()) if count > old.get(path, 0)]
            per_file = rule in architecture_rules.PER_FILE_RULES
            if row["current"] > row["baseline"] or (per_file and grown):
                row["grown_files"] = grown
                if tool == "atlas":
                    row["help"] = architecture_rules.rule_help(rule)
                regressions.append(row)
            elif row["current"] < row["baseline"]:
                improvements.append(row)
    return {"status": "FAIL" if regressions else "PASS",
            "regressions": regressions, "improvements": improvements}


def tighten(baseline: Findings, current: Findings, tools: Iterable[str]) -> Findings:
    """Return a baseline lowered to ``current``; refuse when any rule grew."""
    report = compare(baseline, current, tools)
    if report["regressions"]:
        raise ValueError("cannot tighten while rules regressed")
    updated = {tool: dict(rules) for tool, rules in baseline.items()}
    for tool in tools:
        updated[tool] = {rule: dict(paths) for rule, paths in current.get(tool, {}).items() if paths}
    return updated


def summary(findings: Findings) -> dict[str, int]:
    return {tool: sum(_total(paths) for paths in rules.values())
            for tool, rules in sorted(findings.items())}


def loosened(base: dict[str, Any], head: dict[str, Any]) -> list[dict[str, Any]]:
    """Rules a baseline allows more of than its base; a changed analyser is re-measured.

    A renamed file may carry its per-file allowance along, never add to the total.
    """
    tools = [tool for tool in base["findings"]
             if base["versions"].get(tool) == head["versions"].get(tool)]
    rows = compare(base["findings"], head["findings"], tools)["regressions"]
    return [row for row in rows if row["current"] > row["baseline"]
            or any(item["baseline"] for item in row["grown_files"])]


def baseline_at(ref: str, root: Path) -> dict[str, Any]:
    shown = _run(["git", "show", f"{ref}:tools/static_debt_baseline.json"], root)
    if shown.returncode != 0:
        raise ValueError(f"no static-debt baseline at {ref}: {shown.stderr.strip()}")
    return _parse_baseline(shown.stdout)


def _parse_baseline(text: str) -> dict[str, Any]:
    payload = json.loads(text)
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("unsupported static-debt baseline schema")
    return payload


def load_baseline(path: Path = BASELINE) -> dict[str, Any]:
    return _parse_baseline(path.read_text(encoding="utf-8"))


def dump_baseline(findings: Findings, path: Path = BASELINE) -> None:
    payload = {"schema_version": SCHEMA_VERSION, "versions": VERSIONS, "findings": findings}
    path.write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def _text_report(report: dict[str, Any]) -> str:
    lines = [f"Static debt: {report['status']}"]
    for tool, total in report.get("totals", {}).items():
        lines.append(f"  {tool}: {total} (baseline {report['baseline_totals'].get(tool, 0)})")
    for row in report.get("regressions", []):
        lines.append(f"REGRESSION {row['tool']} {row['rule']}: {row['baseline']} -> {row['current']}")
        lines.extend(f"    {item['path']}: {item['baseline']} -> {item['current']}"
                     for item in row["grown_files"])
        if row.get("help"):
            lines.append(f"    why: {row['help']}")
    for row in report.get("loosened_baseline", []):
        lines.append(f"BASELINE RAISED {row['tool']} {row['rule']}: {row['baseline']} -> {row['current']}")
    for row in report.get("improvements", []):
        lines.append(f"improved {row['tool']} {row['rule']}: {row['baseline']} -> {row['current']}")
    if report.get("tightened"):
        lines.append("Baseline tightened.")
    elif report.get("improvements") and report["status"] == "PASS":
        lines.append("Lock the gain in with: python -m tools.static_debt --tighten")
    lines.extend(report.get("errors", []))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Static-debt ratchet: Ruff, Vulture, Pyright and Atlas architecture findings may only go down.")
    parser.add_argument("--tools", default=",".join(TOOLS),
                        help="Comma-separated subset of ruff,vulture,pyright,atlas.")
    parser.add_argument("--pyright", type=Path, default=PYRIGHT, help="Pinned pyright executable.")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON.")
    parser.add_argument("--base-ref", help="Also refuse a baseline more permissive than the one at this Git ref.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--tighten", action="store_true",
                      help="Lower the baseline to the current debt (never raises it).")
    mode.add_argument("--write-baseline", action="store_true",
                      help="Record tools absent from the baseline; never overwrites one.")
    args = parser.parse_args(argv)
    tools = [name.strip() for name in args.tools.split(",") if name.strip()]
    if not tools or any(name not in TOOLS for name in tools):
        parser.error(f"--tools must be a subset of {','.join(TOOLS)}")
    stored_findings: Findings = load_baseline(BASELINE)["findings"] if BASELINE.exists() else {}
    if args.write_baseline and any(tool in stored_findings for tool in tools):
        parser.error("--write-baseline only records tools absent from the baseline")

    errors = [f"{tool} {found or 'missing'} != pinned {VERSIONS[tool]}"
              for tool in tools
              if (found := tool_version(tool, ROOT, args.pyright)) != VERSIONS[tool]]
    if errors:
        report: dict[str, Any] = {"schema_version": SCHEMA_VERSION, "status": "ERROR", "errors": errors}
        print(json.dumps(report, indent=2) if args.json else "\n".join(["Static debt: ERROR", *errors]))
        return 2
    raised: list[dict[str, Any]] = []
    if args.base_ref:
        try:
            raised = loosened(baseline_at(args.base_ref, ROOT), load_baseline(BASELINE))
        except (OSError, KeyError, ValueError) as exc:
            report = {"schema_version": SCHEMA_VERSION, "status": "ERROR", "errors": [str(exc)]}
            print(json.dumps(report, indent=2) if args.json else f"Static debt: ERROR\n{exc}")
            return 2
    current = {tool: collect(tool, ROOT, args.pyright) for tool in tools}
    if args.write_baseline:
        dump_baseline({**stored_findings, **current}, BASELINE)
        print(json.dumps({"status": "WRITTEN", "totals": summary(current)}))
        return 0

    baseline = stored_findings
    report = {"schema_version": SCHEMA_VERSION, **compare(baseline, current, tools),
              "totals": summary(current),
              "baseline_totals": {tool: total for tool, total in summary(baseline).items() if tool in tools}}
    if raised:
        report["status"] = "FAIL"
        report["loosened_baseline"] = raised
    if args.tighten and report["status"] == "PASS":
        dump_baseline(tighten(baseline, current, tools), BASELINE)
        report["tightened"] = True
    print(json.dumps(report, indent=2) if args.json else _text_report(report))
    return 1 if report["status"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
