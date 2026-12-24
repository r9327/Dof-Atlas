"""Quest and Success references that a game criterion makes mandatory."""
from __future__ import annotations

import re
from functools import lru_cache

# --------------------------- boolean criterion parser ---------------------------

_QF_EQ_RE = re.compile(r"\bQf\s*(?:==|=)\s*(\d+)\b", re.IGNORECASE)
_SUCCESS_EQ_RE = re.compile(r"\b(?:Sc|OA)\s*(?:==|=)\s*(\d+)\b", re.IGNORECASE)


def mandatory_references(criterion: str) -> tuple[set[int], set[int]]:
    """Return fresh mutable copies of the mandatory Qf/Sc/OA references.

    A bounded cache stores only frozen parse results. Callers can mutate their
    returned sets without contaminating the next Guide or test.
    """
    quests, achievements = _cached_mandatory_references(str(criterion or ""))
    return set(quests), set(achievements)


@lru_cache(maxsize=8192)
def _cached_mandatory_references(criterion: str) -> tuple[frozenset[int], frozenset[int]]:
    """Return references that are mandatory in every valid branch.

    AND => union; OR => intersection. This is intentionally stricter than a
    blind regex walk and prevents the previous patch from importing both sides
    of optional quest alternatives.
    """

    text = str(criterion or "").replace("&&", "&").replace("||", "|").strip()
    if not text:
        return frozenset(), frozenset()

    def strip_outer(value: str) -> str:
        value = value.strip()
        changed = True
        while changed and value.startswith("(") and value.endswith(")"):
            depth = 0
            changed = False
            for index, char in enumerate(value):
                if char == "(":
                    depth += 1
                elif char == ")":
                    depth -= 1
                    if depth == 0 and index != len(value) - 1:
                        return value
            if depth == 0:
                value = value[1:-1].strip()
                changed = True
        return value

    def split_top(value: str, separator: str) -> list[str]:
        parts: list[str] = []
        depth = 0
        start = 0
        for index, char in enumerate(value):
            if char == "(":
                depth += 1
            elif char == ")":
                depth = max(0, depth - 1)
            elif char == separator and depth == 0:
                parts.append(value[start:index])
                start = index + 1
        if parts:
            parts.append(value[start:])
        return [part.strip() for part in parts if part.strip()]

    def parse(value: str) -> tuple[set[int], set[int]]:
        value = strip_outer(value)
        or_parts = split_top(value, "|")
        if or_parts:
            branches = [parse(part) for part in or_parts]
            q_common = set(branches[0][0])
            s_common = set(branches[0][1])
            for qrefs, srefs in branches[1:]:
                q_common.intersection_update(qrefs)
                s_common.intersection_update(srefs)
            return q_common, s_common

        and_parts = split_top(value, "&")
        if and_parts:
            qrefs: set[int] = set()
            srefs: set[int] = set()
            for part in and_parts:
                qchild, schild = parse(part)
                qrefs.update(qchild)
                srefs.update(schild)
            return qrefs, srefs

        # A negated atom is never a mandatory completion requirement.
        if re.search(r"(^|[\s(])!\s*(?:Qf|Sc|OA)\b", value, re.IGNORECASE):
            return set(), set()
        return (
            {int(match.group(1)) for match in _QF_EQ_RE.finditer(value)},
            {int(match.group(1)) for match in _SUCCESS_EQ_RE.finditer(value)},
        )

    quests, achievements = parse(text)
    return frozenset(quests), frozenset(achievements)
