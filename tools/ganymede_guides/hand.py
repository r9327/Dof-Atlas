"""Source sentences Atlas wrote by hand, because the reader does not understand their words.

``hand_written.json`` holds, for the fingerprint of a source sentence, the French
line Atlas wrote for it. The sentence itself is never stored. In the line:

- ``{#}`` is the next thing the sentence names by a game ID, ``{@}`` its next
  position, ``{s}`` its next dialogue answer;
- ``{npc:12}``, ``{item:3}``, ``{monster:4}``, ``{dungeon:5}``, ``{quest:6}``, ``{guide:7}`` and
  ``{text:8}`` (any game text) name what the source writes without an ID;
- a leading ``~`` marks an advice of the source: the owner writes it;
- a leading ``^`` says that the words read as a dialogue answer are not one;
- a leading ``?`` marks an information found nowhere;
- ``-`` alone says that the sentence asks and tells nothing.
"""
from __future__ import annotations

import hashlib
import json
import re
from functools import cache
from pathlib import Path

TABLE = Path(__file__).with_name("hand_written.json")


def key(text: str) -> str:
    """Fingerprint of a sentence: what it names by ID is left out, a line written once serves everywhere."""
    plain = re.sub(r"\s+", " ", re.sub(r"\x02\d+\x03", "@", text)).strip().casefold()
    return hashlib.sha256(plain.encode("utf-8")).hexdigest()[:12]


@cache
def table() -> dict[str, str]:
    return json.loads(TABLE.read_text(encoding="utf-8")) if TABLE.is_file() else {}
