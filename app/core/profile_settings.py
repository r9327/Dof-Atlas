from __future__ import annotations

from typing import Any

from app.constants import (
    KEY_DEBUG_MODE,
    KEY_ORGANIZER_MACRO_MODE,
    KEY_SCRIPT_SPEED,
    KEY_SESSION_ORDER,
    KEY_STOP_SCRIPT_HOTKEY,
    KEY_RADIAL_HOTKEY,
    KEY_RADIAL_ENABLED,
    KEY_RADIAL_EXCLUDED,
    KEY_SWITCH_CHARACTER,
    KEY_SWITCH_CLICK,
    KEY_SWITCH_DOUBLE_CLICK,
    KEY_SWITCH_MOVEMENT,
    KEY_TOPMOST,
)


def default_profiles() -> dict[str, Any]:
    return {
        KEY_SWITCH_CHARACTER: True,
        KEY_SWITCH_CLICK: False,
        KEY_SWITCH_DOUBLE_CLICK: False,
        KEY_SWITCH_MOVEMENT: False,
        KEY_STOP_SCRIPT_HOTKEY: "",
        KEY_RADIAL_HOTKEY: "",
        KEY_RADIAL_ENABLED: True,
        KEY_RADIAL_EXCLUDED: [],
        KEY_SESSION_ORDER: [],
        KEY_TOPMOST: False,
        KEY_ORGANIZER_MACRO_MODE: "macro",
        KEY_SCRIPT_SPEED: "normal",
        KEY_DEBUG_MODE: False,
    }


def profile_bool(payload: dict[str, Any], key: str, default: bool = False) -> bool:
    value = payload.get(key, default)
    if isinstance(value, str):
        return value.strip().casefold() not in ("0", "false", "faux", "non", "off", "")
    return bool(value)
