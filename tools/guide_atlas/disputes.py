"""What the source and the game say differently, settled one line at a time with a written proof.

``disputes.json``: "guide.step.action.kind" -> ``class`` (``SURE`` or ``TRY``), ``proof`` (French,
one sentence), and the two values the proof was written from. The game wins; a line stays ``TRY``
when only the source says it and nothing in the game data confirms it. A disagreement without a
proof, or whose values have changed since, blocks its guide.
"""
from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from functools import cache
from pathlib import Path
from typing import Any

SURE, TRY = "sûre", "à tester"
TABLE = Path(__file__).with_name("disputes.json")


@cache
def table() -> dict[str, Any]:
    return json.loads(TABLE.read_text(encoding="utf-8"))


def key(entry: Mapping[str, Any]) -> str:
    """"ganymede_2236_s0014.1" and "coords_mismatch" -> "2236.14.1.coords"."""
    step, action = str(entry["at"]).rsplit(".", 1)
    _, guide, number = step.split("_")
    return f"{guide}.{int(number[1:])}.{action}.{str(entry['kind']).split('_')[0]}"


def doubt(entry: Mapping[str, Any]) -> str:
    """What the owner is told of a line that only a try in the game can settle."""
    settled = table().get(key(entry)) or {}
    return settled["proof"] if settled.get("class") == TRY else ""


def told(number: int, step: int) -> bool:
    """Whether the position of the step already has its written proof."""
    return any(row.startswith(f"{number}.{step}.") and row.endswith(".coords") for row in table())


def problems(resolved: Mapping[str, Any]) -> list[str]:
    """Disagreements of a guide without a written proof."""
    return [f"{key(entry)} : {why}" for entry in _open(resolved) if (why := _wrong(entry))]


def known(resolved: Mapping[str, Any]) -> set[str]:
    """The disagreements of a guide: a proof of anything else is out of date."""
    return {key(entry) for entry in _open(resolved)}


def _open(resolved: Mapping[str, Any]) -> Iterator[Mapping[str, Any]]:
    return (entry for entry in resolved["coverage"]["contradictions"] if entry.get("review"))


def _wrong(entry: Mapping[str, Any]) -> str:
    settled = table().get(key(entry))
    if settled is None or settled.get("class") not in (SURE, TRY) or not settled.get("proof"):
        return "désaccord entre la source et le jeu sans preuve écrite"
    if settled["game"] != entry["game"] or settled.get("guide") != entry.get("guide"):
        return "preuve écrite pour d'autres valeurs, à relire"
    return ""


__all__ = ["SURE", "TRY", "doubt", "key", "known", "problems", "table", "told"]
