"""CLI: extract Ganymède guides into ``atlas.ganymede_guide/v1`` files.

Read-only by default: prints the completeness report. ``--fetch`` explicitly
requests missing public pages (``--refresh`` re-requests cached ones) with a
delay between requests; ``--write`` writes one JSON file per guide plus the
completeness report and quest crosswalk. Exit codes: 0 complete, 1 gaps,
2 invalid usage or source error.
"""
from __future__ import annotations

from typing import Any

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

from tools.ganymede_guides import npc_names, source
from tools.ganymede_guides.extract import build_crosswalk, build_guide, dump_lines
from tools.ganymede_guides.report import global_report, guide_row

TOOL_SPEC = {
    "schema_version": 1,
    "id": "ganymede_guides",
    "role": "Ganymède guide extractor: steps -> typed actions -> IDs, completeness report",
    "capabilities": ["extraction", "guide_data", "completeness_report"],
    "modes": ["report", "fetch", "write"],
    "cost_hint": "cheap",
    "side_effects": "repo_mutation_explicit",
    "structured_output": True,
    "canonical": False,
    "recommended_tests": ["tests.test_ganymede_guides_extract"],
    "target_scopes": ["data/encyclopedia/guides/ganymede_extracted/"],
}

DEFAULT_OUTPUT = source.ROOT / "data/encyclopedia/guides/ganymede_extracted"


def _dump(data: object) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def _crosswalk_rows(crosswalk: dict[int, list[int]]) -> list[dict[str, Any]]:
    """One line per hundred Ganymède quest numbers keeps the file compact."""
    rows: dict[int, dict[str, list[int]]] = {}
    for gid, ids in crosswalk.items():
        rows.setdefault(gid // 100 * 100, {})[str(gid)] = ids
    return [{"from": start, "pairs": pairs} for start, pairs in sorted(rows.items())]


def _load_cached(cache_dir: Path, index: list[dict[str, Any]]):
    cached: dict[int, tuple[source.SourceGuide, dict[str, Any]]] = {}
    errors: dict[int, str] = {}
    for row in index:
        gid = row["ganymede_guide_id"]
        try:
            entry = source.read_cache(cache_dir, gid)
            if entry is not None:
                pages, meta = entry
                cached[gid] = (source.merge_pages(gid, pages), meta)
        except ValueError as exc:
            errors[gid] = str(exc)
    return cached, errors


def run(args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    index = source.load_index(args.index)
    by_id = {row["ganymede_guide_id"]: row for row in index}
    selected = args.guide_id or list(by_id)
    unknown = [g for g in selected if g not in by_id]
    if unknown:
        raise ValueError(f"guide IDs absent from the index: {unknown}")
    if args.fetch:
        first = True
        for gid in selected:
            if not args.refresh and source.read_cache(args.cache_dir, gid) is not None:
                continue
            if not first:
                time.sleep(args.delay)
            first = False
            pages = source.fetch_guide(gid, int(by_id[gid]["listed_step_count"]),
                                       timeout=args.timeout, delay=args.delay)
            source.write_cache(args.cache_dir, gid, pages, dt.date.today().isoformat())
    npc_table = npc_names.load(args.game_dir)
    cached, errors = _load_cached(args.cache_dir, index)
    # The crosswalk always uses every cached guide so one guide's output does
    # not depend on which guides were selected.
    crosswalk = build_crosswalk([guide for guide, _ in cached.values()])
    docs: dict[int, dict[str, Any]] = {}
    rows = []
    for gid in selected:
        listed = by_id[gid].get("listed_step_count")
        if gid not in cached:
            rows.append(guide_row(gid, None, listed, None, errors.get(gid, "not_cached")))
            continue
        guide, meta = cached[gid]
        doc = build_guide(guide, by_id[gid], crosswalk, meta.get("retrieved_on"), npc_table)
        again = build_guide(guide, by_id[gid], crosswalk, meta.get("retrieved_on"), npc_table)
        docs[gid] = doc
        rows.append(guide_row(gid, doc, listed, dump_lines(doc, "steps") == dump_lines(again, "steps")))
    report = global_report(rows, crosswalk, len(index))
    if args.write:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        for gid, doc in docs.items():
            (args.output_dir / f"{gid}.json").write_text(dump_lines(doc, "steps"), encoding="utf-8")
        (args.output_dir / "_completeness.json").write_text(dump_lines(report, "guides"), encoding="utf-8")
        (args.output_dir / "_quest_crosswalk.json").write_text(dump_lines({
            "schema_version": 1,
            "format": "atlas.ganymede_quest_crosswalk/v1",
            "meaning": "Ganymede quest number -> DofusDB quest IDs named by its own quest blocks",
            "rows": _crosswalk_rows(crosswalk),
        }, "rows"), encoding="utf-8")
    status = 0 if not report["gaps"] and report["summary"]["all_deterministic"] else 1
    return status, report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.ganymede_guides", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--guide-id", type=int, action="append", help="restrict to one guide (repeatable)")
    parser.add_argument("--fetch", action="store_true", help="request missing public pages explicitly")
    parser.add_argument("--refresh", action="store_true", help="with --fetch, re-request cached guides")
    parser.add_argument("--delay", type=float, default=3.0, help="seconds between requests (min 2)")
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--cache-dir", type=Path, default=source.DEFAULT_CACHE)
    parser.add_argument("--index", type=Path, default=source.INDEX)
    parser.add_argument("--game-dir", type=Path, default=npc_names.GAME_DIR,
                        help="pinned game data holding npcs.json and languages/en.json")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--write", action="store_true", help="write guide files and reports")
    parser.add_argument("--json", action="store_true", help="print the full report as JSON")
    args = parser.parse_args(argv)
    if args.refresh and not args.fetch:
        parser.error("--refresh requires --fetch")
    if args.delay < source.MIN_DELAY_SECONDS or args.timeout <= 0:
        parser.error(f"--delay must be >= {source.MIN_DELAY_SECONDS} and --timeout positive")
    try:
        status, report = run(args)
    except (OSError, ValueError, npc_names.NpcNamesError) as exc:
        print(json.dumps({"schema_version": 1, "status": "ERROR", "error": str(exc)}), file=sys.stderr)
        return 2
    if args.json:
        print(_dump(report), end="")
    else:
        print(_dump({"schema_version": 1, "status": "COMPLETE" if status == 0 else "GAPS",
                     "write": args.write, "summary": report["summary"], "gaps": report["gaps"]}), end="")
    return status


if __name__ == "__main__":
    sys.exit(main())
