"""The same thing told by several guides: it must be told the same way.

Two guides often go through the same quest. Their sources were written apart: when one
says solo and the other group, names the opponent the other leaves unknown, or starts a
quest elsewhere, one of them is wrong. Read on the lines the owner sees; a difference is
settled in ``settled.json`` with its proof, or blocks.
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from tools.guide_atlas.opponents import UNKNOWN, UNKNOWN_BOTH

_SAID = re.compile(r"« ([^»]+) »")
_FIGHT = re.compile(r"\blancer (?:le|un) combat\b")
_START = re.compile(r"pour commencer(?: la quête)? $")
Told = dict[tuple[Any, ...], dict[str, tuple[str, frozenset[Any]]]]


class Shared:
    """What each guide says of the fights and of the quest starts it may have in common with another."""

    def __init__(self) -> None:
        self._modes: Told = defaultdict(dict)
        self._foes: Told = defaultdict(dict)
        self._starts: Told = defaultdict(dict)

    def add(self, guide: dict[str, Any]) -> None:
        for step in guide["steps"]:
            where = f"{guide['id']}, étape {step['n']}"
            for runs in (row["t"] for row in step["lines"]):
                npcs = [run[0] for run in runs if len(run) == 3 and run[1] == "npc"]  # one name may have several IDs
                text = "".join(run[0] for run in runs)
                if len(npcs) != 1:
                    continue
                if _FIGHT.search(text) and (said := tuple(_SAID.findall(text))):
                    self._fight((npcs[0], *said), where, text, runs)
                for before, run in zip(runs, runs[1:], strict=False):
                    if len(run) == 3 and run[1] == "quest" and _START.search(before[0]):
                        self._starts[run[2],].setdefault(where, (runs[0][0], frozenset(npcs)))

    def _fight(self, key: tuple[Any, ...], where: str, text: str, runs: list[list[Any]]) -> None:
        mode = "solo" if "en solo" in text else "groupe" if "de groupe" in text else ""
        foes = frozenset(run[0] for run in runs if len(run) == 3 and run[1] in ("monster", "boss"))
        if mode or UNKNOWN_BOTH in text:
            self._modes[key][where] = text, frozenset({mode})
        if foes or UNKNOWN in text or UNKNOWN_BOTH in text:
            self._foes[key][where] = text, foes

    def problems(self) -> list[str]:
        return [f"{what} : {' ; '.join(sorted(told))}"
                for what, table in (("même combat, solo ou groupe selon le guide", self._modes), ("même combat, adversaire différent", self._foes),
                                    ("même quête, commencée avec un autre PNJ", self._starts))
                for told in table.values() if len({value for _, value in told.values()}) > 1]


__all__ = ["Shared"]
