"""Turn the measures into registry rows and into the list of missing tests (#589, step 3).

A verdict is only as strong as its ``proof``:

* ``défaut``    a failure of this test led to a fix in the code;
* ``mutation``  it detects at least one deliberate error;
* ``unique``    it is the only test running some application function;
* ``aucune``    none of these: nothing says it is useless, nothing says it helps.

Judgements made by reading the code live in ``docs/audits/tests/decisions.json``.
"""
from __future__ import annotations

import argparse
import ast
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from tools.test_audit import measure, registry
from tools.test_audit.mutation import domain_of
from tools.test_audit.mutation_report import blind_functions
from tools.test_audit.report import FACTS
from tools.test_audit.runner import FIXTURE, RAW, ROOT

AUDITS = ROOT / "docs" / "audits" / "tests"
# From this number of application files on, reading text is a repository-wide guardrail.
GUARDRAIL = 10
UPCOMING = ("encyclopedia_quests", "encyclopedia_achievements", "encyclopedia_guide")
PLATFORM = ("win32", "windows", "npcap", "pyside", "native", "raw_socket", "elevat")
START, END = "<!-- TEST_REGISTRY_TABLES_START -->", "<!-- TEST_REGISTRY_TABLES_END -->"


def functions_run(modules: dict[str, dict[str, Any]], root: Path = ROOT) -> dict[str, dict[str, set[str]]]:
    """``{test: {file: functions entered}}`` for application and tool code."""
    cache: dict[str, list[dict[str, Any]]] = {}
    found: dict[str, dict[str, set[str]]] = {}
    for payload in modules.values():
        for test, files in payload["coverage"].items():
            if test == FIXTURE:
                continue
            entered = {}
            for name, lines in files.items():
                if name.startswith("tools/test_audit/"):
                    continue
                if name not in cache:
                    cache[name] = measure.functions((root / name).read_text(encoding="utf-8-sig"))
                if names := {row["name"] for row in cache[name] if row["body"] & lines}:
                    entered[name] = names
            found[test] = entered
    return found


def only_forbids(path: Path) -> set[str]:
    """``Class.test`` whose every assertion is an absence: a ban has no behaviour to test instead."""
    found = set()
    for node in ast.parse(path.read_text(encoding="utf-8-sig")).body:
        if not isinstance(node, ast.ClassDef):
            continue
        for item in node.body:
            if isinstance(item, ast.FunctionDef) and item.name.startswith("test"):
                checks = {call.func.attr for call in ast.walk(item) if isinstance(call, ast.Call)
                          and isinstance(call.func, ast.Attribute) and call.func.attr.startswith("assert")}
                if checks and checks <= {"assertNotIn", "assertNotRegex"}:
                    found.add(f"{node.name}.{item.name}")
    return found


def protects(entered: dict[str, set[str]], spread: Counter[tuple[str, str]], reads: list[str]) -> list[str]:
    """Up to three functions, the most specific to the test first; else the files it reads."""
    rows = [(name, function) for name, names in entered.items() for function in names]
    product = [row for row in rows if row[0].startswith(measure.PRODUCT)]
    ranked = sorted(product or rows, key=lambda row: (spread[row], row))[:3]
    return [f"{name}:{function}" for name, function in ranked] or reads[:3]


def decide(row: dict[str, Any], mutation: dict[str, Any] | None, unique: bool,
           product_reads: list[str], *, forbids: bool = False, runs_tool: bool = False) -> tuple[str, str, str]:
    """(verdict, proof, reason) from the measures alone."""
    history = row["history"]
    detected = mutation["detected"] if mutation and mutation["status"] == "detects" else 0
    proof = "défaut" if history.get("code") else "mutation" if detected else "unique" if unique else "aucune"
    if row["outcome"] == "skip":
        return "garder", proof, "Non exécuté sous Linux : à juger sous Windows."
    # A test running a tool checks that tool, even when the tool reads the application.
    if row["text"] and product_reads and not runs_tool:
        if forbids:
            return "garder", proof, "Interdit d'architecture : vérifie l'absence d'un import ou d'un appel."
        if len(product_reads) >= GUARDRAIL:
            return "garder", proof, "Garde-fou d'architecture : parcourt le code de toute l'app."
        extra = " A déjà attrapé un défaut : ne le retirer qu'une fois remplacé." if history.get("code") else ""
        return "réécrire", proof, "Vérifie le texte du code, pas son comportement." + extra
    if history.get("code"):
        reason = "A déjà attrapé un défaut corrigé dans le code."
    elif detected:
        reason = f"Détecte {detected} erreurs volontaires." if detected > 1 else "Détecte une erreur volontaire."
    elif unique:
        reason = "Seul test à exécuter une partie du code qu'il protège."
    elif row["text"]:
        reason = "Règle du dépôt : le texte vérifié est l'objet du test."
    elif mutation and mutation["status"] == "undecided":
        reason = "Mutation non concluante : valeur non prouvée, à examiner en premier."
    else:
        reason = "Aucun mutant essayé sur ce test : valeur non prouvée."
    if history.get("flaky"):
        reason += " Instabilité suspectée en CI."
    return "garder", proof, reason


def build(facts: dict[str, Any], mutation: dict[str, Any], modules: dict[str, dict[str, Any]],
          decisions: dict[str, list[str]]) -> dict[str, dict[str, Any]]:
    entered = functions_run(modules)
    spread: Counter[tuple[str, str]] = Counter(
        (name, function) for files in entered.values() for name, names in files.items() for function in names)
    static = registry.current_tests()
    bans = {name: only_forbids(ROOT / (name.replace(".", "/") + ".py")) for name in static}
    tests: dict[str, Any] = {}
    owner: dict[str, Counter[str]] = defaultdict(Counter)
    seconds: Counter[str] = Counter()
    for test, row in facts["tests"].items():
        test_file = ".".join(test.split(".")[:2])
        owner[test_file][row["module"]] += 1
        seconds[test_file] += row["seconds"]
        mine = entered.get(test, {})
        unique = any(spread[name, function] == 1 for name, names in mine.items()
                     if name.startswith(measure.PRODUCT) for function in names)
        reads = [name for name in row["reads"] if (ROOT / name).is_file()]
        verdict, proof, reason = decide(row, mutation["tests"].get(test), unique,
                                        [name for name in reads if name.startswith(measure.PRODUCT)],
                                        forbids=test.split(".", 2)[2] in bans.get(test_file, ()), runs_tool=bool(mine))
        if test in decisions:
            verdict, reason = decisions[test]
        entry = {"verdict": verdict, "proof": proof, "reason": reason, "seconds": round(row["seconds"], 3),
                 "protects": protects(mine, spread, reads)}
        if row["history"]:
            entry["history"] = row["history"]
        if test in mutation["tests"]:
            entry["mutation"] = [mutation["tests"][test][key] for key in ("status", "detected", "tried")]
        if test not in static.get(test_file, ()):
            entry["inherited"] = True
        tests[test] = entry
    if unknown := decisions.keys() - tests.keys():
        raise ValueError(f"Decisions about unknown tests: {sorted(unknown)}")
    test_files = {}
    for name, payload in modules.items():
        if name not in owner:
            continue
        executed = {path for files in payload["coverage"].values() for path in files
                    if path.startswith(measure.PRODUCT)}
        test_files[name] = {"module": owner[name].most_common(1)[0][0],
                            "seconds": round(seconds[name] + max(0.0, facts["fixture_seconds"].get(name, 0.0)), 2),
                            "executes": sorted(executed)}
    return {"tests": tests, "test_files": test_files}


def mentioned(paths: list[Path]) -> set[str]:
    """Names used somewhere, as code or inside a string; a definition is not a use."""
    names: set[str] = set()
    for path in paths:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
            if isinstance(node, ast.Name):
                names.add(node.id)
            elif isinstance(node, ast.Attribute):
                names.add(node.attr)
            elif isinstance(node, ast.alias):
                names.add(node.name)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.isidentifier():
                names.add(node.value)
    return names


def missing(facts: dict[str, Any], mutation: dict[str, Any], used: set[str]) -> list[dict[str, Any]]:
    """Unprotected functions of the application, highest risk first.

    1 critical code of an upcoming V4 module or already run without any
    detection; 2 other critical code; 3 upcoming V4 modules; 4 the rest;
    5 not measurable on Linux, or developer tooling.
    """
    rows = []
    for name, source in facts["sources"].items():
        for part in source["never_entered"]:
            short = part["name"].rsplit(".", 1)[-1]
            kind = "jamais exécutée" if short in used or short.startswith("__") else "jamais exécutée ni citée"
            rows.append({"file": name, "function": part["name"], "kind": kind,
                         "size": part["statements"], "module": source["module"]})
    for _domain, name, function, survivors in blind_functions(mutation["mutants"]):
        rows.append({"file": name, "function": function, "kind": "aucune erreur détectée", "size": survivors,
                     "module": facts["sources"][name]["module"]})
    for row in rows:
        critical = domain_of(row["file"]) is not None
        upcoming = row["module"] in UPCOMING
        if "/tools/" in row["file"] or any(word in row["file"].lower() for word in PLATFORM):
            row["risk"] = 5
        elif critical and (upcoming or row["kind"] == "aucune erreur détectée"):
            row["risk"] = 1
        else:
            row["risk"] = 2 if critical else 3 if upcoming else 4
    return sorted(rows, key=lambda row: (row["risk"], -row["size"], row["file"], row["function"]))


def markdown(rows: dict[str, dict[str, Any]], gaps: list[dict[str, Any]]) -> str:
    modules: dict[str, Counter[str]] = defaultdict(Counter)
    for name, row in rows["tests"].items():
        module = rows["test_files"][".".join(name.split(".")[:2])]["module"]
        for key in (row["verdict"], "preuve " + row.get("proof", "aucune")):
            modules[module][key] += 1
            modules["**Total**"][key] += 1
        modules[module]["tests"] += 1
        modules["**Total**"]["tests"] += 1
    keys = ("tests", "garder", "fusionner", "réécrire", "supprimer", "à mesurer",
            "preuve défaut", "preuve mutation", "preuve unique", "preuve aucune")
    order = sorted(modules, key=lambda name: (name == "**Total**", name not in UPCOMING, name))
    lines = ["| Module | " + " | ".join(key.capitalize() for key in keys) + " |", "|---|" + "---:|" * len(keys)]
    lines += [f"| {name} | " + " | ".join(str(modules[name][key]) for key in keys) + " |" for name in order]
    count = Counter(row["risk"] for row in gaps)
    unused = sum(row["kind"].endswith("citée") for row in gaps if row["risk"] < 5)
    lines += ["", "### Tests manquants", "", f"Dont {unused} fonctions que rien dans l'app ne cite (risques 1 à 4) : "
              "code peut-être mort, à vérifier avant d'écrire un test.", "", "Fonctions sans protection par niveau de risque : "
              + ", ".join(f"{level} → {count[level]}" for level in range(1, 6)) + "."]
    for level, title in ((1, "Risque 1"), (2, "Risque 2"), (3, "Risque 3")):
        lines += ["", f"#### {title}", "", "| Fichier | Fonction | Constat | Instructions |", "|---|---|---|---:|"]
        lines += [f"| `{row['file']}` | `{row['function']}` | {row['kind']} | {row['size']} |"
                  for row in [row for row in gaps if row["risk"] == level][:20]]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coverage", type=Path, default=RAW / "coverage")
    parser.add_argument("--mutation", type=Path, default=RAW / "mutation" / "summary.json")
    parser.add_argument("--facts", type=Path, default=FACTS)
    parser.add_argument("--checkout", action="append", type=Path, default=[])
    parser.add_argument("--document", type=Path, default=AUDITS / "registre.md")
    args = parser.parse_args(argv)
    facts = json.loads(args.facts.read_text(encoding="utf-8"))
    mutation = json.loads(args.mutation.read_text(encoding="utf-8"))
    decisions = json.loads((AUDITS / "decisions.json").read_text(encoding="utf-8"))["tests"]
    rows = build(facts, mutation, measure.load(args.coverage, [ROOT, *args.checkout]), decisions)
    registry.sync(rows, registry.current_tests())
    registry.write(rows)
    product = [*(ROOT / "app").rglob("*.py"), *(ROOT / "local_dofus_data").rglob("*.py"),
               *(path for name in ("main.py", "launch.py") if (path := ROOT / name).is_file())]
    gaps = missing(facts, mutation, mentioned(product))
    lines = ",\n".join("  " + json.dumps(row, ensure_ascii=False) for row in gaps if row["risk"] < 5)
    (AUDITS / "missing-tests.json").write_text(
        f'{{\n "schema_version": 1,\n "kind": "missing_tests",\n "functions": [\n{lines}\n ]\n}}\n',
        encoding="utf-8", newline="\n")
    before, rest = args.document.read_text(encoding="utf-8").split(START, 1)
    args.document.write_text(before + START + "\n" + markdown(rows, gaps) + "\n" + END + rest.split(END, 1)[1],
                             encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
