"""The 95 guides before their last look (``brief``): the ones compared with their source, gesture by gesture.

The shipped guides are the same said with fewer words; ``brief_check`` proves it and
``test_guide_atlas_brief`` tests both.
"""
from __future__ import annotations

import copy
import json
from functools import cache
from typing import Any

from tools.guide_atlas import catalog
from tools.guide_atlas.build import build_guide
from tools.guide_atlas.facts import GUIDES, Facts, load


def _json(name: str) -> Any:
    return json.loads((GUIDES / name).read_text(encoding="utf-8"))


@cache
def facts() -> Facts:
    return load()


@cache
def _listed() -> dict[int, dict[str, Any]]:
    return {row["ganymede_guide_id"]: row for row in _json("ganymede_main_index.json")["guides"]}


@cache
def _built(number: int) -> dict[str, Any]:
    return build_guide(_json(f"ganymede_extracted/{number}.json"), _json(f"ganymede_resolved/{number}.json"), _listed()[number], facts())


def whole(number: int) -> dict[str, Any]:
    """A copy: a test may change it."""
    return copy.deepcopy(_built(number))


def all_whole() -> dict[int, dict[str, Any]]:
    """The 95, shared: read only."""
    return {number: _built(number) for number in catalog.GUIDES}
