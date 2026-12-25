"""Split one Ganymède step markup into ordered structural segments.

A segment is one checklist line (``<checkbox>``), the non-checklist body of a
quest block (``<div data-type="quest-block">``) or one free line outside both.
Entity tags (quest, item, monster, dungeon, guide) become ``Ref`` objects in
place; their displayed names are dropped. Remaining text stays in memory only
so the classifier can read quantities, coordinates and verbs. An embedded
picture (``<image>`` or ``<img>``) is only counted on the segment it sits in:
neither the picture nor its address is kept. Text the source highlights in
yellow (where it writes NPC names) is kept in memory as ``highlights`` so the
extractor can compare it with game NPC names; it is never written out.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from html.parser import HTMLParser

ENTITY_TAGS = ("quest", "item", "monster", "dungeon")
IMAGE_TAGS = ("image", "img")
HIGHLIGHT_STYLE = "color: rgb(255, 255, 0)"
_LINE_TAGS = {"br", "p", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6"}


@dataclass(frozen=True)
class Ref:
    kind: str  # quest | item | monster | dungeon | guide
    dofusdb_id: int | None = None
    ganymede_guide_id: int | None = None
    ganymede_step: int | None = None


@dataclass(frozen=True)
class _Block:
    status: str | None
    questid: int | None
    number: int
    title: str = ""


@dataclass
class Segment:
    kind: str  # checkbox | block_body | free
    block_status: str | None = None
    ganymede_quest_id: int | None = None
    block_number: int | None = None
    pieces: list[str | Ref] = field(default_factory=list)
    images: int = 0
    highlights: list[str] = field(default_factory=list)  # transient, never written
    quest_title: str = ""  # transient, never written

    @property
    def refs(self) -> list[Ref]:
        return [p for p in self.pieces if isinstance(p, Ref)]

    @property
    def text(self) -> str:
        return "".join(p if isinstance(p, str) else " " for p in self.pieces)

    def is_empty(self) -> bool:
        return not self.refs and not self.text.strip() and not self.images


def _positive_int(value: str | None) -> int | None:
    if value is None or not value.strip().isdigit():
        return None
    number = int(value.strip())
    return number if number > 0 else None


class _StepParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.segments: list[Segment] = []
        self.current: Segment | None = None
        self.block: _Block | None = None
        self.blocks_seen = 0
        self.div_stack: list[bool] = []  # True = quest block
        self.entity_depth = 0
        self.unknown_refs = 0
        self.span_stack: list[bool] = []  # True = highlighted span
        self.highlight: list[str] = []

    # segment lifecycle ------------------------------------------------------
    def _flush(self) -> None:
        if self.current is not None and not self.current.is_empty():
            self.segments.append(self.current)
        self.current = None

    def _open(self, kind: str) -> Segment:
        block = self.block
        self.current = Segment(kind=kind, block_status=block.status if block else None,
                               ganymede_quest_id=block.questid if block else None,
                               block_number=block.number if block else None, quest_title=block.title if block else "")
        return self.current

    def _target(self) -> Segment:
        if self.current is None:
            return self._open("block_body" if self.block else "free")
        return self.current

    # parser events ------------------------------------------------------------
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: (v or "") for k, v in attrs}
        if tag == "div":
            is_block = a.get("data-type") == "quest-block"
            self.div_stack.append(is_block)
            if is_block:
                self._flush()
                self.blocks_seen += 1
                status = a.get("status", "").strip() or None
                self.block = _Block(status, _positive_int(a.get("questid")), self.blocks_seen, a.get("questname", ""))
            elif self.current is not None and self.current.kind == "free":
                self._flush()
        elif tag == "checkbox":
            self._flush()
            self._open("checkbox")
        elif tag in ENTITY_TAGS or tag == "guide":
            self.entity_depth += 1
            ref = self._ref(tag, a)
            if ref is None:
                self.unknown_refs += 1
            else:
                self._target().pieces.append(ref)
        elif tag in IMAGE_TAGS:
            self._image()
        elif tag == "span":
            highlighted = a.get("style", "").strip().rstrip(";").strip() == HIGHLIGHT_STYLE
            if highlighted and not any(self.span_stack):
                self.highlight = []
            self.span_stack.append(highlighted)
        elif tag in _LINE_TAGS:
            self._line_break()

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in IMAGE_TAGS:
            self._image()
        elif tag in ENTITY_TAGS or tag == "guide":
            self.handle_starttag(tag, attrs)
            self.entity_depth -= 1
        elif tag in _LINE_TAGS:
            self._line_break()

    def handle_endtag(self, tag: str) -> None:
        if tag == "div" and self.div_stack:
            if self.div_stack.pop():
                self._flush()
                self.block = None
            elif self.current is not None and self.current.kind == "free":
                self._flush()
        elif tag == "checkbox":
            if self.current is not None and self.current.kind == "checkbox":
                self._flush()
        elif tag in ENTITY_TAGS or tag == "guide":
            self.entity_depth = max(0, self.entity_depth - 1)
        elif tag == "span" and self.span_stack:
            if self.span_stack.pop() and not any(self.span_stack):
                text = "".join(self.highlight).strip()
                if text and self.current is not None:
                    self.current.highlights.append(text)
                self.highlight = []
        elif tag in _LINE_TAGS:
            self._line_break()

    def handle_data(self, data: str) -> None:
        if self.entity_depth or not data:
            return  # displayed entity names are never kept
        self._target().pieces.append(data)
        if any(self.span_stack):
            self.highlight.append(data)

    def _image(self) -> None:
        """Count a picture on the open segment, or on its own line segment."""
        if self.current is not None:
            self.current.images += 1
            return
        self._open("block_body" if self.block else "free").images += 1
        if self.block is None:
            self._flush()  # a picture alone on its line is its own segment

    def _line_break(self) -> None:
        if self.current is None:
            return
        if self.current.kind == "free":
            self._flush()
        else:
            self.current.pieces.append("\n")

    @staticmethod
    def _ref(tag: str, a: dict[str, str]) -> Ref | None:
        if tag == "guide":
            gid = _positive_int(a.get("id"))
            return None if gid is None else Ref("guide", ganymede_guide_id=gid,
                                                 ganymede_step=_positive_int(a.get("step")))
        ident = _positive_int(a.get("dofusdb") or a.get("dofusdbid") or a.get("data-id"))
        return None if ident is None else Ref(tag, dofusdb_id=ident)


@dataclass(frozen=True)
class ParsedStep:
    segments: tuple[Segment, ...]
    unreadable_refs: int


def split_step(markup: str) -> ParsedStep:
    parser = _StepParser()
    parser.feed(markup)
    parser.close()
    parser._flush()
    return ParsedStep(tuple(parser.segments), parser.unknown_refs)
