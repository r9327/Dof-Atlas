"""CLI: build the unified guide base from game data and the three guide sources.

Reads the pinned Doduda files (``scripts.windows.quest_assets --download`` and
``scripts.windows.craft_seed --download``), the resolved Ganymede guides, the
Atlas guides and the canonical chapters of the Atlas manual route. Read-only
by default: prints the summary. ``--write`` writes the base files. Exit codes:
0 done, 1 non-deterministic result, 2 missing or unverified input.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from tools.ganymede_guides.extract import dump_compact
from tools.ganymede_ids import game as ids_game
from tools.guide_base import conflicts, graph, sources
from tools.guide_base.game import BaseData, load
from tools.guide_base.report import build_report

TOOL_SPEC = {
    "schema_version": 1,
    "id": "guide_base",
    "role": "Unified guide base: quests, prerequisites graph, achievements, conflicts report",
    "capabilities": ["guide_data", "prerequisite_graph", "conflict_report"],
    "modes": ["report", "write"],
    "cost_hint": "cheap",
    "side_effects": "repo_mutation_explicit",
    "structured_output": True,
    "canonical": False,
    "recommended_tests": ["tests.test_guide_base"],
    "target_scopes": ["data/encyclopedia/guides/unified/"],
}

ROOT = ids_game.ROOT
GUIDES = ROOT / "data/encyclopedia/guides"
MANUAL = ROOT / "data/routes/guide_ultime_manual"
DEFAULT_OUTPUT = GUIDES / "unified"
FORMAT = "atlas.guide_base/v1"


def manual_chapters(manual_dir: Path) -> list[tuple[str, dict[str, Any]]]:
    from app.modules.encyclopedia.services.guide_ultime_manual_route import load_manual_chapter

    manifest = json.loads((manual_dir / "manifest_v1.json").read_text(encoding="utf-8"))
    return [(c["id"], load_manual_chapter(manual_dir / c["file"]))
            for c in manifest["canonical"]["chapters"]]


def collect(base: BaseData, guides: Path, chapters: list[tuple[str, dict[str, Any]]]):
    resolved = guides / "ganymede_resolved"
    occurrences = [*sources.ganymede(resolved), *sources.atlas(guides)]
    found, unresolved = sources.manual(chapters, base)
    occurrences += found
    cycle_rows = graph.cycles(base)
    rows = [*conflicts.order(base, occurrences), *conflicts.declared(base, occurrences),
            *conflicts.unknown_ids(base, occurrences), *conflicts.locations(resolved),
            *conflicts.manual_names(unresolved), *conflicts.criteria(base, cycle_rows)]
    return (graph.quest_nodes(base, occurrences), graph.achievement_nodes(base, occurrences),
            graph.dungeon_nodes(base, occurrences), graph.monster_nodes(base), rows)


def _chunks(rows: list[dict[str, Any]], size: int) -> dict[int, list[dict[str, Any]]]:
    chunks: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        chunks.setdefault(row["id"] // size * size, []).append(row)
    return chunks


def outputs(base: BaseData, guides: Path, chapters: list[tuple[str, dict[str, Any]]]) -> dict[str, str]:
    """Every output file's text, built twice to check determinism."""
    first = collect(base, guides, chapters)
    deterministic = first == collect(base, guides, chapters)
    quests, achievements, dungeons, monsters, rows = first
    head = {"schema_version": 1, "format": FORMAT, "game_release": base.ids.release}
    files = {}
    for start, chunk in _chunks(quests, 200).items():
        files[f"quests_{start:05d}.json"] = dump_compact({**head, "quests": chunk}, "quests")
    for start, chunk in _chunks(achievements, 1000).items():
        files[f"achievements_{start:05d}.json"] = dump_compact({**head, "achievements": chunk},
                                                               "achievements")
    files["dungeons.json"] = dump_compact({**head, "dungeons": dungeons}, "dungeons")
    files["monsters.json"] = dump_compact(
        {**head, "groups": [{"from": s, "monsters": c} for s, c in _chunks(monsters, 100).items()]},
        "groups")
    files["_conflicts.json"] = dump_compact({**head, "groups": conflicts.grouped(rows)}, "groups")
    report = build_report(base, quests, achievements, dungeons, monsters, rows, deterministic)
    files["_report.json"] = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    return files


def run(args: argparse.Namespace) -> int:
    try:
        base = load(args.game_dir)
        chapters = manual_chapters(args.manual_dir)
    except (ids_game.GameDataError, OSError, ValueError) as error:
        print(f"input: {error}", file=sys.stderr)
        return 2
    files = outputs(base, args.guides_dir, chapters)
    report = json.loads(files["_report.json"])
    if args.write:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        for stale in sorted({p.name for p in args.output_dir.glob("*.json")} - set(files)):
            (args.output_dir / stale).unlink()
        for name, text in files.items():
            (args.output_dir / name).write_text(text, encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    return 0 if report["summary"]["all_deterministic"] else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--game-dir", type=Path, default=ids_game.DEFAULT_SOURCE)
    parser.add_argument("--guides-dir", type=Path, default=GUIDES)
    parser.add_argument("--manual-dir", type=Path, default=MANUAL)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--write", action="store_true", help="write the base files")
    return run(parser.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
