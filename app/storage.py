from __future__ import annotations

import inspect
import os
from copy import deepcopy
from pathlib import Path
from threading import local
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from app.constants import (
    KEY_DEBUG_MODE,
    KEY_TRAVEL_TEXT,
    LOGGER,
    PROFILE_FILE,
)
from app.core.json_store import read_json_resilient, write_json_atomic
from app.core.profile_settings import (
    default_profiles,
)
from app.services.profile_settings_service import ProfileSettingsService

_PROFILE_READ_STATE = local()


def short_label(value: Any, limit: int = 10) -> str:
    text = str(value or "")
    return text if len(text) <= limit else text[: max(1, limit - 1)].rstrip() + "."


def key_sequence_to_hotkey(key: int, modifiers: Qt.KeyboardModifiers | None = None) -> str:
    replacements = {
        Qt.Key_Escape: "ESCAPE",
        Qt.Key_Return: "RETURN",
        Qt.Key_Enter: "ENTER",
        Qt.Key_Space: "SPACE",
        Qt.Key_Tab: "TAB",
        Qt.Key_Backspace: "BACKSPACE",
        Qt.Key_Delete: "DELETE",
        Qt.Key_Insert: "INSERT",
        Qt.Key_Home: "HOME",
        Qt.Key_End: "END",
        Qt.Key_PageUp: "PAGEUP",
        Qt.Key_PageDown: "PAGEDOWN",
        Qt.Key_Up: "UP",
        Qt.Key_Down: "DOWN",
        Qt.Key_Left: "LEFT",
        Qt.Key_Right: "RIGHT",
        Qt.Key_Control: "CONTROL",
        Qt.Key_Shift: "SHIFT",
        Qt.Key_Alt: "ALT",
    }
    if key in replacements:
        base = replacements[key]
    else:
        text = QKeySequence(key).toString(QKeySequence.PortableText).strip()
        base = text.upper() if text else ""
    if not base:
        return ""
    if modifiers is None:
        return base
    parts = []
    if modifiers & Qt.ControlModifier and key != Qt.Key_Control:
        parts.append("CTRL")
    if modifiers & Qt.AltModifier and key != Qt.Key_Alt:
        parts.append("ALT")
    if modifiers & Qt.ShiftModifier and key != Qt.Key_Shift:
        parts.append("SHIFT")
    if modifiers & Qt.MetaModifier:
        parts.append("WIN")
    parts.append(base)
    return "+".join(parts)


def _profile_path(path: Path) -> bool:
    return Path(path) == Path(PROFILE_FILE)


def read_json(path: Path, default: Any) -> Any:
    target = Path(path)
    payload = read_json_resilient(target, default, logger=LOGGER)
    if _profile_path(target) and isinstance(payload, dict):
        merged = deepcopy(default) if isinstance(default, dict) else {}
        merged.update(payload)
        _PROFILE_READ_STATE.path = target
        _PROFILE_READ_STATE.baseline = deepcopy(merged)
        return merged
    return payload


def write_json(path: Path, payload: Any) -> None:
    target = Path(path)
    baseline = getattr(_PROFILE_READ_STATE, "baseline", None)
    baseline_path = getattr(_PROFILE_READ_STATE, "path", None)
    if (
        _profile_path(target)
        and isinstance(payload, dict)
        and isinstance(baseline, dict)
        and baseline_path == target
    ):
        updates = {
            str(key): deepcopy(value)
            for key, value in payload.items()
            if key not in baseline or baseline.get(key) != value
        }
        removals = tuple(str(key) for key in baseline if key not in payload)
        try:
            ProfileSettingsService(target).update_values(
                updates,
                remove_keys=removals,
            )
        finally:
            _PROFILE_READ_STATE.path = None
            _PROFILE_READ_STATE.baseline = None
        return
    write_json_atomic(target, payload)


def invoke_compatible_callback(callback, *args):
    """Invoke a legacy callback once, selecting its supported signature first.

    Older callbacks accepted no arguments. Inspecting/binding before invocation preserves both
    contracts without catching a TypeError raised *inside* callback code and
    then executing the callback a second time.
    """

    try:
        signature = inspect.signature(callback)
    except (TypeError, ValueError):
        return callback(*args)

    try:
        signature.bind(*args)
    except TypeError as argument_error:
        try:
            signature.bind()
        except TypeError:
            raise argument_error
        return callback()
    return callback(*args)


def write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def read_profile_payload() -> dict[str, Any]:
    payload = read_json(PROFILE_FILE, default_profiles())
    if not isinstance(payload, dict):
        payload = default_profiles()
    legacy_debug_key = "".join(["__mode_debug_", "a", "h", "k", "__"])
    if legacy_debug_key in payload and KEY_DEBUG_MODE not in payload:
        payload[KEY_DEBUG_MODE] = payload.get(legacy_debug_key)
    payload.pop(legacy_debug_key, None)
    payload.pop(KEY_TRAVEL_TEXT, None)
    merged = default_profiles()
    merged.update(payload)
    return merged
