"""CLI: resolve the lot-1 Ganymède extracts against pinned Doduda game data.

``fetch`` downloads the pinned release files (github.com release assets) into
``--game-data``; ``resolve`` checks their sha256 against the pin and prints the
report; ``--write`` also writes one ``atlas.ganymede_resolution/v1`` file per
guide plus ``_resolution.json``. Lot-1 extracts are only read.
Exit codes: 0 done, 2 invalid usage, missing or mismatching game data.
"""
from __future__ import annotations

from typing import Any

import argparse
import json
import sys
from pathlib import Path

from tools.ganymede_ids import game_data
from tools.ganymede_ids.entities import MapIndex
from tools.ganymede_ids.quests import resolve_contexts
from tools.ganymede_ids.report import global_report
from tools.ganymede_ids.resolve import GuideResolver, dump_rows

ROOT = Path(__file__).resolve().parents[2]
GUIDES = ROOT / "data/encyclopedia/guides"
EXTRACTS = GUIDES / "ganymede_extracted"
OUTPUT = GUIDES / "ganymede_resolved"
PIN = OUTPUT / "_game_data.json"

TOOL_SPEC = {
    "schema_version": 1,
    "id": "ganymede_ids",
    "role": "Resolve Ganymède extract IDs (quests, NPC, maps, quantities, refs) against pinned game data",
    "capabilities": ["guide_data", "id_resolution", "resolution_report"],
    "modes": ["fetch", "resolve", "write"],
    "cost_hint": "moderate",
    "side_effects": "repo_mutation_explicit",
    "structured_output": True,
    "canonical": False,
    "recommended_tests": ["tests.test_ganymede_ids_resolve"],
    "target_scopes": ["data/encyclopedia/guides/ganymede_resolved/"],
}


def default_game_dir(pin: dict[str, Any]) -> Path:
    return ROOT / ".cache/doduda" / str(pin["release"])


def load_extracts(directory: Path) -> list[dict[str, Any]]:
    paths = sorted(directory.glob("[0-9]*.json"), key=lambda p: int(p.stem))
    if not paths:
        raise ValueError(f"no lot-1 extract in {directory}")
    return [json.loads(p.read_text(encoding="utf-8")) for p in paths]


def run(game: game_data.GameData, extracts: list[dict[str, Any]],
        crosswalk_ambiguous: list[int]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    decisions = resolve_contexts(game, extracts)
    resolver = GuideResolver(game, decisions, MapIndex(game))
    docs = [resolver.guide(extract) for extract in extracts]
    return docs, global_report(docs, extracts, decisions, crosswalk_ambiguous, game.release)


def _crosswalk_ambiguous(extracts_dir: Path) -> list[int]:
    path = extracts_dir / "_completeness.json"
    if not path.is_file():
        return []
    summary = json.loads(path.read_text(encoding="utf-8")).get("summary", {})
    return [g for g in summary.get("crosswalk_ambiguous_quests", []) if type(g) is int]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.ganymede_ids", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("fetch", "resolve"))
    parser.add_argument("--pin", type=Path, default=PIN)
    parser.add_argument("--game-data", type=Path, help="Doduda JSON folder (default .cache/doduda/<release>)")
    parser.add_argument("--extracts", type=Path, default=EXTRACTS)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    parser.add_argument("--write", action="store_true", help="write one file per guide and the report")
    parser.add_argument("--json", action="store_true", help="print the full report")
    args = parser.parse_args(argv)
    try:
        pin = game_data.load_pin(args.pin)
        directory = args.game_data or default_game_dir(pin)
        if args.command == "fetch":
            print(json.dumps({"release": pin["release"], "fetched": game_data.fetch(directory, pin)}))
            return 0
        game = game_data.load(directory, pin)
        docs, report = run(game, load_extracts(args.extracts), _crosswalk_ambiguous(args.extracts))
    except (OSError, ValueError) as exc:
        print(json.dumps({"schema_version": 1, "status": "ERROR", "error": str(exc)}), file=sys.stderr)
        return 2
    if args.write:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        for doc in docs:
            (args.output_dir / f"{doc['guide_id']}.json").write_text(dump_rows(doc, ("contradictions", "steps")), encoding="utf-8")
        (args.output_dir / "_resolution.json").write_text(dump_rows(report, ("guides",)), encoding="utf-8")
    shown = report if args.json else {"write": args.write, "summary": report["summary"]}
    print(json.dumps(shown, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
