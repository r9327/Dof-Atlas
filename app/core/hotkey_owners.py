"""Who already uses a global shortcut: the same answer for Organizer and Paramètres."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.constants import (
    KEY_CLICK_HOTKEY,
    KEY_COPY_POSITION_HOTKEY,
    KEY_DOUBLE_CLICK_HOTKEY,
    KEY_MIRROR_TOGGLE_HOTKEY,
    KEY_NEXT_CHARACTER_HOTKEY,
    KEY_PREVIOUS_CHARACTER_HOTKEY,
    KEY_RADIAL_HOTKEY,
    KEY_STOP_SCRIPT_HOTKEY,
    KEY_SWITCH_MOVEMENT,
)
from app.core.profile_settings import profile_bool

COPY_POSITION = "copy_position"  # its action in the runtime
COPY_POSITION_LABEL = "Copier la prochaine position"
CHARACTER_SLOTS = 8
MOVEMENT_KEYS = frozenset({"HOME", "DELETE", "END", "PAGEDOWN"})
GLOBAL_HOTKEYS = (
    (KEY_CLICK_HOTKEY, "Switch Clique"),
    (KEY_DOUBLE_CLICK_HOTKEY, "Switch clic x2"),
    (KEY_STOP_SCRIPT_HOTKEY, "Stop script"),
    (KEY_RADIAL_HOTKEY, "Sélection personnage"),
    (KEY_NEXT_CHARACTER_HOTKEY, "Personnage suivant"),
    (KEY_PREVIOUS_CHARACTER_HOTKEY, "Personnage précédent"),
    (KEY_MIRROR_TOGGLE_HOTKEY, "Activation Miroir"),
    (KEY_COPY_POSITION_HOTKEY, COPY_POSITION_LABEL),
)


def hotkey_text(profiles: Mapping[str, Any], key: str) -> str:
    return str(profiles.get(key) or "").strip().upper()


def global_hotkey_owner(profiles: Mapping[str, Any], hotkey: str) -> str:
    value = str(hotkey or "").strip().upper()
    return next((label for key, label in GLOBAL_HOTKEYS if value and hotkey_text(profiles, key) == value), "")



def client_slot_hotkey_key(slot_index: int) -> str:
    return f"__raccourci_personnage_{max(1, int(slot_index) + 1)}__"


def hotkey_owner(profiles: Mapping[str, Any], hotkey: str) -> str:
    """The same, with the characters' own keys and the movement keys while they are on."""
    slots = (slot for slot in range(CHARACTER_SLOTS) if hotkey_text(profiles, client_slot_hotkey_key(slot)) == hotkey)
    return global_hotkey_owner(profiles, hotkey) or next((f"Personnage {slot + 1}" for slot in slots), "") or (
        "Switch Déplacement" if hotkey in MOVEMENT_KEYS and profile_bool(profiles, KEY_SWITCH_MOVEMENT) else "")


__all__ = ["COPY_POSITION", "COPY_POSITION_LABEL", "GLOBAL_HOTKEYS", "client_slot_hotkey_key", "global_hotkey_owner",
           "hotkey_owner", "hotkey_text"]
