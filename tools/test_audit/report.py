"""Write the measured figures of every module (#589, step 1).

Combines a timing campaign, a coverage campaign and the CI history into one
JSON per run plus the Markdown tables of ``docs/audits/tests/mesure.md``.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from tools.test_audit import measure
from tools.test_audit.history import HISTORY
from tools.test_audit.runner import FIXTURE, RAW, ROOT

PRIORITY = ("encyclopedia_quests", "encyclopedia_achievements", "encyclopedia_guide")
FACTS = RAW / "facts.json"
START, END = "<!-- TEST_AUDIT_TABLES_START -->", "<!-- TEST_AUDIT_TABLES_END -->"


def _module(owner: dict[str, str], test_file: str, targets: list[str], reads: list[str]) -> str:
    """Declared scope of the test file, else the scope of what it runs or reads."""
    for name in (test_file, *targets, *reads):
        if owner.get(name, "unowned") != "unowned":
            return owner[name]
    return "quality_ci"


def build_facts(timing: Path, coverage: Path, history: dict[str, Any], prefixes: list[Path]) -> dict[str, Any]:
    timed = {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in timing.glob("tests.*.json")}
    covered = measure.load(coverage, prefixes)
    sources = sorted(path.relative_to(ROOT).as_posix() for folder in ("app", "local_dofus_data")
                     for path in (ROOT / folder).rglob("*.py"))
    everything = {test: files for run in covered.values() for test, files in run["coverage"].items()
                  if test != FIXTURE}
    target = measure.targets(everything)
    test_files = {module: module.replace(".", "/") + ".py" for module in timed}
    tool_files = [path.relative_to(ROOT).as_posix() for path in (ROOT / "tools").rglob("*.py")]
    owner = measure.owners([*sources, *tool_files, *test_files.values()])
    executed: dict[str, set[int]] = defaultdict(set)
    tests: dict[str, dict[str, Any]] = {}
    for module, payload in sorted(timed.items()):
        run = covered.get(module, {"tests": {}, "coverage": {}})
        for files in run["coverage"].values():
            for name, lines in files.items():
                executed[name] |= lines
        bodies = measure.test_bodies(ROOT / test_files[module])
        for test in payload["declared"]:
            timing_row = payload["tests"].get(test, {"outcome": "not_run", "seconds": 0.0, "reads": []})
            coverage_row = run["tests"].get(test, {"outcome": "not_run", "reads": []})
            files = run["coverage"].get(test, {})
            product = measure.product_only(files)
            tests[test] = {
                "module": _module(owner, test_files[module], target.get(test, []), coverage_row["reads"]),
                "declared_owner": owner[test_files[module]] != "unowned",
                "targets": target.get(test, []), "outcome": timing_row["outcome"],
                "outcome_again": coverage_row["outcome"], "seconds": timing_row["seconds"],
                "files": {name: len(lines) for name, lines in sorted(product.items())},
                "tools": sorted(name for name in files if name.startswith("tools/")),
                "signature": measure.signature(files), "body": bodies.get(test.split(".", 2)[2], ""),
                "text": measure.is_text_test(coverage_row["reads"], files),
                "reads": [name for name in coverage_row["reads"] if name.endswith(measure.SOURCE_SUFFIXES)],
                "history": history.get(test, {}),
            }
    fixtures = {module: payload["total_seconds"] - sum(row["seconds"] for row in payload["tests"].values())
                for module, payload in timed.items()}
    broken = {name: row.get("detail", "")[-300:] for payload in timed.values()
              for name, row in payload["tests"].items() if name not in tests}
    return {"schema_version": 1, "kind": "test_audit_facts", "tests": tests, "broken_fixtures": broken,
            "fixture_seconds": {name: round(value, 3) for name, value in fixtures.items()},
            "sources": {name: {"module": owner[name], **row} for name, row in
                        measure.file_coverage(ROOT, executed, sources).items()}}


def duplicates(facts: dict[str, Any]) -> tuple[list[list[str]], list[list[str]]]:
    """(same body, same executed lines) groups; the second only within one test file."""
    bodies: dict[Any, list[str]] = defaultdict(list)
    lines: dict[Any, list[str]] = defaultdict(list)
    for test, row in facts["tests"].items():
        if row["body"]:
            bodies[row["body"]].append(test)
        if row["signature"] and not row["text"]:
            lines[test.split(".")[1], row["signature"]].append(test)
    return ([group for group in bodies.values() if len(group) > 1],
            [group for group in lines.values() if len(group) > 1])


def module_table(facts: dict[str, Any]) -> dict[str, dict[str, Any]]:
    table: dict[str, dict[str, Any]] = defaultdict(lambda: dict.fromkeys(
        ("tests", "seconds", "text", "skipped", "failed", "same_lines", "caught", "ever_failed",
         "statements", "executed", "functions", "never_entered"), 0))
    same_lines = {test for group in duplicates(facts)[1] for test in group[1:]}
    for test, row in facts["tests"].items():
        entry = table[row["module"]]
        entry["tests"] += 1
        entry["seconds"] += row["seconds"]
        entry["text"] += row["text"]
        entry["skipped"] += row["outcome"] == "skip"
        entry["failed"] += row["outcome"] in ("fail", "error", "not_run")
        entry["same_lines"] += test in same_lines
        entry["ever_failed"] += bool(row["history"])
        entry["caught"] += bool(row["history"].get("code"))
    for row in facts["sources"].values():
        entry = table[row["module"]]
        for key in ("statements", "executed", "functions"):
            entry[key] += row[key]
        entry["never_entered"] += len(row["never_entered"])
    return dict(sorted(table.items(), key=lambda item: (
        PRIORITY.index(item[0]) if item[0] in PRIORITY else len(PRIORITY), item[0])))


def markdown(facts: dict[str, Any]) -> str:
    def percent(part: int, total: int) -> str:
        return f"{100 * part / total:.0f} %".replace(".", ",") if total else "–"

    lines = ["| Module | Tests | Durée (s) | Code exécuté | Fonctions jamais entrées | Tests de texte |"
             " Mêmes lignes qu'un autre | Déjà en échec en CI | Défaut réel attrapé |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    table = module_table(facts)
    total = {key: sum(row[key] for row in table.values()) for key in next(iter(table.values()))}
    for name, row in [*table.items(), ("**Total**", total)]:
        lines.append(f"| {name} | {row['tests']} | {row['seconds']:.1f} | {percent(row['executed'], row['statements'])}"
                     f" | {row['never_entered']} / {row['functions']} | {row['text']} | {row['same_lines']}"
                     f" | {row['ever_failed']} | {row['caught']} |".replace(".", ","))
    for module in PRIORITY:
        worst = sorted(((name, row) for name, row in facts["sources"].items()
                        if row["module"] == module and row["never_entered"]),
                       key=lambda item: -sum(part["statements"] for part in item[1]["never_entered"]))[:8]
        lines += ["", f"### {module} : fichiers les moins protégés", "",
                  "| Fichier | Exécuté | Fonctions jamais entrées |", "|---|---:|---|"]
        for name, row in worst:
            names = [part["name"] for part in sorted(row["never_entered"], key=lambda part: -part["statements"])]
            shown = ", ".join(f"`{part}`" for part in names[:5]) + (f" et {len(names) - 5} autres" if len(names) > 5 else "")
            lines.append(f"| `{name}` | {percent(row['executed'], row['statements'])} | {shown} |")
    slow = sorted(facts["tests"].items(), key=lambda item: -item[1]["seconds"])[:15]
    lines += ["", "### Tests les plus lents", "", "| Test | Secondes |", "|---|---:|"]
    lines += [f"| `{name.removeprefix('tests.')}` | {row['seconds']:.2f} |" for name, row in slow]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timing", type=Path, default=RAW / "timing")
    parser.add_argument("--coverage", type=Path, default=RAW / "coverage")
    parser.add_argument("--checkout", action="append", type=Path, default=[],
                        help="checkouts used by the campaign (repeatable)")
    parser.add_argument("--document", type=Path, default=ROOT / "docs/audits/tests/mesure.md")
    args = parser.parse_args(argv)
    history = json.loads(HISTORY.read_text(encoding="utf-8"))["tests"] if HISTORY.is_file() else {}
    facts = build_facts(args.timing, args.coverage, history, [ROOT, *args.checkout])
    FACTS.parent.mkdir(parents=True, exist_ok=True)
    FACTS.write_text(json.dumps(facts, ensure_ascii=False), encoding="utf-8")
    text = args.document.read_text(encoding="utf-8")
    before, rest = text.split(START, 1)
    args.document.write_text(before + START + "\n" + markdown(facts) + "\n" + END + rest.split(END, 1)[1],
                             encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
