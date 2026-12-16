from __future__ import annotations

import difflib
import inspect
import os
import re
from copy import deepcopy
from pathlib import Path
from threading import local
from typing import Any

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
)

from app.constants import (
    KEY_DEBUG_MODE,
    KEY_TRAVEL_TEXT,
    KEY_ZAAP_CLICK_LOCKED,
    KEY_ZAAP_CLICK_POSITION,
    LOGGER,
    PROFILE_FILE,
    ZAAP_CLICK_POSITION_DEFAULT,
    ZAAP_CLICK_X,
    ZAAP_CLICK_Y,
    ZAAP_FAVORITES_KEY,
    ZAAP_SHORTCUTS_FILE,
    ZAAPS_FILE,
)
from app.core.json_store import read_json_resilient, write_json_atomic
from app.core.map_coordinates import (
    declared_zaap_coordinates,
    explicit_coordinate_query,
)
from app.core.profile_settings import (
    default_profiles,
    parse_zaap_click_position,
    profile_bool,
)
from app.core.text import normalize_key, strip_accents
from app.core.zaap_shortcuts import parse_unit_ratio as parse_unit_ratio
from app.core.zaap_shortcuts import (
    update_zaap_shortcuts_field,
    zaap_ratios_from_payload,
)
from app.services.profile_settings_service import ProfileSettingsService
from app.windows.clicks import current_cursor_pos
from app.windows.unity_windows import enable_dpi_awareness

_PROFILE_READ_STATE = local()


def strip_zaap_coordinate_suffix(value: Any) -> str:
    return re.sub(r"\s*\[-?\d+\s*,\s*-?\d+\]\s*$", "", str(value or "")).strip()


def zaap_runtime_search_text(row: dict[str, Any]) -> str:
    for key in ("dofus_search", "search", "name", "label"):
        text = strip_zaap_coordinate_suffix(row.get(key, ""))
        text = re.sub(r"\s+", " ", strip_accents(text)).strip()
        if text:
            return text
    return "Zaap"


def zaap_favorite_name(row: dict[str, Any]) -> str:
    for key in ("name", "search", "label"):
        text = strip_zaap_coordinate_suffix(row.get(key, ""))
        text = re.sub(r"\s+", " ", str(text or "")).strip()
        if text:
            return text
    return "Zaap"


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


def score_match(values: list[str], query: str) -> int:
    query_key = normalize_key(query)
    if not query_key:
        return 1
    compact_query = query_key.replace("_", "")
    best = 0
    for value in values:
        key = normalize_key(value)
        compact = key.replace("_", "")
        if key == query_key or compact == compact_query:
            best = max(best, 100)
        elif key.startswith(query_key) or compact.startswith(compact_query):
            best = max(best, 90)
        elif query_key in key or compact_query in compact:
            best = max(best, 82)
        else:
            ratio = difflib.SequenceMatcher(None, compact_query, compact).ratio()
            if ratio >= 0.55:
                best = max(best, int(ratio * 70))
    return best


def text_variants(value: Any) -> list[str]:
    text = str(value or "")
    variants = [text]
    try:
        repaired = text.encode("latin1").decode("utf-8")
    except UnicodeError:
        repaired = ""
    if repaired and repaired != text:
        variants.append(repaired)
    return variants


SEARCH_STOP_TOKENS = {"a", "au", "aux", "d", "de", "des", "du", "l", "la", "le", "les", "un", "une"}


def search_tokens(value: Any) -> list[str]:
    return [
        token
        for token in normalize_key(value).split("_")
        if token and (token not in SEARCH_STOP_TOKENS or token.isdigit())
    ]


def token_spelling_variants(token: str) -> set[str]:
    token = str(token or "")
    variants = {token} if token else set()
    if len(token) <= 3:
        return variants
    if token.endswith("eaux"):
        variants.add(token[:-1])
    if token.endswith("aux"):
        variants.add(token[:-3] + "al")
    if token.endswith(("s", "x")):
        variants.add(token[:-1])
    if token.endswith("es"):
        variants.add(token[:-2])
    return {variant for variant in variants if variant}


def is_subsequence(needle: str, haystack: str) -> bool:
    if not needle:
        return True
    if not haystack:
        return False
    index = 0
    for char in haystack:
        if char == needle[index]:
            index += 1
            if index == len(needle):
                return True
    return False


def coordinate_pair(value: Any) -> tuple[int, int] | None:
    return explicit_coordinate_query(value)


def row_coordinate_pair(row: dict[str, Any]) -> tuple[int, int] | None:
    return declared_zaap_coordinates(row)


def flattened_text_values(value: Any) -> list[str]:
    values: list[str] = []
    if isinstance(value, dict):
        for nested in value.values():
            values.extend(flattened_text_values(nested))
        return values
    if isinstance(value, (list, tuple, set)):
        for item in value:
            values.extend(flattened_text_values(item))
        return values
    values.extend(text_variants(value))
    return [text for text in values if str(text).strip()]


def row_text_values(row: dict[str, Any], keys: tuple[str, ...]) -> list[str]:
    values: list[str] = []
    for key in keys:
        values.extend(flattened_text_values(row.get(key, "")))
    return [value for value in values if str(value).strip()]


def zaap_search_values(row: dict[str, Any]) -> list[str]:
    values: list[str] = []
    values.extend(
        row_text_values(
            row,
            (
                "label",
                "name",
                "search",
                "region",
                "area",
                "zone",
                "world",
                "subarea",
                "subArea",
                "mapArea",
                "mapSubArea",
                "alias",
                "aliases",
                "tag",
                "tags",
                "keyword",
                "keywords",
            ),
        )
    )
    values.extend(row_text_values(row, ("regions", "areas", "zones", "subareas", "subAreas", "mapAreas", "mapSubAreas")))
    coords = row_coordinate_pair(row)
    if coords is not None:
        x, y = coords
        values.extend((f"{x},{y}", f"{x} {y}", f"[{x},{y}]"))
    return [value for value in values if str(value).strip()]


def token_match_score(query_tokens: list[str], value_tokens: list[str]) -> int:
    if not query_tokens:
        return 1
    if not value_tokens:
        return 0
    total = 0.0
    matched = 0
    used_indexes: set[int] = set()
    for query_token in query_tokens:
        query_variants = token_spelling_variants(query_token)
        best = 0.0
        best_index = -1
        for index, value_token in enumerate(value_tokens):
            if index in used_indexes:
                continue
            value_variants = token_spelling_variants(value_token)
            if query_variants & value_variants:
                if best < 1.0:
                    best = 1.0
                    best_index = index
            elif len(query_token) >= 2 and any(value.startswith(query) for query in query_variants for value in value_variants):
                if best < 0.94:
                    best = 0.94
                    best_index = index
            elif min(len(query_token), len(value_token)) >= 3 and any(query in value for query in query_variants for value in value_variants):
                if best < 0.88:
                    best = 0.88
                    best_index = index
            elif len(value_token) >= 4 and any(value in query for query in query_variants for value in value_variants):
                if best < 0.82:
                    best = 0.82
                    best_index = index
            elif len(query_token) >= 3 and any(is_subsequence(query, value) for query in query_variants for value in value_variants):
                if best < 0.78:
                    best = 0.78
                    best_index = index
            elif len(query_token) >= 4 and len(value_token) >= 4:
                ratio = max(difflib.SequenceMatcher(None, query, value).ratio() for query in query_variants for value in value_variants)
                if min(len(query_token), len(value_token)) <= 4 and ratio < 0.86:
                    continue
                if best < ratio:
                    best = ratio
                    best_index = index
        if best >= 0.70:
            matched += 1
            total += best
            used_indexes.add(best_index)
    if matched == len(query_tokens):
        return int(70 + 25 * (total / len(query_tokens)))
    if matched:
        return int(30 + 35 * (matched / len(query_tokens)))
    return 0


def zaap_search_score(row: dict[str, Any], query: str) -> int:
    query_text = str(query or "").strip()
    if not query_text:
        return 1
    values = zaap_search_values(row)
    best = score_match(values, query_text)
    query_tokens = search_tokens(query_text)
    primary_values = row_text_values(row, ("label", "name", "search"))
    primary_score = score_match(primary_values, query_text)
    for value in primary_values:
        primary_score = max(primary_score, token_match_score(query_tokens, search_tokens(value)))
    if primary_score > 0:
        best = max(best, min(100, primary_score + 5))
    query_coords = coordinate_pair(query_text)
    row_coords = row_coordinate_pair(row)
    if query_coords is not None and row_coords == query_coords:
        best = max(best, 100)

    combined_tokens: list[str] = []
    for value in values:
        combined_tokens.extend(search_tokens(value))
        best = max(best, token_match_score(query_tokens, search_tokens(value)))
    combined_tokens = list(dict.fromkeys(combined_tokens))
    best = max(best, token_match_score(query_tokens, combined_tokens))

    query_compact = normalize_key(query_text).replace("_", "")
    combined_compact = "".join(combined_tokens)
    if query_compact and query_compact in combined_compact:
        best = max(best, 86)
    return best


def zaap_search_min_score(query: str) -> int:
    query_text = str(query or "").strip()
    if not query_text:
        return 1
    if coordinate_pair(query_text) is not None:
        return 90
    tokens = search_tokens(query_text)
    if len(tokens) >= 2:
        return 70
    if len(normalize_key(query_text)) >= 2:
        return 50
    return 1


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

    Old callbacks accepted no arguments while current Zaap launchers receive
    search/position/ratios. Inspecting/binding before invocation preserves both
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


def format_zaap_ratio(value: float) -> str:
    return f"{float(value):.6f}".rstrip("0").rstrip(".")


def read_zaap_shortcuts(path: Path | None = None) -> dict[str, Any]:
    payload = read_json(path or ZAAP_SHORTCUTS_FILE, {})
    return payload if isinstance(payload, dict) else {}


def read_zaap_button_ratios(payload: dict[str, Any] | None = None) -> tuple[float, float] | None:
    # Keep the legacy UI reader's injectable path and storage semantics.
    payload = payload if isinstance(payload, dict) else read_zaap_shortcuts()
    return zaap_ratios_from_payload(payload)


def zaap_favorite_lookup(zaaps: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    lookup: dict[str, dict[str, Any]] = {}
    for row in zaaps:
        if not isinstance(row, dict):
            continue
        for value in (zaap_favorite_name(row), strip_zaap_coordinate_suffix(row.get("label", "")), row.get("search", "")):
            key = normalize_key(value)
            if key and key not in lookup:
                lookup[key] = row
    return lookup


def clean_zaap_favorites(values: Any, zaaps: list[dict[str, Any]] | None = None) -> list[str]:
    if not isinstance(values, list):
        return []
    zaaps = zaaps if isinstance(zaaps, list) else load_zaap_index()
    lookup = zaap_favorite_lookup(zaaps)
    favorites: list[str] = []
    seen: set[str] = set()
    for value in values:
        key = normalize_key(value)
        if not key or key in seen:
            continue
        row = lookup.get(key)
        if row is None:
            continue
        name = zaap_favorite_name(row)
        favorite_key = normalize_key(name)
        if not favorite_key or favorite_key in seen:
            continue
        favorites.append(name)
        seen.add(favorite_key)
    return favorites


def read_zaap_favorites(
    zaaps: list[dict[str, Any]] | None = None,
    payload: dict[str, Any] | None = None,
) -> list[str]:
    payload = payload if isinstance(payload, dict) else read_zaap_shortcuts()
    return clean_zaap_favorites(payload.get(ZAAP_FAVORITES_KEY, []), zaaps)


def save_zaap_favorites(
    favorites: list[str],
    zaaps: list[dict[str, Any]] | None = None,
    path: Path | None = None,
) -> list[str]:
    path = path or ZAAP_SHORTCUTS_FILE
    cleaned = clean_zaap_favorites(favorites, zaaps)
    update_zaap_shortcuts_field(path, ZAAP_FAVORITES_KEY, cleaned)
    return cleaned


def save_zaap_button_ratios(x_ratio: float, y_ratio: float, path: Path | None = None) -> tuple[float, float]:
    parsed_x = parse_unit_ratio(x_ratio)
    parsed_y = parse_unit_ratio(y_ratio)
    if parsed_x is None or parsed_y is None:
        raise ValueError("Ratios Zaap invalides.")
    path = path or ZAAP_SHORTCUTS_FILE
    update_zaap_shortcuts_field(
        path,
        "zaap_button",
        {
            "x_ratio": round(parsed_x, 6),
            "y_ratio": round(parsed_y, 6),
        },
    )
    return (parsed_x, parsed_y)


def write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def format_zaap_click_position(position: tuple[int, int]) -> str:
    return f"{int(position[0])},{int(position[1])}"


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


def read_zaap_click_position(payload: dict[str, Any] | None = None) -> tuple[int, int]:
    payload = payload or read_profile_payload()
    return parse_zaap_click_position(payload.get(KEY_ZAAP_CLICK_POSITION), (ZAAP_CLICK_X, ZAAP_CLICK_Y))


def read_zaap_click_locked(payload: dict[str, Any] | None = None) -> bool:
    payload = payload or read_profile_payload()
    return profile_bool(payload, KEY_ZAAP_CLICK_LOCKED, True)


def save_zaap_click_position(text: Any) -> tuple[int, int]:
    payload = read_profile_payload()
    position = parse_zaap_click_position(text, read_zaap_click_position(payload))
    payload[KEY_ZAAP_CLICK_POSITION] = format_zaap_click_position(position)
    write_json(PROFILE_FILE, payload)
    return position


def save_zaap_click_locked(locked: bool) -> None:
    payload = read_profile_payload()
    payload[KEY_ZAAP_CLICK_LOCKED] = bool(locked)
    write_json(PROFILE_FILE, payload)


def dofus_window_from_point(mouse_x: int, mouse_y: int) -> dict[str, Any] | None:
    if os.name != "nt":
        return None
    try:
        import win32con
        import win32gui
    except Exception:
        return None

    point = (int(mouse_x), int(mouse_y))
    candidates: list[int] = []

    def client_screen_rect(hwnd: int) -> tuple[int, int, int, int] | None:
        try:
            client_left, client_top, client_right, client_bottom = win32gui.GetClientRect(hwnd)
            screen_left, screen_top = win32gui.ClientToScreen(hwnd, (client_left, client_top))
            screen_right, screen_bottom = win32gui.ClientToScreen(hwnd, (client_right, client_bottom))
            width = int(screen_right - screen_left)
            height = int(screen_bottom - screen_top)
        except Exception:
            return None
        if width <= 0 or height <= 0:
            return None
        return (int(screen_left), int(screen_top), width, height)

    def window_screen_rect(hwnd: int) -> tuple[int, int, int, int] | None:
        try:
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
            width = int(right - left)
            height = int(bottom - top)
        except Exception:
            return None
        if width <= 0 or height <= 0:
            return None
        return (int(left), int(top), width, height)

    def contains(rect: tuple[int, int, int, int]) -> bool:
        left, top, width, height = rect
        return left <= point[0] < left + width and top <= point[1] < top + height

    try:
        hwnd = int(win32gui.WindowFromPoint(point))
        root = int(win32gui.GetAncestor(hwnd, win32con.GA_ROOT)) if hwnd else 0
        if root:
            candidates.append(root)
    except Exception as exc:
        LOGGER.debug("WindowFromPoint Unity indisponible pour %s: %s", point, exc)

    def enum_callback(hwnd: int, _extra: Any) -> bool:
        try:
            if not win32gui.IsWindowVisible(hwnd) or win32gui.GetClassName(hwnd) != "UnityWndClass":
                return True
        except Exception:
            return True
        client_rect = client_screen_rect(hwnd)
        rect = client_rect if client_rect is not None else window_screen_rect(hwnd)
        if rect is not None and contains(rect):
            candidates.append(int(hwnd))
        return True

    try:
        win32gui.EnumWindows(enum_callback, None)
    except Exception as exc:
        LOGGER.debug("EnumWindows Unity interrompu pour %s: %s", point, exc)

    seen: set[int] = set()
    for hwnd in candidates:
        if hwnd in seen:
            continue
        seen.add(hwnd)
        try:
            if not win32gui.IsWindow(hwnd) or not win32gui.IsWindowVisible(hwnd):
                continue
            if win32gui.GetClassName(hwnd) != "UnityWndClass":
                continue
            rect_source = "client"
            rect = client_screen_rect(hwnd)
            if rect is not None and not contains(rect):
                continue
            if rect is None:
                rect_source = "window"
                rect = window_screen_rect(hwnd)
            if rect is None or not contains(rect):
                continue
            left, top, width, height = rect
            return {
                "hwnd": int(hwnd),
                "title": win32gui.GetWindowText(hwnd),
                "left": left,
                "top": top,
                "width": width,
                "height": height,
                "rect_source": rect_source,
            }
        except Exception:
            continue
    return None


def calibrate_zaap_button_from_mouse() -> dict[str, Any]:
    if os.name != "nt":
        raise RuntimeError("Calibration disponible seulement sous Windows.")
    enable_dpi_awareness()
    try:
        import win32gui
    except ImportError as exc:
        raise RuntimeError("pywin32 est introuvable.") from exc

    mouse_x, mouse_y = current_cursor_pos()
    window = dofus_window_from_point(mouse_x, mouse_y)
    if window is None:
        raise RuntimeError("Aucune fenetre Dofus detectee sous la souris.")

    left = int(window["left"])
    top = int(window["top"])
    width = int(window["width"])
    height = int(window["height"])
    x_ratio = (mouse_x - left) / width
    y_ratio = (mouse_y - top) / height
    ratios = save_zaap_button_ratios(x_ratio, y_ratio)

    try:
        client_x, client_y = win32gui.ScreenToClient(int(window["hwnd"]), (mouse_x, mouse_y))
        fallback = (max(0, int(client_x)), max(0, int(client_y)))
    except Exception:
        fallback = (max(0, mouse_x - left), max(0, mouse_y - top))
    save_zaap_click_position(format_zaap_click_position(fallback))

    return {
        "mouse": (mouse_x, mouse_y),
        "window": window,
        "ratios": ratios,
        "fallback_click_position": fallback,
    }


def load_zaap_index(path: Path = ZAAPS_FILE) -> list[dict[str, Any]]:
    payload = read_json(path, {"zaaps": []})
    rows = payload.get("zaaps") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        return []
    zaaps = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        label = str(row.get("label") or row.get("name") or "").strip()
        search = str(row.get("search") or row.get("name") or label).strip()
        key = normalize_key(label or search)
        if not key or key in seen:
            continue
        item = dict(row)
        item["label"] = label or search
        item["search"] = search or label
        zaaps.append(item)
        seen.add(key)
    return sorted(zaaps, key=lambda entry: normalize_key(entry.get("label")))


def lock_icon(locked: bool) -> QIcon:
    pixmap = QPixmap(18, 18)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    color = QColor("#f8fafc" if locked else "#33d46f")
    pen = QPen(color, 1.7)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    painter.drawRoundedRect(QRectF(4.5, 8.0, 9.0, 7.0), 1.8, 1.8)
    if locked:
        painter.drawArc(QRectF(5.7, 3.0, 6.6, 8.0), 0, 180 * 16)
        painter.drawLine(5.7, 7.1, 5.7, 8.3)
        painter.drawLine(12.3, 7.1, 12.3, 8.3)
    else:
        painter.drawArc(QRectF(7.0, 3.0, 6.6, 8.0), 30 * 16, 155 * 16)
        painter.drawLine(7.0, 7.1, 7.0, 8.3)
    painter.end()
    return QIcon(pixmap)


def location_icon() -> QIcon:
    pixmap = QPixmap(18, 18)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(QColor("#33d46f"), 1.8)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    painter.drawEllipse(QRectF(4.2, 2.2, 9.6, 9.6))
    painter.drawEllipse(QRectF(7.2, 5.2, 3.6, 3.6))
    painter.drawLine(9.0, 12.0, 9.0, 16.0)
    painter.drawLine(6.8, 14.2, 9.0, 16.0)
    painter.drawLine(11.2, 14.2, 9.0, 16.0)
    painter.end()
    return QIcon(pixmap)
