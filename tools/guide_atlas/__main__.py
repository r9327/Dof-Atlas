"""CLI: write the 95 Atlas guides from the resolved source facts.

Read-only by default: prints the counts. ``--write`` writes the guides and
their index. Exit codes: 0 done, 1 blocking problem, 2 missing game data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from tools.ganymede_guides import source
from tools.guide_atlas import brief_check, catalog, conditions, disputes, shared, trust
from tools.guide_atlas.build import FORMAT, build_guide, dump, shipped
from tools.guide_atlas.check import blocking
from tools.guide_atlas.fidelity import misread, unlinked
from tools.guide_atlas.reading import unreadable
from tools.guide_atlas.facts import GUIDES, FactsError, load

TOOL_SPEC = {
    "schema_version": 1,
    "id": "guide_atlas",
    "role": "Writes the Atlas guides (steps, header, tips, what is left to the owner) from resolved facts",
    "capabilities": ["guide_generation", "guide_check"],
    "modes": ["report", "write"],
    "cost_hint": "cheap",
    "side_effects": "repo_mutation_explicit",
    "structured_output": True,
    "canonical": False,
    "recommended_tests": ["tests.test_guide_atlas"],
    "target_scopes": ["data/encyclopedia/guides/atlas_guides/"],
}
OUTPUT = GUIDES / "atlas_guides"
TRUST = "guide_trust.json"  # beside the guides: what is not sure in them
INDEX_KEYS = ("id", "title", "category", "category_label", "level", "counts")


def _json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def run(selected: list[int], output: Path, write: bool) -> tuple[int, dict[str, Any]]:
    facts = load()
    listed = {int(row["ganymede_guide_id"]): row for row in _json(GUIDES / "ganymede_main_index.json")["guides"]}
    report: dict[str, Any] = {"guides": 0, "steps": 0, "photos": 0, "advice": 0, "infos": 0, "checked_against_source": 0, "blocking": {}}
    if write:
        output.mkdir(parents=True, exist_ok=True)
    doubts: dict[str, list[trust.Doubt]] = {}
    totals: Counter[str] = Counter()
    disagreements: set[str] = set()
    common = shared.Shared()
    for number in selected or sorted(catalog.GUIDES):
        extracted = _json(GUIDES / f"ganymede_extracted/{number}.json")
        resolved = _json(GUIDES / f"ganymede_resolved/{number}.json")
        whole = build_guide(extracted, resolved, listed[number], facts)
        guide = shipped(whole, facts)
        problems = blocking(whole, extracted, facts) + brief_check.lost(whole, guide, facts) + unreadable(guide) + disputes.problems(resolved) + conditions.problems(whole, resolved["steps"], facts) + _against_source(number, whole, extracted, report)
        if problems:
            report["blocking"][guide["id"]] = problems
        doubts[guide["id"]] = trust.doubts(whole, resolved, facts)
        totals += trust.totals(whole)
        disagreements |= disputes.known(resolved)
        common.add(whole)
        report["guides"] += 1
        report["steps"] += guide["counts"]["steps"]
        for kind in ("photos", "advice", "infos"):
            report[kind] += guide["counts"][kind]
        if write:
            (output / f"{guide['id']}.json").write_text(dump(guide), encoding="utf-8")
    if not selected and (useless := sorted(set(disputes.table()) - disagreements)):
        report["blocking"]["disputes.json"] = [f"{key} : preuve d'un désaccord qui n'existe plus" for key in useless]
    if different := common.problems():
        report["blocking"]["guides comparés"] = different
    if write:
        (output / "index.json").write_text(index(output), encoding="utf-8")
    if write and not selected:
        (output.parent / TRUST).write_text(trust.report(doubts, totals), encoding="utf-8")
    return (1 if report["blocking"] else 0), report


def _against_source(number: int, guide: dict[str, Any], extracted: dict[str, Any], report: dict[str, Any]) -> list[str]:
    """Only where the owner's private copy of the source is present."""
    cached = source.read_cache(source.DEFAULT_CACHE, number)
    if cached is None:
        return []
    report["checked_against_source"] += 1
    pages = source.merge_pages(number, cached[0]).steps
    return [f"étape {step['step']} : {gap}" for raw, step, mine in zip(pages, extracted["steps"], guide["steps"], strict=True)
            for gap in [*misread(raw.markup, step), *unlinked(raw.markup, mine)]]


def index(output: Path) -> str:
    """What the home page needs without opening any guide, and the digest of each file.

    Digests are over LF bytes, as the reader checks them: Windows may check the files out with CRLF.
    """
    rows = []
    for path in sorted(output.glob("[0-9]*.json")):
        raw = path.read_bytes().replace(b"\r\n", b"\n")
        guide = json.loads(raw)
        rows.append({**{key: guide[key] for key in INDEX_KEYS}, "sha256": hashlib.sha256(raw).hexdigest(),
                     "steps": [step["id"] for step in guide["steps"]]})
    head = json.dumps({"format": f"{FORMAT}-index"}, ensure_ascii=False)
    body = ",\n".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in rows)
    return f'{head[:-1]}, "guides": [\n{body}\n]}}\n'


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.guide_atlas", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--guide-id", type=int, action="append", default=[], help="source guide number (repeatable)")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    try:
        status, report = run(args.guide_id, args.output_dir, args.write)
    except FactsError as exc:
        print(json.dumps({"status": "ERROR", "error": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return status


if __name__ == "__main__":
    sys.exit(main())
