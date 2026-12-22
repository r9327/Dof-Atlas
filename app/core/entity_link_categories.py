"""Qt-free vocabulary of clickable entity and source-highlight categories.

Services validate guide data against these names; the UI layer
(app/ui/entity_link_roles.py) maps each one to a Unity palette role.
"""
from __future__ import annotations

ENTITY_LINK_CATEGORIES = (
    "monster", "boss", "dungeon", "item", "equipment",
    "npc", "position", "quest", "achievement",
)
GUIDE_SOURCE_HIGHLIGHT_CATEGORIES = (
    "source-blue", "source-yellow", "source-white", "source-green", "source-red",
)
