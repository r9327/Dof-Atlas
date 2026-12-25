"""« Étape 33 » said in a guide: which step of which guide it is. Never guessed.

The step belongs to the guide its sentence attaches it to (« l'étape 6 du guide « X » », « le guide « X »
jusqu'à l'étape 6 »), else to the guide being read. When another guide is named and nothing says which of the
two is meant, there is no link.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import NamedTuple
from urllib.parse import quote, unquote


class StepLink(NamedTuple):
    start: int
    end: int
    guide: str
    step: int  # 0: the guide itself


class _Said(NamedTuple):
    start: int
    end: int
    numbers: tuple[tuple[int, int, int], ...] = ()  # start, end, step
    guide: str = ""


_GUIDE = re.compile(r"\bguides? « ([^«»]+) »(?: et « ([^«»]+) »)?")
_AFTER_NUMBER = r"(?=$|[,.;:)]|\s(?:du|de|des|dans|et|ou|à|puis|avec|pour|avant|au|sans|commence|demande)\b| $)"
_STEPS = re.compile(rf"\bétapes? (\d+)((?:(?:, | et | ou | à )\d+{_AFTER_NUMBER})*)", re.I)
_OF_GUIDE = re.compile(r"\s(?:du|de|dans le|dans les|des) $")
_THIS_ONE = re.compile(r"^ (?:de|dans) ce guide\b")
_THESE = re.compile(r"^ (?:de|des|dans) (?:ces|les|leurs?)? ?(?:\d+ |deux )?(?:autres )?guides\b")
_SAME_SPAN = re.compile(r"^ (?:à|et|ou) (?:de |à )?(?:l'|les |la )?$")
# Between a guide, or a step of it, and the step that belongs to it.
_JOINED = re.compile(
    r"^[\s,(:)]*(?:est (?:fait|terminé|suivi) |d'abord |y être arrivé |seulement |sans aller )?"
    r"(?:jusqu'à |à partir de |depuis |dès |de |à |et |son )?(?:l'|les |des |la )?$")
_FOLLOWED = re.compile(r"\b(?:commencer|continuer|terminer|reprendre|suivre|avancer|combats?|dans) (?:et \w+ |aussi )*(?:du |le |les )?guides? «|\bguide «[^»]*» (?:jusqu|: )", re.I)
_LEADS = 10  # steps
_OWN_ANYWAY = re.compile(r"^(?:Si |En venant |Avec |Ressources, avec )")


def step_links(line: str, own: str, guides: Mapping[str, tuple[str, int]], own_steps: int, *, other_above: bool = False) -> list[StepLink]:
    """The links of one line. ``guides``: title -> (guide, number of steps); ``other_above``: the step already names one."""
    named = [_Said(match.start(group) - 2, match.end(group) + 2, guide=match[group]) for match in _GUIDE.finditer(line) for group in (1, 2) if match[group]]
    steps = [_numbers(match) for match in _STEPS.finditer(line)]
    size = {guide: count for guide, count in guides.values()} | {own: own_steps}
    found = [StepLink(said.start, said.end, guides[said.guide][0], 0) for said in named if said.guide in guides and guides[said.guide][0] != own]
    for said, guide in zip(steps, _guides_of(line, steps, named, own, guides, other_above), strict=True):
        numbers = said.numbers if len(said.numbers) > 1 else ((said.start, said.end, said.numbers[0][2]),)
        found += [StepLink(start, end, guide, step) for start, end, step in numbers if guide and 0 < step <= size[guide]]
    return sorted(found)


def names_another(line: str, own: str, guides: Mapping[str, tuple[str, int]]) -> bool:
    """The line sends the player to another guide: the steps said below may be those of that guide."""
    return bool(_FOLLOWED.search(line)) and any(guides.get(match[1], ("?", 0))[0] != own for match in _GUIDE.finditer(line))


def _numbers(match: re.Match[str]) -> _Said:
    rows = [(match.start(1), match.end(1), int(match[1]))]
    rows += [(match.start(2) + more.start(), match.start(2) + more.end(), int(more[0])) for more in re.finditer(r"\d+", match[2])]
    return _Said(match.start(), match.end(), tuple(rows))


def _guides_of(line: str, steps: list[_Said], named: list[_Said], own: str, guides: Mapping[str, tuple[str, int]], other_above: bool) -> list[str]:
    out: list[str] = []
    for said in steps:
        out.append(_guide_of(line, said, list(zip(steps, out, strict=False)), named, own, guides, other_above))
    for index in range(len(steps) - 2, -1, -1):  # "de l'étape 3 à l'étape 6 du guide « X »"
        if _SAME_SPAN.match(line[steps[index].end:steps[index + 1].start]):
            out[index] = out[index + 1] if _attached_after(line, steps[index + 1], named, guides) else out[index]
    return out


def _attached_after(line: str, said: _Said, named: list[_Said], guides: Mapping[str, tuple[str, int]]) -> str:
    after = next((guide for guide in named if guide.start >= said.end), None)
    between = line[said.end:after.start] if after else ""
    return guides.get(after.guide, ("", 0))[0] if after and _OF_GUIDE.search(re.sub(r"guides? $", "", between)) and len(between) < 20 else ""


def _guide_of(line: str, said: _Said, before: list[tuple[_Said, str]], named: list[_Said], own: str,
              guides: Mapping[str, tuple[str, int]], other_above: bool) -> str:
    rest = line[said.end:]
    others = other_above or bool(named)
    if _THESE.match(rest):
        return ""
    if _THIS_ONE.match(rest):
        return "" if others else own
    attached = _attached_after(line, said, named, guides)
    if attached:
        return attached
    earlier = [guide for guide in named if guide.end <= said.start]
    if earlier:
        last_step = next(((step, guide) for step, guide in reversed(before) if step.start >= earlier[-1].end), None)
        end, guide = (last_step[0].end, last_step[1]) if last_step else (earlier[-1].end, guides.get(earlier[-1].guide, ("", 0))[0])
        if _JOINED.match(line[end:said.start]) or line[:said.start].endswith(" son "):
            return guide
        return own if _OWN_ANYWAY.match(line) and not other_above else ""
    return "" if other_above else own


class GuideSteps:
    """What the lines of one guide need: its own steps, and the other guides by their title."""

    def __init__(self, own: str, own_steps: int, guides: Mapping[str, tuple[str, int]], lines: Iterable[Iterable[str]] = ()) -> None:
        self.own, self.own_steps, self.guides = own, own_steps, guides
        # A guide that mostly says which others to follow: a bare "étape 12" there may be a step of any of them.
        self.leads = sum(any(names_another(line, own, guides) for line in step) for step in lines) >= _LEADS

    def of(self, line: str, *, other_above: bool) -> list[StepLink]:
        return step_links(line, self.own, self.guides, self.own_steps, other_above=other_above or self.leads)

    def names_another(self, line: str) -> bool:
        return names_another(line, self.own, self.guides)


def step_href(guide: str, step: int) -> str:
    return f"guide-step:{quote(guide, safe='')}:{step}"


def step_of_href(href: str) -> tuple[str, int] | None:
    match = re.fullmatch(r"guide-step:([^:]+):(\d{1,5})", href)
    return (unquote(match[1]), int(match[2])) if match else None


__all__ = ["GuideSteps", "StepLink", "names_another", "step_href", "step_links", "step_of_href"]
