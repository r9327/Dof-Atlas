"""Lazy access to the Quest presentation helpers, imported on first use only."""
from __future__ import annotations


_GUIDE_QUEST_VM = None


def _guide_quest_vm():
    global _GUIDE_QUEST_VM
    if _GUIDE_QUEST_VM is None:
        from app.modules.encyclopedia.services import guide_quest_view_model

        _GUIDE_QUEST_VM = guide_quest_view_model
    return _GUIDE_QUEST_VM


def _vm_call(name: str, *args, **kwargs):
    return getattr(_guide_quest_vm(), name)(*args, **kwargs)


def activity_labels(*args, **kwargs):
    return _vm_call("activity_labels", *args, **kwargs)


def clean_text(*args, **kwargs):
    return _vm_call("clean_text", *args, **kwargs)


def clean_requirement_line(*args, **kwargs):
    return _vm_call("clean_requirement_line", *args, **kwargs)


def first_position_from_quest(*args, **kwargs):
    return _vm_call("first_position_from_quest", *args, **kwargs)


def guide_activities(*args, **kwargs):
    return _vm_call("guide_activities", *args, **kwargs)


def guide_items(*args, **kwargs):
    return _vm_call("guide_items", *args, **kwargs)


def guide_rewards(*args, **kwargs):
    return _vm_call("guide_rewards", *args, **kwargs)


def quest_rewards(*args, **kwargs):
    return _vm_call("quest_rewards", *args, **kwargs)


def quest_solution_blocks(*args, **kwargs):
    return _vm_call("quest_solution_blocks", *args, **kwargs)


def quest_solution_steps(*args, **kwargs):
    return _vm_call("quest_solution_steps", *args, **kwargs)


def reward_label(*args, **kwargs):
    return _vm_call("reward_label", *args, **kwargs)


def DisplaySolutionBlock(*args, **kwargs):  # noqa: N802 - compatibility constructor
    return _vm_call("DisplaySolutionBlock", *args, **kwargs)


def item_row(*args, **kwargs):
    from app.modules.encyclopedia.widgets.quest_item_row import item_row as build_item_row

    return build_item_row(*args, **kwargs)
