from __future__ import annotations

import unittest

from app.modules.encyclopedia.services.adventure_route_engine import (
    AdventureRouteEngine,
    ItemRequirement,
    RouteAction,
    RouteLocation,
    RouteProgress,
)
from app.modules.encyclopedia.services.guide_route_planner import (
    CaptureKind,
    GuideCaptureRequirement,
    GuideParticipantState,
    GuideRoutePlanner,
    TravelMode,
    GuideTravelPlan,
    unbound_direct_travel_payload,
    schedule_success_passes,
)


DESTINATION = RouteLocation(map_id=10, x=5, y=-2, zone="Amakna")


def _engine() -> AdventureRouteEngine:
    return AdventureRouteEngine(
        [
            RouteAction(
                "quest:start",
                1,
                "Prendre — Première mission",
                "start",
                location=DESTINATION,
                activates_quest=True,
                item_requirements=(ItemRequirement(100, "Clef précise", 2, True),),
            ),
            RouteAction(
                "quest:capture",
                1,
                "Capturer la cible",
                "combat",
                location=RouteLocation(map_id=11, x=6, y=-2, zone="Amakna"),
                prerequisites_actions=frozenset({"quest:start"}),
                monster_ids=frozenset({99}),
                monster_names=("Cible exacte",),
            ),
        ]
    )


class GuideRoutePlannerTests(unittest.TestCase):
    def test_zero_selected_characters_is_empty_not_an_error(self) -> None:
        plan = GuideRoutePlanner(_engine()).plan([])
        self.assertEqual(plan.participants, ())
        self.assertEqual(plan.activities, ())
        self.assertEqual(plan.stock, ())
        self.assertEqual(
            [issue.code for issue in plan.issues],
            ["no_selected_participants"],
        )

    def test_progress_and_stock_stay_per_character(self) -> None:
        plan = GuideRoutePlanner(_engine()).plan(
            [
                GuideParticipantState(
                    "character:1",
                    progress=RouteProgress(owned_items={100: 1}),
                ),
                GuideParticipantState(
                    "character:2",
                    progress=RouteProgress(
                        active_quest_ids={1},
                        completed_action_ids={"quest:start"},
                        owned_items={100: 9},
                    ),
                ),
            ]
        )
        by_action = {row.action.action_id: row for row in plan.activities}
        self.assertEqual(by_action["quest:start"].participant_keys, ("character:1",))
        self.assertEqual(
            by_action["quest:capture"].participant_keys,
            ("character:1", "character:2"),
        )
        self.assertEqual(plan.stock[0].required_by_character, {"character:1": 2})
        self.assertEqual(plan.stock[0].remaining_by_character, {"character:1": 1})

    def test_missing_doduda_coordinate_never_generates_travel_command(self) -> None:
        missing = -(2**31)
        for destination in (
            RouteLocation(map_id=20, x=missing, y=6),
            RouteLocation(map_id=20, x=6, y=missing),
            RouteLocation(map_id=20, x=6, y=None),
            RouteLocation(map_id=20, x=2**31, y=6),
            RouteLocation(map_id=20, x=6, y=-(2**31)-1),
            RouteLocation(map_id=20, x=True, y=6),
        ):
            with self.subTest(destination=destination):
                self.assertEqual(
                    unbound_direct_travel_payload(destination)["status"],
                    "unavailable",
                )
                with self.assertRaisesRegex(ValueError, "exact coordinates"):
                    GuideTravelPlan(TravelMode.DIRECT, destination, ("character:1",))

        self.assertEqual(
            unbound_direct_travel_payload(RouteLocation(x=-32, y=-56))["status"],
            "template",
        )

    def test_guide_plan_reports_unresolved_sentinel_without_route(self) -> None:
        missing = -(2**31)
        engine = AdventureRouteEngine([
            RouteAction(
                "quest:start", 1, "Prendre la quête", "start",
                location=RouteLocation(map_id=20, x=missing, y=0),
                activates_quest=True,
            )
        ])
        plan = GuideRoutePlanner(engine).plan([GuideParticipantState("character:1")])
        self.assertEqual(len(plan.activities), 1)
        self.assertIsNone(plan.activities[0].travel_plan)
        self.assertIn(
            "transport_destination_unresolved",
            [issue.code for issue in plan.issues],
        )

    def test_invalid_travel_mode_must_not_degrade_to_direct(self) -> None:
        with self.assertRaisesRegex(ValueError, "travel mode"):
            GuideTravelPlan("zaap_then_travel", DESTINATION, ("character:1",))

    def test_capture_kind_is_explicit_and_never_inferred_from_title(self) -> None:
        planner = GuideRoutePlanner(_engine())
        without_contract = planner.plan([GuideParticipantState("character:1")])
        capture = next(
            row for row in without_contract.activities if row.action.action_id == "quest:capture"
        )
        self.assertEqual(capture.captures, ())

        requirement = GuideCaptureRequirement(
            "capture:99",
            "quest:capture",
            CaptureKind.ZONE_SPECIAL,
            evidence="dataset:test",
        )
        with_contract = planner.plan(
            [GuideParticipantState("character:1")],
            capture_requirements=[requirement],
        )
        capture = next(
            row for row in with_contract.activities if row.action.action_id == "quest:capture"
        )
        self.assertEqual(capture.captures, (requirement,))
        self.assertIsNone(capture.captures[0].consumable_item_id)

    def test_capture_kind_rejects_unknown_or_untyped_values(self) -> None:
        for kind in (None, "unknown", "soul_stone"):
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, "capture kind"):
                GuideCaptureRequirement(
                    "capture:strict-kind", "quest:capture", kind,
                    evidence="dataset:test",
                )

    def test_capture_quantity_requires_positive_integer(self) -> None:
        for quantity in (True, 0, -1, 1.5, "3"):
            with self.subTest(quantity=quantity), self.assertRaisesRegex(ValueError, "quantity"):
                GuideCaptureRequirement(
                    "capture:strict-quantity", "quest:capture", CaptureKind.ZONE_SPECIAL,
                    quantity=quantity, evidence="dataset:test",
                )

    def test_soul_stone_requires_positive_exact_item_id(self) -> None:
        for item_id in (True, 0, -3, 1.5, "500"):
            with self.subTest(item_id=item_id), self.assertRaisesRegex(ValueError, "positive item id"):
                GuideCaptureRequirement(
                    "capture:strict-stone", "quest:capture", CaptureKind.SOUL_STONE,
                    consumable_item_id=item_id, consumable_name="Pierre d'âme",
                    evidence="dataset:test",
                )

    def test_capture_requires_explicit_evidence(self) -> None:
        for evidence in ("", None, "  "):
            with self.subTest(evidence=evidence), self.assertRaisesRegex(ValueError, "evidence"):
                GuideCaptureRequirement(
                    "capture:strict-evidence", "quest:capture", CaptureKind.DROP,
                    evidence=evidence,
                )

    def test_duplicate_capture_requirement_cannot_double_count_stones(self) -> None:
        stone = GuideCaptureRequirement(
            "capture:stone:99", "quest:capture", CaptureKind.SOUL_STONE,
            quantity=2, consumable_item_id=500,
            consumable_name="Pierre d’âme 100", evidence="dataset:test",
        )
        with self.assertRaisesRegex(ValueError, "duplicate capture requirement_id"):
            GuideRoutePlanner(_engine()).plan(
                [GuideParticipantState(
                    "character:1", progress=RouteProgress(owned_items={500: 1}),
                )],
                capture_requirements=[stone, stone],
            )

    def test_duplicate_capture_id_across_actions_is_rejected(self) -> None:
        first = GuideCaptureRequirement(
            "capture:same-source", "quest:start", CaptureKind.DROP,
            evidence="dataset:test",
        )
        second = GuideCaptureRequirement(
            "capture:same-source", "quest:capture", CaptureKind.ZONE_SPECIAL,
            evidence="dataset:test",
        )
        with self.assertRaisesRegex(ValueError, "duplicate capture requirement_id"):
            GuideRoutePlanner(_engine()).plan(
                [GuideParticipantState("character:1")],
                capture_requirements=(first, second),
            )

    def test_incomplete_stock_never_invents_a_missing_quantity(self) -> None:
        requirement = GuideCaptureRequirement(
            "capture:unknown-stock", "quest:capture", CaptureKind.SOUL_STONE,
            quantity=3, consumable_item_id=500,
            consumable_name="Pierre d’âme 100", evidence="dataset:test",
        )
        plan = GuideRoutePlanner(_engine()).plan(
            [
                GuideParticipantState(
                    "character:1", progress=RouteProgress(owned_items={}),
                ),
                GuideParticipantState(
                    "character:2",
                    progress=RouteProgress(owned_items={500: 1}),
                ),
            ],
            capture_requirements=[requirement],
        )
        stones = next(row for row in plan.stock if row.item_id == 500)
        self.assertEqual(stones.required_by_character, {
            "character:1": 3, "character:2": 3,
        })
        self.assertEqual(stones.remaining_by_character, {
            "character:1": None, "character:2": 2,
        })
        self.assertIsNone(stones.total_remaining)

    def test_soul_stone_stock_is_remaining_per_participant(self) -> None:
        requirement = GuideCaptureRequirement(
            "capture:stone:99",
            "quest:capture",
            CaptureKind.SOUL_STONE,
            quantity=3,
            consumable_item_id=500,
            consumable_name="Pierre d’âme 100",
            evidence="dataset:test",
        )
        plan = GuideRoutePlanner(_engine()).plan(
            [
                GuideParticipantState(
                    "character:1",
                    progress=RouteProgress(owned_items={500: 1}),
                ),
                GuideParticipantState(
                    "character:2",
                    progress=RouteProgress(owned_items={500: 3}),
                ),
            ],
            capture_requirements=[requirement],
        )
        stones = next(row for row in plan.stock if row.item_id == 500)
        self.assertEqual(
            stones.required_by_character,
            {"character:1": 3, "character:2": 3},
        )
        self.assertEqual(
            stones.remaining_by_character,
            {"character:1": 2, "character:2": 0},
        )
        self.assertEqual(stones.total_remaining, 2)

    def test_shared_route_preserves_all_characters_prerequisite_order(self) -> None:
        # Player 1 already finished the first action. An earliest-index-only
        # sort would put 'finish' before 'start' for player 2.
        engine = AdventureRouteEngine([
            RouteAction(
                "quest:start", 1, "Prendre — Mission", "start",
                location=RouteLocation(map_id=20, x=20, y=0),
                activates_quest=True,
            ),
            RouteAction(
                "quest:finish", 1, "Vaincre la cible", "combat",
                location=RouteLocation(map_id=10, x=0, y=0),
                prerequisites_actions=frozenset({"quest:start"}),
                monster_ids=frozenset({99}),
            ),
        ])
        plan = GuideRoutePlanner(engine).plan([
            GuideParticipantState(
                "character:1",
                progress=RouteProgress(
                    active_quest_ids={1},
                    completed_action_ids={"quest:start"},
                ),
            ),
            GuideParticipantState("character:2"),
        ])
        self.assertEqual(
            [row.action.action_id for row in plan.activities],
            ["quest:start", "quest:finish"],
        )
        self.assertEqual(plan.activities[0].participant_keys, ("character:2",))
        self.assertEqual(
            plan.activities[1].participant_keys,
            ("character:1", "character:2"),
        )
        self.assertNotIn(
            "shared_route_order_conflict", [issue.code for issue in plan.issues],
        )

    def test_independent_actions_remain_shared_despite_different_solo_routes(self) -> None:
        # Geographic preferences are not canonical prerequisites. If players
        # start on opposite sides of a zone, one common route is still valid.
        a = RouteLocation(map_id=11, x=0, y=0, zone="Amakna")
        b = RouteLocation(map_id=12, x=30, y=0, zone="Amakna")
        engine = AdventureRouteEngine([
            RouteAction("quest:a", 1, "Prendre — A", "start",
                        location=a, activates_quest=True),
            RouteAction("quest:b", 2, "Prendre — B", "start",
                        location=b, activates_quest=True),
        ])
        plan = GuideRoutePlanner(engine).plan([
            GuideParticipantState("character:1", start_location=a),
            GuideParticipantState("character:2", start_location=b),
        ])
        self.assertEqual(
            [step.actions[0].action_id for step in plan.participants[0].route.steps],
            ["quest:a", "quest:b"],
        )
        self.assertEqual(
            [step.actions[0].action_id for step in plan.participants[1].route.steps],
            ["quest:b", "quest:a"],
        )
        self.assertEqual(
            {row.action.action_id for row in plan.activities},
            {"quest:a", "quest:b"},
        )
        self.assertTrue(all(row.participant_keys == (
            "character:1", "character:2",
        ) for row in plan.activities))
        self.assertNotIn(
            "shared_route_order_conflict", [issue.code for issue in plan.issues],
        )

    def test_invalid_identity_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            GuideParticipantState("slot:1")

    def test_dungeon_passes_reject_noncanonical_success_ids(self) -> None:
        for ids in ((True, 2), (1.5, 2), ("3",), (0,), (-2,)):
            with self.subTest(ids=ids):
                with self.assertRaisesRegex(ValueError, "success IDs"):
                    schedule_success_passes(ids, ())
        for pair in ((True, 2), (1.5, 2), ("2", 3), (0, 2)):
            with self.subTest(pair=pair):
                with self.assertRaisesRegex(ValueError, "incompatible success IDs"):
                    schedule_success_passes((2, 3), (pair,))
        # A global incompatibility table may list successes not selected for
        # this run. Those unrelated (but valid) IDs remain safely ignored.
        self.assertEqual(schedule_success_passes((2, 3), ((2, 4),)), ((2, 3),))

    def test_incompatible_successes_are_split_deterministically(self) -> None:
        self.assertEqual(
            schedule_success_passes([3, 1, 2], [(1, 2)]),
            ((1, 3), (2,)),
        )


if __name__ == "__main__":
    unittest.main()
