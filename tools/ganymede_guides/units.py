"""Cut one source segment into units: one sentence or one line, told apart from advice.

Half of the source separates its lines with breaks, the other half glues them
("...door.Talk to X.Tip:- Bring one.Then go"). Both give the same units here.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from tools.ganymede_guides.segments import Ref, Segment

# A break without any space starts a new paragraph; with one, only a new sentence.
_TITLES = r"(?<!\bMr)(?<!\bDr)(?<!\bSt)(?<!\bMrs)(?<!\bvs)(?<!\bex)(?<!\b[A-Z])"
_GLUED = re.compile(
    rf"(?<=[!?;:]){_TITLES}(?=[A-Z•]|-\s)|(?<=[^.\s]\.){_TITLES}(?!(?<=\d\.)\d+ ?%)(?=[A-Z\-•\[\d])|(?<=\.\.\.)(?=[A-Z]|-\s)"
    r"|(?<=[a-z0-9)\]\x03])(?=[A-Z][a-z])|(?<=[a-z)\]\x03])(?=\d{1,2} (?:maps?|times?)\b)|(?<=[a-z.])(?=\[\d|\[-)|(?<=[a-z ]:)(?=\d+x?\s)|(?<=[a-z])(?=A [A-Z][a-z])")
_SENTENCE = re.compile(rf"(?<=[^.\s][.!?]){_TITLES} +(?=[A-Z\[\x02(\d-])")
_ADVICE = re.compile(r"^\W*(?:(?:fight|combat|general|additional|small|boss|dungeon)\s+)?(?:tips?|hints?|advice|warning|notes?|reminder|careful|attention"
                     r"|(?:fight|combat|general)\s+(?:principles?|progression))\b(?:\s+for [^:]{3,40})?\s*(?:[:!]|$)", re.I)
_BULLET = re.compile(r"^\s*[-•]\s*(?!\d)")


@dataclass(frozen=True)
class Unit:
    text: str  # references stay as \x02rank\x03
    advice: bool


def linear(segment: Segment) -> str:
    """The segment as one text; each reference becomes its rank."""
    chunks: list[str] = []
    refs = 0
    for piece in segment.pieces:
        if isinstance(piece, Ref):
            chunks.append(f"\x02{refs}\x03")
            refs += 1
        else:
            chunks.append(piece)
    text = unicodedata.normalize("NFKC", "".join(chunks)).replace("’", "'").replace("…", "...")
    return re.sub(r"[ \t\r\f\v\xa0]+", " ", text)


def _outside(pattern: re.Pattern[str], text: str, kept: list[tuple[int, int]]) -> list[tuple[int, int]]:
    return [match.span() for match in pattern.finditer(text)
            if not any(start < match.end() and match.start() < stop for start, stop in kept)]


def _cut(text: str, spans: list[tuple[int, int]]) -> list[tuple[int, str]]:
    out, start = [], 0
    for left, right in spans:
        out.append((start, text[start:left]))
        start = right
    return [*out, (start, text[start:])]


def split(text: str, kept: list[tuple[int, int]] | None = None, advice: bool = False) -> list[Unit]:
    """``kept``: spans never cut (quoted answers, names). ``advice``: the segment follows a "Tips:" line."""
    kept = kept or []
    breaks = sorted({*_outside(re.compile(r"\s*\n\s*"), text, kept), *_outside(_GLUED, text, kept)})
    units: list[Unit] = []
    following = advice
    for offset, paragraph in _cut(text, breaks):
        if not paragraph.strip():
            continue
        header = _ADVICE.match(paragraph)
        told = bool(header) or following or bool(_BULLET.match(paragraph)) and len(paragraph.split()) > 3
        shifted = [(start - offset, stop - offset) for start, stop in kept]
        for _, sentence in _cut(paragraph, _outside(_SENTENCE, paragraph, shifted)):
            told = told or bool(_ADVICE.match(sentence))  # "Talk to X. Tip: bring one."
            if sentence.strip():
                units.append(Unit(sentence.strip(), told))
        rest = paragraph[header.end():].strip() if header else ""
        following = bool(header) and not rest
    return units
