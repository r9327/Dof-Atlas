"""Fields an authored manual stage may carry, grouped by what the player reads."""
from __future__ import annotations


_META_INSTRUCTION_TOKENS = (
    "ne créer aucune étape",
    "ne creer aucune etape",
    "session logique",
    "point de pause",
    "macro-stage",
    "macro stage",
    "exactly_one:",
    "merge_hook",
    "manual_route",
)

_CHAPTER_PREPARATION_FIELDS = (
    "preparation",
    # Authored resource_plan is a chapter-wide inventory schedule, not a
    # navigation instruction. Keep each record and its amount attached to the
    # first chapter card, so global Preparation never silently omits it.
    "resource_plan",
    "global_preparation",
    "global_ebene_preparation",
    "global_preparation_post_eliocalypse",
)

_PREREQUISITE_STAGE_FIELDS = (
    "entry",
    "activation",
    "prerequisite",
    "prerequisites",
    "requirements",
    "hard_gates",
)

_PREPARATION_STAGE_FIELDS = (
    "preparation",
    "a_preparer",
    "resource_plan",
    "resources",
    "required_items",
    "items_to_prepare",
    "manual_preparation",
    "keep_in_bank",
    "bank_items",
    "pod_policy",
    "pods",
    "profession",
    "professions",
    "profession_gates",
    "jobs",
)

_STRUCTURED_PREPARATION_FIELDS = (
    "preparation",
    "a_preparer",
    "resource_plan",
    "resources",
    "required_items",
    "items_to_prepare",
    "manual_preparation",
    "keep_in_bank",
    "bank_items",
)

_PROFESSION_STAGE_FIELDS = (
    "profession",
    "professions",
    "profession_gates",
    "jobs",
)

_RUNTIME_GATE_STAGE_FIELDS = (
    "conditions",
    "runtime_conditions",
    "runtime_gate",
    "runtime_gates",
    "hard_runtime_gates",
    "hard_gates",
)

_BEFORE_LEAVING_STAGE_FIELDS = (
    "before_leaving_area",
    "before_leaving",
    "before_leave",
    "avant_de_partir",
    "hard_exit",
    "hard_stop",
    "next_transport",
)

# Historical manual chapters contain a few authored fields whose content is
# player-relevant but did not originally map to a dedicated V5 card field. They
# remain source-of-truth semantics: surface their narrative to the player and
# retain the exact values as structured runtime metadata. ``branch_file`` is
# metadata-only because class selection is resolved by the manifest-driven
# GuideUltimeManualConditionsMixin rather than by exposing a filename in the UI.
_RUNTIME_NARRATIVE_STAGE_FIELDS = (
    "capture_note",
    "capture_transition",
    "carry_forward",
    "choice_policy",
    "defer",
    "future_merge",
    "temporal_rule",
    "conditional",
    "branch_policy",
)
_RUNTIME_METADATA_STAGE_FIELDS = (
    "branch_file",
    *_RUNTIME_NARRATIVE_STAGE_FIELDS,
)

_SUPPORTED_STAGE_FIELDS = {
    "id",
    "title",
    "expected_level",
    "level",
    "duration_min",
    "estimated_duration_min",
    "start",
    "end",
    "entry",
    "exit",
    "activation",
    "prerequisite",
    "prerequisites",
    "requirements",
    "hard_gates",
    "quests",
    "quest_sequence",
    "parallel_quests",
    "waypoints",
    "route",
    "route_hooks",
    "transversal",
    "instructions",
    "conditional_actions",
    "opportunistic",
    "take",
    "progress_also",
    "progress_alongside",
    "preparation",
    "a_preparer",
    "resource_plan",
    "resources",
    "required_items",
    "items_to_prepare",
    "manual_preparation",
    "keep_in_bank",
    "bank_items",
    "pod_policy",
    "pods",
    "profession",
    "professions",
    "profession_gates",
    "jobs",
    "dungeon",
    "dungeons",
    "monsters",
    "successes",
    "before_leaving_area",
    "before_leaving",
    "before_leave",
    "avant_de_partir",
    "hard_exit",
    "hard_stop",
    "next",
    "next_transport",
    "pause",
    "pause_checkpoint",
    "conditions",
    "runtime_conditions",
    "runtime_gate",
    "runtime_gates",
    "hard_runtime_gates",
    "temporal_hook",
    "temporal_hooks",
    "totem_policy",
    "conditional_route",
    "thread",
    "ranks",
    "rank",
    "alignment_rank",
    "notes",
    "note",
    *_RUNTIME_METADATA_STAGE_FIELDS,
}
