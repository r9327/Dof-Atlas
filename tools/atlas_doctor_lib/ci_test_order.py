"""At-risk tests first: a red PR certificate stops early, a green one runs everything.

At risk: the tests the PR changes, then the modules that caught real failures in
CI (`docs/audits/tests/ci-history.json`), the most often per second first. All of
them run, then a failure stops the certificate: the other tests are NOT_RUN and it
stays BLOCKED. Order never removes a test; without history, nothing else changes.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Iterable, Mapping
import json
from pathlib import Path
from typing import Any
import unittest

from tools.test_audit import registry, stability

HISTORY = "docs/audits/tests/ci-history.json"
AT_RISK_SECONDS = 90.0  # Measured cost of the modules chosen from history.
UNKNOWN_SECONDS = 30.0  # Module the registry has not measured.
REAL = ("code", "test", "mixed", "open")  # Not "flaky" nor "incident".
# Known to depend on the test order: kept at their usual place until fixed.
ORDER_SENSITIVE = {"tests.test_startup_preload_window_visibility": 635}


def _history(root: Path) -> Counter[str]:
    failures: Counter[str] = Counter()
    for test, row in json.loads((root / HISTORY).read_text(encoding="utf-8"))["tests"].items():
        failures[".".join(test.split(".")[:2])] += sum(int(row.get(kind, 0)) for kind in REAL)
    return failures


def measured_costs(root: Path) -> dict[str, float]:
    return {name: float(row["seconds"])
            for name, row in registry.load(root / "docs" / "audits" / "tests" / "registry")["test_files"].items()}


def at_risk(root: Path, modules: Collection[str], changed_paths: Iterable[str],
            *, budget: float = AT_RISK_SECONDS) -> dict[str, Any]:
    """Modules to run first among the selected ones, and why."""
    movable = sorted(set(modules) - set(ORDER_SENSITIVE))
    touched = {path.removesuffix(".py").replace("/", ".") for path in changed_paths}
    changed = [name for name in movable if name in touched]
    try:
        failures, costs = _history(root), measured_costs(root)
        reason = ""
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        failures, costs, reason = Counter(), {}, f"{type(error).__name__}: {error}"[:300]

    def cost(name: str) -> float:
        return max(costs.get(name, UNKNOWN_SECONDS), 0.1)

    known: list[str] = []
    spent = 0.0
    for name in sorted((name for name in movable if failures[name] and name not in touched),
                       key=lambda name: (-failures[name] / cost(name), name)):
        if spent + cost(name) <= budget:
            known.append(name)
            spent += cost(name)
    return {"changed": changed, "failed_before": sorted(known), "seconds": round(spent, 1),
            "history": "UNAVAILABLE" if reason else "READ", "reason": reason}


class _Checkpoint(unittest.TestSuite):
    """Holds no test. Stops the run when a test out of quarantine has failed."""

    def __init__(self, quarantined: Collection[str]) -> None:
        super().__init__()
        self.quarantined = quarantined
        self.stopped = False

    def run(self, result: unittest.TestResult, debug: bool = False) -> unittest.TestResult:
        if set(stability.unsuccessful(result)) - set(self.quarantined):
            self.stopped = True
            result.stop()
        return result


def run_ordered(suites: Mapping[str, unittest.TestSuite], first: Mapping[str, Any],
                quarantined: Collection[str], resultclass: type[Any]) -> tuple[Any, bool]:
    """One runner and one result. True when the other modules were not executed."""
    early = [*first["changed"], *first["failed_before"]]
    rest = [name for name in suites if name not in early]
    checkpoint = _Checkpoint(quarantined)
    print(f"At-risk tests first: {len(first['changed'])} changed modules,",
          f"{len(first['failed_before'])} that failed before (about {first['seconds']:.0f} s),",
          f"history {first['history']} {first['reason']}", flush=True)
    result = unittest.TextTestRunner(verbosity=2, resultclass=resultclass).run(
        unittest.TestSuite([*(suites[name] for name in early), checkpoint, *(suites[name] for name in rest)]))
    stopped = checkpoint.stopped and bool(rest)
    if stopped:
        print(f"At-risk tests failed: {len(rest)} other modules NOT_RUN, certificate BLOCKED.", flush=True)
    return result, stopped
