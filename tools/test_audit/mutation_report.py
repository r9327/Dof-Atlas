"""Figures of the mutation campaign (#589, step 2) and its Markdown tables."""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from tools.test_audit.confirm import ENOUGH, results
from tools.test_audit.mutation import CRITICAL, domain_of
from tools.test_audit.report import FACTS
from tools.test_audit.runner import RAW, ROOT

START, END = "<!-- TEST_MUTATION_TABLES_START -->", "<!-- TEST_MUTATION_TABLES_END -->"


def _optional(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def on_target(targets: list[str]) -> bool:
    """Whether everything a test is about was open to mutation."""
    real = [name for name in targets if not name.startswith("tools/test_audit/")]
    return bool(real) and all(domain_of(name) for name in real)


def summarize(output: Path, targets: dict[str, list[str]]) -> dict[str, Any]:
    """Status of every mutant and of every test that met at least one mutant.

    A mutant ``survived`` only if all the tests that execute it ran against it;
    a test is ``silent`` only after the second check, and only if the mutated
    files are what it is about. The rest is ``undecided``.
    """
    plan = json.loads((output / "plan.json").read_text(encoding="utf-8"))
    killed, survived = results(output)
    confirmed, remote = _optional(output / "confirmed.json"), _optional(output / "confirmed_mutants.json")
    left_out = {mutant for path in output.glob("tests.*.json")
                for mutant in json.loads(path.read_text(encoding="utf-8"))["left_out"]}
    detected = set().union(*killed.values()) | {row["killed"] for row in confirmed.values() if row["killed"]}
    detected |= {key for key, value in remote.items() if value}
    tried = set().union(*survived.values())
    mutants = {}
    for row in plan["mutants"]:
        key = row["id"]
        complete = key in tried and key not in left_out and remote.get(key, False) is not None
        status = "detected" if key in detected else "survived" if complete else "undecided"
        mutants[key] = {"domain": row["domain"], "file": row["file"], "function": row["function"], "status": status}
    tests: dict[str, dict[str, Any]] = {}
    for test in sorted({*killed, *survived}):
        second = confirmed.get(test, {"killed": None, "survived": 0, "text_dependent": []})
        if killed.get(test) or second["killed"]:
            status = "detects"
        else:
            proven = second["survived"] >= ENOUGH and not second["text_dependent"] and on_target(targets.get(test, []))
            status = "silent" if proven else "undecided"
        tests[test] = {"status": status, "detected": max(len(killed.get(test, ())), int(bool(second["killed"]))),
                       "tried": max(len(killed.get(test, ())) + len(survived.get(test, ())), second["survived"])}
    return {"possible": plan["possible"], "never_executed": plan["never_executed"], "mutants": mutants, "tests": tests}


def blind_functions(mutants: dict[str, dict[str, Any]], minimum: int = 3) -> list[tuple[str, str, str, int]]:
    """Executed functions where no mutant is detected and at least ``minimum`` survived."""
    counts: dict[tuple[str, str, str], Counter[str]] = defaultdict(Counter)
    for row in mutants.values():
        counts[row["domain"], row["file"], row["function"]][row["status"]] += 1
    return sorted((*key, count["survived"]) for key, count in counts.items()
                  if not count["detected"] and count["survived"] >= minimum)


def _percent(part: int, total: int) -> str:
    return f"{100 * part / total:.0f} %" if total else "–"


def markdown(summary: dict[str, Any]) -> str:
    lines = ["| Domaine | Mutants retenus | Détectés | Survivants | Indécis | Taux de détection |",
             "|---|---:|---:|---:|---:|---:|"]
    total: Counter[str] = Counter()
    for domain in CRITICAL:
        count = Counter(row["status"] for row in summary["mutants"].values() if row["domain"] == domain)
        total += count
        lines.append(_row(domain, count))
    lines.append(_row("**Total**", total))
    status = Counter(row["status"] for row in summary["tests"].values())
    lines += ["", f"Tests ayant rencontré au moins un mutant : {len(summary['tests'])}. "
              f"Détectent : {status['detects']}. Muets : {status['silent']}. Indécis : {status['undecided']}.",
              "", "### Tests qui ne détectent aucun mutant", "", "| Test | Mutants essayés |", "|---|---:|"]
    lines += [f"| `{test.removeprefix('tests.')}` | {row['tried']} |"
              for test, row in summary["tests"].items() if row["status"] == "silent"]
    lines += ["", "### Fonctions exécutées sans aucune détection", "",
              "| Domaine | Fichier | Fonction | Survivants |", "|---|---|---|---:|"]
    lines += [f"| {domain} | `{name}` | `{function}` | {count} |"
              for domain, name, function, count in blind_functions(summary["mutants"])]
    return "\n".join(lines)


def _row(name: str, count: Counter[str]) -> str:
    decided = count["detected"] + count["survived"]
    return (f"| {name} | {decided + count['undecided']} | {count['detected']} | {count['survived']}"
            f" | {count['undecided']} | {_percent(count['detected'], decided)} |")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=RAW / "mutation")
    parser.add_argument("--document", type=Path, default=ROOT / "docs/audits/tests/mutation.md")
    parser.add_argument("--facts", type=Path, default=FACTS, help="written by tools.test_audit.report")
    args = parser.parse_args(argv)
    facts = json.loads(args.facts.read_text(encoding="utf-8"))["tests"]
    summary = summarize(args.output, {test: row["targets"] for test, row in facts.items()})
    (args.output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
    before, rest = args.document.read_text(encoding="utf-8").split(START, 1)
    args.document.write_text(before + START + "\n" + markdown(summary) + "\n" + END + rest.split(END, 1)[1],
                             encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
