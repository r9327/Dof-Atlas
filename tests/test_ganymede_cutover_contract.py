"""Every guard of the Ganymède cutover refuses on its own (#589).

Each case starts from a route the selector accepts, breaks one single fact and
signs the result again: neither the hash nor another guard can hide a guard
that disappeared. Both levels are covered, certified and source-trusted.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from app.modules.encyclopedia.services.guide_ganymede_cutover import (
    certified_payload_sha256, route_fingerprint, select_verified_replacement_path,
)

CERTIFIED, TRUSTED = "CERTIFIED_FOR_CUTOVER", "TRUSTED_SOURCE_STEPS"


class Route:
    """A consistent route, its manifest declaration and where both are stored."""

    def __init__(self, status: str, *, guide_id: str = "dofus_cawotte", source_id: Any = 2205, count: int = 2) -> None:
        self.guide_id = guide_id
        self.folder = "replacement_drafts" + ("/cutovers" if status == TRUSTED else "")
        self.steps: list[Any] = [self._step(status, source_id, number) for number in range(1, count + 1)]
        self.payload: Any = {
            "schema_version": 1, "id": guide_id, "category": "dofus", "source_guide_id": source_id,
            "route_origin": "GANYMEDE_CONTINUOUS_STEP_ORDER", "replacement_status": status,
            "replacement_active": True, "completeness_status": "complete",
            "expected_source_step_count": count, "playable_step_count": count,
            "source_text_copied": False, "guide_progress_id_unchanged": True, "cutover_blockers": [],
            "legacy_manual_steps_migration_verified": status == CERTIFIED,
            "sections": [{"id": "continuous", "steps": self.steps}],
        }
        if status == TRUSTED:
            self.payload |= {
                "progress_migration_not_required": True, "canonical_objectives_certified": False,
                "auto_completion_allowed": False, "source_link_snapshot": "ganymede_cawotte_observed_links.json"}
        self.declaration: Any = {
            "enabled": True, "status": status, "source_guide_id": source_id, "source_step_count": count,
            "fingerprint": route_fingerprint(source_id, [step["id"] for step in self.steps])}
        self.manifest: Any = {"schema_version": 1, "guides": {guide_id: self.declaration}}
        self.entry: Any = {"id": guide_id, "category": "dofus"}

    @staticmethod
    def _step(status: str, source_id: Any, number: int) -> dict[str, Any]:
        step = {"id": f"ganymede_{source_id}_step_{number:04d}", "source_guide_id": source_id,
                "source_step_number": number, "original_prose_imported": False, "manual_completion_allowed": True}
        if status == CERTIFIED:
            return step | {
                "source_action_review_status": "CERTIFIED_CANONICAL_ACTIONS",
                "verified_actions": [{"kind": "travel", "text": "Aller au point", "verified": True,
                                      "evidence": [{"type": "map", "id": number}]}]}
        return step | {
            "source_action_review_status": "REVIEW_SOURCE_ACTION", "auto_completion_allowed": False,
            "verified_actions": [], "content": "Aller au point",
            "source_action_candidates": [{"kind": "move", "label": "Aller  au point"}]}

    def select(self, guides: Path, *, allow: Any = True) -> Path | None:
        """Sign the route as it is now, store it, and ask for the replacement."""
        folder = guides / self.folder
        folder.mkdir(parents=True)
        (folder / f"{self.guide_id}.json").write_text(json.dumps(self.payload), encoding="utf-8")
        if isinstance(self.declaration, dict):
            self.declaration.setdefault("payload_sha256", certified_payload_sha256(self.payload))
        (folder / "cutover_manifest.json").write_text(json.dumps(self.manifest), encoding="utf-8")
        return select_verified_replacement_path(guides, self.entry, allow_source_manual=allow)


def put(target: Callable[[Route], Any], key: Any, value: Any) -> Callable[[Route], None]:
    def change(route: Route) -> None:
        target(route)[key] = value
    return change


def payload(route: Route) -> Any:
    return route.payload


def last_step(route: Route) -> Any:
    return route.steps[-1]


def candidate(label: Any, content: Any) -> Callable[[Route], None]:
    """Keep the step content consistent with the label, so that only the label is wrong."""
    def change(route: Route) -> None:
        route.steps[-1]["source_action_candidates"][0]["label"] = label
        route.steps[-1]["content"] = content
    return change


Case = tuple[str, Callable[[Route], None]]

COMMON: list[Case] = [
    *((f"payload {key}={value!r}", put(payload, key, value)) for key, value in (
        ("schema_version", 2), ("id", "dofus_emeraude"), ("category", "alignements"), ("source_guide_id", 999),
        ("route_origin", "MANUAL"), ("replacement_status", "DRAFT_NOT_PLAYABLE"), ("replacement_active", False),
        ("replacement_active", 1), ("completeness_status", "draft"), ("expected_source_step_count", 3),
        ("playable_step_count", 1), ("source_text_copied", True), ("source_text_copied", None),
        ("guide_progress_id_unchanged", False), ("cutover_blockers", ["OPEN"]), ("cutover_blockers", None),
        ("sections", None), ("sections", []), ("sections", ["steps"]))),
    ("second section", lambda route: route.payload["sections"].append({"steps": []})),
    ("steps are not a list", lambda route: route.payload["sections"][0].update(steps=None)),
    ("undeclared extra step", lambda route: route.steps.append(dict(route.steps[-1]))),
    ("step is not an object", put(lambda route: route.steps, 1, "step")),
    *((f"step {key}={value!r}", put(last_step, key, value)) for key, value in (
        ("id", "ganymede_2205_step_0009"), ("source_guide_id", 999), ("source_step_number", 3),
        ("manual_completion_allowed", False), ("original_prose_imported", True),
        ("source_action_review_status", "UNKNOWN"))),
    *((f"manifest {key}={value!r}", put(lambda route: route.declaration, key, value)) for key, value in (
        ("enabled", False), ("enabled", 1), ("status", "TRUSTED_SOURCE_CUTOVER"), ("source_guide_id", "2205"),
        ("source_step_count", "2"), ("fingerprint", "0" * 64), ("fingerprint", None),
        ("payload_sha256", "0" * 64), ("payload_sha256", None))),
    ("manifest schema", put(lambda route: route.manifest, "schema_version", 2)),
    ("manifest guides", put(lambda route: route.manifest, "guides", ["dofus_cawotte"])),
    ("manifest declaration", put(lambda route: route.manifest["guides"], "dofus_cawotte", "enabled")),
    ("undeclared guide", lambda route: route.manifest["guides"].clear()),
    ("manifest is not an object", lambda route: setattr(route, "manifest", [])),
    ("payload is not an object", lambda route: setattr(route, "payload", [])),
    ("other category", put(lambda route: route.entry, "category", "alignements")),
    ("catalog id is not text", put(lambda route: route.entry, "id", 2205)),
    ("catalog row is not an object", lambda route: setattr(route, "entry", "dofus_cawotte")),
]


def last_action(route: Route) -> Any:
    return route.steps[-1]["verified_actions"][0]


ONLY_CERTIFIED: list[Case] = [
    ("unverified progress migration", put(payload, "legacy_manual_steps_migration_verified", False)),
    ("actions are not a list", put(last_step, "verified_actions", {"kind": "travel"})),
    ("no action", put(last_step, "verified_actions", [])),
    ("action is not an object", put(last_step, "verified_actions", ["Aller au point"])),
    *((f"action {key}={value!r}", put(last_action, key, value)) for key, value in (
        ("verified", False), ("verified", 1), ("kind", "invented"), ("text", 1), ("text", "  "),
        ("evidence", []), ("evidence", "map"))),
]
ONLY_TRUSTED: list[Case] = [
    *((f"payload {key}={value!r}", put(payload, key, value)) for key, value in (
        ("progress_migration_not_required", False), ("legacy_manual_steps_migration_verified", True),
        ("canonical_objectives_certified", True), ("auto_completion_allowed", True),
        ("source_link_snapshot", None), ("source_link_snapshot", "links.json"))),
    ("outside the trusted folder", lambda route: setattr(route, "folder", "replacement_drafts")),
    *((f"step {key}={value!r}", put(last_step, key, value)) for key, value in (
        ("auto_completion_allowed", True), ("verified_actions", [{"kind": "travel"}]),
        ("source_action_candidates", {"kind": "move"}), ("source_action_candidates", ["Aller au point"]),
        ("content", "Autre texte"), ("content", None))),
    ("no candidate", lambda route: route.steps[-1].update(source_action_candidates=[], content="")),
    ("candidate kind", lambda route: route.steps[-1]["source_action_candidates"][0].update(kind=None)),
    ("label is not text", candidate(1, "1")),
    ("blank label", candidate("  ", "")),
    ("label too long", candidate("a" * 121, "a" * 121)),
]


class CutoverContractTests(unittest.TestCase):
    def select(self, route: Route, *, allow: Any = True) -> tuple[Path | None, Path]:
        with tempfile.TemporaryDirectory() as folder:
            guides = Path(folder)
            return route.select(guides, allow=allow), guides / route.folder / f"{route.guide_id}.json"

    def assert_each_refused(self, status: str, cases: Iterable[Case]) -> None:
        for name, change in cases:
            with self.subTest(status=status, broken=name):
                route = Route(status)
                change(route)
                self.assertIsNone(self.select(route)[0])

    def test_untouched_routes_are_accepted(self) -> None:
        for status in (CERTIFIED, TRUSTED):
            with self.subTest(status=status):
                selected, expected = self.select(Route(status))
                self.assertEqual(selected, expected)

    def test_each_broken_fact_is_refused_at_both_levels(self) -> None:
        self.assert_each_refused(CERTIFIED, COMMON)
        self.assert_each_refused(TRUSTED, COMMON)

    def test_certified_route_needs_verified_actions_and_migration(self) -> None:
        self.assert_each_refused(CERTIFIED, ONLY_CERTIFIED)

    def test_trusted_route_never_claims_more_than_manual_steps(self) -> None:
        self.assert_each_refused(TRUSTED, ONLY_TRUSTED)

    def test_trusted_route_needs_an_explicit_caller(self) -> None:
        for allow in (False, None, 1):
            with self.subTest(allow=allow):
                self.assertIsNone(self.select(Route(TRUSTED), allow=allow)[0])
        selected, expected = self.select(Route(CERTIFIED), allow=False)
        self.assertEqual(selected, expected)

    def test_consistent_route_with_impossible_numbers_is_refused(self) -> None:
        for name, route in (("zero source", Route(CERTIFIED, source_id=0)),
                            ("negative source", Route(CERTIFIED, source_id=-1)),
                            ("boolean source", Route(CERTIFIED, source_id=True)),
                            ("no step", Route(CERTIFIED, count=0))):
            with self.subTest(name):
                self.assertIsNone(self.select(route)[0])

    def test_signed_steps_beyond_the_declared_count_are_refused(self) -> None:
        for status in (CERTIFIED, TRUSTED):
            with self.subTest(status=status):
                route = Route(status, count=3)
                route.declaration["source_step_count"] = 2
                route.payload.update(expected_source_step_count=2, playable_step_count=2)
                self.assertIsNone(self.select(route)[0])

    def test_smallest_route_is_accepted(self) -> None:
        selected, expected = self.select(Route(CERTIFIED, source_id=1, count=1))
        self.assertEqual(selected, expected)

    def test_consistent_route_cannot_leave_its_folder(self) -> None:
        for guide_id in ("../dofus_cawotte", "Dofus_Cawotte", "dofus-cawotte"):
            with self.subTest(guide_id):
                self.assertIsNone(self.select(Route(CERTIFIED, guide_id=guide_id))[0])

    def test_label_of_120_characters_and_both_review_states_are_accepted(self) -> None:
        route = Route(TRUSTED)
        candidate("a" * 120, "a" * 120)(route)
        route.steps[0]["source_action_review_status"] = "AUTO_EXTRACTED_NEEDS_REVIEW"
        selected, expected = self.select(route)
        self.assertEqual(selected, expected)

    def test_unreadable_files_keep_the_legacy_guide(self) -> None:
        for name in ("cutover_manifest.json", "dofus_cawotte.json"):
            for damage in ("missing", "truncated"):
                with self.subTest(file=name, damage=damage), tempfile.TemporaryDirectory() as folder:
                    guides, route = Path(folder), Route(CERTIFIED)
                    self.assertIsNotNone(route.select(guides))
                    path = guides / route.folder / name
                    if damage == "missing":
                        path.unlink()
                    else:
                        path.write_text("{", encoding="utf-8")
                    self.assertIsNone(select_verified_replacement_path(guides, route.entry))

    def test_trusted_folder_is_preferred_to_the_drafts(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            guides, trusted = Path(folder), Route(TRUSTED)
            Route(CERTIFIED).select(guides)
            self.assertEqual(trusted.select(guides), guides / trusted.folder / "dofus_cawotte.json")


if __name__ == "__main__":
    unittest.main()
