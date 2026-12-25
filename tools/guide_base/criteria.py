"""Game criteria -> typed prerequisites, in disjunctive normal form.

The app's ``guide_criterion_scope`` parser is kept for the app: it reads only
``=, !=, <, >, <=, >=`` with one value, so ``Qa!216`` and ``PJ>26,79`` lose
their atom. This parser keeps every atom. A code is typed only where the
repository already names it and every value seen in the pinned data is an ID
of the matching game table; any other code stays ``unmapped`` with its code
and raw value. Nothing is interpreted beyond that.
"""
from __future__ import annotations

import re
from typing import Any

ATOM = re.compile(r"^\s*([A-Za-z]{1,3})\s*(!=|>=|<=|=|!|>|<|~)\s*([-\w,]*)\s*$")
MAX_BRANCHES = 256
OPS = {"!": "!=", "~": "~"}

# case-sensitive code -> (kind, field holding the referenced ID or value)
KINDS = {
    "PL": ("level", "value"),
    "Qf": ("quest_done", "id"),
    "Qa": ("quest_active", "id"),
    "Qc": ("quest_state", "id"),
    "Qo": ("quest_objective", "id"),
    "PO": ("item", "id"),
    "OA": ("achievement", "id"),
    "Pm": ("map", "id"),
    "Ps": ("alignment", "value"),
    "Pa": ("alignment", "value"),
    "PJ": ("job", "value"),
}
COUNTED = {"QF": "quest_done", "PO": "item"}


class CriterionError(ValueError):
    """Unbalanced parentheses or an atom this grammar cannot read."""


def _strip(text: str) -> str:
    text = text.strip()
    while text.startswith("(") and text.endswith(")") and _closes_at_end(text):
        text = text[1:-1].strip()
    return text


def _closes_at_end(text: str) -> bool:
    depth = 0
    for i, char in enumerate(text):
        depth += (char == "(") - (char == ")")
        if depth == 0 and i < len(text) - 1:
            return False
    return depth == 0


def _split(text: str, sep: str) -> list[str]:
    parts, depth, start = [], 0, 0
    for i, char in enumerate(text):
        depth += (char == "(") - (char == ")")
        if depth < 0:
            raise CriterionError("unbalanced parentheses")
        if char == sep and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    if depth:
        raise CriterionError("unbalanced parentheses")
    return [*parts, text[start:]]


def atom(text: str) -> dict[str, Any]:
    match = ATOM.match(text)
    if not match:
        raise CriterionError("unreadable atom")
    code, op, raw = match.group(1), OPS.get(match.group(2), match.group(2)), match.group(3)
    kind, field = KINDS.get(code, (None, None))
    counted = re.fullmatch(r"(\d+),0", raw) if op == ">" else None
    if counted and code in COUNTED:  # "QF>333,0": done more than zero times; "PO>17965,0": more than none in the bag
        return {"kind": COUNTED[code], "op": "=", "id": int(counted.group(1))}
    if kind is None or not re.fullmatch(r"-?\d+", raw) and field == "id":
        return {"kind": "unmapped", "code": code, "op": op, "value": raw}
    row: dict[str, Any] = {"kind": kind, "op": op}
    if kind in ("alignment", "job"):
        row["code"] = code
    if field == "id":
        row["id"] = int(raw)
    else:
        row["value"] = int(raw) if re.fullmatch(r"-?\d+", raw) else raw
    return row


def _key(branch: list[dict[str, Any]]) -> tuple:
    return tuple(sorted(tuple(sorted((k, str(v)) for k, v in a.items())) for a in branch))


def _walk(text: str) -> list[list[dict[str, Any]]]:
    text = _strip(text)
    alternatives = [p for p in _split(text, "|") if p.strip()]
    if len(alternatives) > 1:
        return [b for part in alternatives for b in _walk(part)]
    product: list[list[dict[str, Any]]] = [[]]
    conjuncts = [p for p in _split(text, "&") if p.strip()]
    if len(conjuncts) == 1 and _strip(conjuncts[0]) == text:
        return [[atom(text)]] if text else [[]]
    for part in conjuncts:
        product = [left + right for left in product for right in _walk(part)]
        if len(product) > MAX_BRANCHES:
            raise CriterionError("too many branches")
    return product


def requires(expression: str) -> dict[str, Any]:
    """``{"any_of": [[atom, ...], ...]}``; an empty criterion is ``[[]]``.

    An expression this grammar cannot read is kept whole as one ``unknown``
    branch with its reason, never partially.
    """
    text = (expression or "").replace("&&", "&").replace("||", "|").strip()
    if not text:
        return {"any_of": [[]]}
    try:
        branches = _walk(text)
    except CriterionError as error:
        return {"status": "unknown", "reason": str(error).replace(" ", "_"), "raw": text}
    seen, unique = set(), []
    for branch in branches:
        if _key(branch) not in seen:
            seen.add(_key(branch))
            unique.append(branch)
    return {"any_of": unique}


def mandatory(req: dict[str, Any], kind: str) -> set[int]:
    """IDs of ``kind`` (with ``=``) present in every alternative."""
    branches = req.get("any_of")
    if not branches:
        return set()
    sets = [{a["id"] for a in b if a["kind"] == kind and a["op"] == "=" and "id" in a}
            for b in branches]
    return set.intersection(*sets) if sets else set()


def referenced(req: dict[str, Any], kind: str) -> set[int]:
    """IDs of ``kind`` (with ``=``) in any alternative."""
    return {a["id"] for b in req.get("any_of", []) for a in b
            if a["kind"] == kind and a["op"] == "=" and "id" in a}
