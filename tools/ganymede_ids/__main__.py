"""CLI: resolve the extracted Ganymede guides against the pinned game data.

Reads ``ganymede_extracted/`` and the pinned Doduda files (download them with
``python -m scripts.windows.quest_assets --download`` and
``python -m scripts.windows.craft_seed --download``). Read-only by default:
prints the summary. ``--write`` writes one ``atlas.ganymede_resolved/v1`` file
per guide plus the worlds, map candidates, entity facts and the report.
Exit codes: 0 done, 1 non-deterministic result, 2 missing or unverified input.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from tools.ganymede_ids import game as game_data
from tools.ganymede_ids.guide import build_resolved, used_facts
from tools.ganymede_ids.report import global_report
from tools.ganymede_ids.worlds import learn_worlds

TOOL_SPEC = {
    "schema_version": 1,
    "id": "ganymede_ids",
    "role": "Resolve extracted Ganymede guide IDs against pinned game data, with a report",
    "capabilities": ["id_resolution", "guide_data", "resolution_report"],
    "modes": ["report", "write"],
    "cost_hint": "cheap",
    "side_effects": "repo_mutation_explicit",
    "structured_output": True,
    "canonical": False,
    "recommended_tests": ["tests.test_ganymede_ids"],
    "target_scopes": ["data/encyclopedia/guides/ganymede_resolved/"],
}

GUIDES = game_data.ROOT / "data/encyclopedia/guides"
DEFAULT_INPUT = GUIDES / "ganymede_extracted"
DEFAULT_OUTPUT = GUIDES / "ganymede_resolved"


def dump_compact(data: dict[str, Any], list_key: str) -> str:
    """Stable JSON: one line per header key, then one line per ``list_key`` entry."""
    line = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":"))  # noqa: E731
    head = [f"  {line(k)}: {line(v)}" for k, v in data.items() if k != list_key]
    rows = ",\n    ".join(line(row) for row in data[list_key])
    body = f"[\n    {rows}\n  ]" if data[list_key] else "[]"
    return "{\n" + ",\n".join([*head, f"  {line(list_key)}: {body}"]) + "\n}\n"


def load_extracted(directory: Path) -> list[dict[str, Any]]:
    paths = sorted((p for p in directory.glob("*.json") if not p.name.startswith("_")),
                   key=lambda p: int(p.stem))
    return [json.loads(p.read_text(encoding="utf-8")) for p in paths]


def resolve_all(extracted: list[dict[str, Any]], game: game_data.GameData):
    worlds = learn_worlds(extracted, game)
    resolved = [build_resolved(doc, game, worlds) for doc in extracted]
    coords, entities = used_facts(resolved, game, worlds)
    return worlds, resolved, coords, entities


def _coord_groups(coords: dict[str, list[int]]) -> list[dict[str, Any]]:
    """One line per world and band of ten x values keeps the file compact."""
    groups: dict[tuple[str, int], dict[str, list[int]]] = {}
    for key, maps in coords.items():
        world, _, xy = key.rpartition(":")
        groups.setdefault((world, int(xy.split(",")[0]) // 10 * 10), {})[key] = maps
    return [{"world": w, "x_from": x, "keys": keys} for (w, x), keys in sorted(groups.items())]


def _entity_groups(entities: dict[str, Any]) -> list[dict[str, Any]]:
    """One line per entity kind and hundred IDs."""
    groups: dict[tuple[str, int], dict[str, Any]] = {}
    for kind, rows in entities.items():
        for ident, facts in rows.items():
            groups.setdefault((kind, int(ident) // 100 * 100), {})[ident] = facts
    return [{"kind": k, "from": start, "facts": facts}
            for (k, start), facts in sorted(groups.items())]


def outputs(extracted: list[dict[str, Any]], game: game_data.GameData) -> dict[str, str]:
    """Every output file's text, built twice to check determinism."""
    first, second = resolve_all(extracted, game), resolve_all(extracted, game)
    deterministic = first == second
    worlds, resolved, coords, entities = first
    report = global_report(resolved, worlds, entities, game, deterministic)
    files = {f"{d['source']['guide_id']}.json": dump_compact(d, "steps") for d in resolved}
    head = {"schema_version": 1, "game_release": game.release}
    files["_worlds.json"] = dump_compact(
        {**head, "rule": "keys observed where a quest start map has the step's exact "
                         "coordinates; several keys keep the world ambiguous",
         "worlds": [{"world": w, **r} for w, r in worlds.items()]}, "worlds")
    files["_map_candidates.json"] = dump_compact(
        {**head, "rule": "every game map at exactly these coordinates under the world's keys",
         "groups": _coord_groups(coords)}, "groups")
    files["_entities.json"] = dump_compact(
        {**head, "groups": _entity_groups(entities)}, "groups")
    files["_contradictions.json"] = dump_compact(
        {**head, "contradictions": report.pop("contradictions")}, "contradictions")
    files["_resolution_report.json"] = dump_compact(report, "guides")
    return files


def run(args: argparse.Namespace) -> int:
    try:
        game = game_data.load(args.game_dir)
    except (game_data.GameDataError, OSError, ValueError) as error:
        print(f"game data: {error}", file=sys.stderr)
        return 2
    extracted = load_extracted(args.input_dir)
    if not extracted:
        print(f"no extracted guide in {args.input_dir}", file=sys.stderr)
        return 2
    files = outputs(extracted, game)
    report = json.loads(files["_resolution_report.json"])
    if args.write:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        stale = {p.name for p in args.output_dir.glob("*.json")} - set(files)
        for name in sorted(stale):
            (args.output_dir / name).unlink()
        for name, text in files.items():
            (args.output_dir / name).write_text(text, encoding="utf-8")
    summary = {k: report[k] for k in ("game_release", "summary", "gaps")}
    print(json.dumps(summary if args.json else summary["summary"], ensure_ascii=False, indent=2))
    return 0 if report["summary"]["all_deterministic"] else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--game-dir", type=Path, default=game_data.DEFAULT_SOURCE)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--write", action="store_true", help="write the resolved files")
    parser.add_argument("--json", action="store_true", help="print summary and gaps as JSON")
    return run(parser.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
