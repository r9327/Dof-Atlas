"""What the first steps ask to have done already, for the header: nothing they say is missing there."""
from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

FIRST = 2  # steps that present the guide
_ALONE = re.compile(r"(?:Il faut (?:aussi )?(?:avoir |l'accès )|Obligatoire : avoir terminé|Avant la partie \d.*: terminer|Avoir terminé|Avoir accès|Celle-ci demande la quête"
                    r"|Terminer la quête .*guide «|Le guide « [^»]* » jusqu'à)")
_LIST = re.compile(r"(?:Il faut (?:aussi )?avoir terminé\b.*|Quêtes à avoir terminées\b.*|Pour commencer, il faut|Obligatoire avant de commencer|Avant de commencer.*) :$")
_CHOICE = re.compile(r"\b(?:facultatif|optionnel|si vous voulez)\b", re.I)
_NEED = re.compile(r"guide «|succès «|\bmétiers?\b|\bniveau \d|\bquête\b|accès\b")


def asked(steps: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    """Lines of the first steps that name what must be done before, whatever their wording."""
    for step in steps[:FIRST]:
        listing = False
        for line in step["lines"]:
            if line.get("r"):
                continue
            said = "".join(run[0] for run in line["t"])
            if said.endswith(":"):
                listing = bool(_LIST.match(said)) and not _CHOICE.search(said)
                continue
            named = any(len(run) == 3 and run[1] == "quest" for run in line["t"]) or bool(_NEED.search(said))
            listing = listing and named
            if named and not _CHOICE.search(said) and (listing or _ALONE.match(said)):
                yield {"step": step["n"], "t": [run[:1] if run[1:2] == ["position"] else run for run in line["t"]]}


_LEVEL = re.compile(r"Niveau (?:conseillé|\d+\b.*\b(?:conseillé|commencer|minimum|terminer))\b|Commencer au niveau")
_LONG = 90


def levels(steps: list[dict[str, Any]], needs: dict[str, Any]) -> None:
    """The level is said once, in the header: the first step no longer repeats it."""
    lines = steps[0]["lines"]
    said = [line for line in lines if not line.get("r") and not line.get("img") and "with" not in line and len(line["t"]) == 1
            and _LEVEL.match(line["t"][0][0]) and "étape" not in line["t"][0][0] and len(line["t"][0][0]) <= _LONG]
    if len(said) == len(lines):
        return
    for line in said:
        text = line["t"][0][0]
        numbers = [int(number) for number in re.findall(r"\d+", text)]
        if text.startswith("Niveau conseillé") and numbers:
            needs["advised"] = numbers[-1]
        already = any("iveau" in told and all(str(number) in told for number in numbers)
                      for told in ("".join(run[0] for run in row["t"]) for row in needs["told"]))
        if not already and (len(numbers) != 1 or numbers[0] != needs["advised"]):
            needs["told"].append({"step": steps[0]["n"], "t": line["t"]})
    steps[0]["lines"] = [line for line in lines if line not in said]
