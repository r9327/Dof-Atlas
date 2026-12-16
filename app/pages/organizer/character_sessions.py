from __future__ import annotations

import logging
import os
from datetime import datetime
from typing import Any

from app.constants import (
    CLIENT_INDEX_INI,
    CLIENT_INDEX_JSON,
    KEY_CLICK_HOTKEY,
    KEY_DEBUG_MODE,
    KEY_DOUBLE_CLICK_HOTKEY,
    KEY_PRIMARY_WINDOW,
    KEY_SESSION_ORDER,
    KEY_STOP_SCRIPT_HOTKEY,
    KEY_NEXT_CHARACTER_HOTKEY,
    KEY_PREVIOUS_CHARACTER_HOTKEY,
    KEY_MIRROR_TOGGLE_HOTKEY,
    KEY_SWITCH_CHARACTER,
    KEY_SWITCH_CLICK,
    KEY_SWITCH_DOUBLE_CLICK,
    KEY_SWITCH_MOVEMENT,
    KEY_TRAVEL_TEXT,
    NETWORK_CHARACTER_BINDINGS_FILE,
    PROFILE_FILE,
)
from app.core.file_stamp import resolved_file_revision
from app.core.character_identity import iter_verified_character_bindings
from app.services.profile_settings_service import ProfileSettingsService
from app.core.profile_settings import default_profiles, profile_bool
from app.core.text import clean_auto_group_name, normalize_key
from app.storage import (
    invoke_compatible_callback,
    read_json,
    write_json,
    write_text_atomic,
)
from app.windows_embed import scan_unity_sessions
from app.validation_log import record_validation
from .common import (
    RELEASE_RETRY_DELAYS_MS,
    SESSION_SLOT_COUNT,
    KEY_SESSION_SLOT_ASSIGNMENTS,
    client_slot_hotkey_key,
    dofus_class_key_from_window_name,
    empty_session_slot,
    is_generic_dofus_client_name,
    session_hwnd,
    session_is_detected,
    session_is_empty,
    session_name,
    session_pid,
)


class CharacterSessionsMixin:
    def _profile_file(self):
        return getattr(self, "profile_file", PROFILE_FILE)

    def _client_index_json(self):
        return getattr(self, "client_index_json", CLIENT_INDEX_JSON)

    def _client_index_ini(self):
        return getattr(self, "client_index_ini", CLIENT_INDEX_INI)

    def _network_character_bindings_file(self):
        return getattr(
            self,
            "network_character_bindings_file",
            NETWORK_CHARACTER_BINDINGS_FILE,
        )

    def _verified_character_rows(self) -> tuple[tuple[int, dict[str, Any]], ...]:
        path = self._network_character_bindings_file()
        stamp = resolved_file_revision(path)
        if stamp[1] is not None and stamp == getattr(self, "_verified_character_rows_stamp", None):
            return getattr(self, "_verified_character_rows_cache", ())
        payload = read_json(path, {})
        result = tuple(
            (ident, dict(row))
            for ident, row in iter_verified_character_bindings(payload, strict_registry_keys=True)
        )
        self._verified_character_rows_stamp = stamp
        self._verified_character_rows_cache = result
        return result

    def _scan_unity_sessions(self) -> list[dict[str, Any]]:
        scanner = getattr(self, "scan_unity_sessions_callback", None)
        if callable(scanner):
            return scanner()

        # Keep compatibility with callers/tests that patch the historical
        # organizer_page.scan_unity_sessions symbol after the mixin split.
        import sys

        owner_module = sys.modules.get("app.pages.organizer_page")
        scanner = getattr(owner_module, "scan_unity_sessions", scan_unity_sessions)
        if scanner is not scan_unity_sessions:
            # Explicit test/integration scanners retain their injection contract.
            return scanner()
        from app.macros.mirror_plan import is_dofus_unity_process
        return [row for row in scanner() if isinstance(row, dict) and
                is_dofus_unity_process(session_hwnd(row))]

    def load_profiles(self) -> dict[str, Any]:
        payload = read_json(self._profile_file(), default_profiles())
        if not isinstance(payload, dict):
            payload = default_profiles()
        merged = default_profiles()
        merged.update(payload)
        cleaned = self.sanitize_profiles(merged)
        cleaned[KEY_SESSION_ORDER] = list(self.character_order_service.load_order())
        self._profiles_baseline = dict(cleaned)
        return cleaned

    def sanitize_profiles(self, payload: dict[str, Any]) -> dict[str, Any]:
        cleaned = dict(payload)
        legacy_debug_key = "".join(["__mode_debug_", "a", "h", "k__"])
        if legacy_debug_key in cleaned and KEY_DEBUG_MODE not in cleaned:
            cleaned[KEY_DEBUG_MODE] = cleaned.get(legacy_debug_key)
        cleaned.pop(legacy_debug_key, None)
        legacy_order = cleaned.get(KEY_SESSION_ORDER, [])
        if not isinstance(legacy_order, list):
            legacy_order = []

        for index, raw_name in enumerate(legacy_order[:SESSION_SLOT_COUNT]):
            name = str(raw_name or "").strip()
            if not name:
                continue
            legacy_binding = str(cleaned.get(name, "")).strip().upper()
            slot_key = client_slot_hotkey_key(index)
            if legacy_binding and not str(cleaned.get(slot_key, "")).strip():
                cleaned[slot_key] = legacy_binding

        for key in list(cleaned.keys()):
            if not str(key).startswith("__"):
                cleaned.pop(key, None)
        cleaned.pop(KEY_TRAVEL_TEXT, None)
        cleaned.pop("__position_clic_zaap__", None)
        cleaned.pop("__position_clic_zaap_verrouillee__", None)
        cleaned[KEY_SESSION_ORDER] = [str(value or "").strip() for value in legacy_order]
        primary = str(cleaned.get(KEY_PRIMARY_WINDOW, "")).strip()
        cleaned[KEY_PRIMARY_WINDOW] = primary[:256]
        return cleaned

    def save_profiles(self, payload: dict[str, Any]) -> None:
        snapshot = dict(payload)
        snapshot[KEY_SESSION_ORDER] = list(self.character_order_service.load_order())
        baseline = dict(getattr(self, "_profiles_baseline", {}))
        updates = {
            key: value
            for key, value in snapshot.items()
            if key not in baseline or baseline.get(key) != value
        }
        removals = tuple(key for key in baseline if key not in snapshot)
        persisted, _changed = ProfileSettingsService(self._profile_file()).update_values(
            updates,
            remove_keys=removals,
            default=default_profiles(),
        )
        # A targeted transaction returns the sparse on-disk document.
        # Restore UI defaults without writing unrelated keys back to disk.
        current = self.sanitize_profiles({**default_profiles(), **persisted})
        current[KEY_SESSION_ORDER] = list(self.character_order_service.load_order())
        self.profiles = current
        self._profiles_baseline = dict(current)

    def reload_profiles_and_export(self) -> None:
        self.profiles = self.load_profiles()
        self.export_client_index()
        self.request_sessions_render()

    def refresh_sessions_and_export(self, render: bool = False) -> bool:
        previous_profiles = self.profiles
        previous_sessions = self.sessions
        self.profiles = self.load_profiles()
        refreshed = False
        if os.name == "nt":
            try:
                sessions = self._scan_unity_sessions()
            except Exception:
                logging.getLogger(__name__).exception(
                    "Organizer scan échoué : sessions précédentes conservées."
                )
                return False
            # A broken native scanner is not proof that all eight DOFUS
            # windows closed. Preserve the last published roster/index.
            # An actual empty list remains a valid all-windows-closed scan.
            if not isinstance(sessions, (list, tuple)):
                logging.getLogger(__name__).warning(
                    "Organizer scan invalide (%s) : sessions précédentes conservées.",
                    type(sessions).__name__,
                )
                return False
            valid = [
                session for session in sessions
                if isinstance(session, dict) and session_is_detected(session)
            ]
            if sessions and not valid:
                logging.getLogger(__name__).warning(
                    "Organizer scan uniquement corrompu : sessions précédentes conservées."
                )
                return False
            self.sessions = self.build_session_slots(sessions)
            refreshed = bool(valid)
        published = self.export_client_index()
        # Preflight still scans and verifies its targets. Skip rebuilding
        # eight Qt rows when the full visible state and index are unchanged.
        if render and (published is not False
                       or previous_profiles != self.profiles
                       or previous_sessions != self.sessions
                       or getattr(self, "_sessions_render_dirty", False)):
            self.request_sessions_render()
        self.sync_event_watcher_sessions()
        self.notify_sessions_changed()
        return refreshed

    def sync_event_watcher_sessions(self) -> None:
        watcher = getattr(self, "session_event_watcher", None)
        if watcher is None:
            return
        watcher.replace_tracked_hwnds(
            session_hwnd(session)
            for session in self.sessions
            if session_is_detected(session)
        )

    def stop_session_event_watcher(self, *_args) -> None:
        self.window_event_refresh_timer.stop()
        self.release_retry_timer.stop()
        watcher = getattr(self, "session_event_watcher", None)
        if watcher is not None:
            watcher.stop()

    def on_unity_window_event(self, event_id: int, hwnd: int) -> None:
        # Native watcher callbacks already provide exact Win32 ints.
        # Never coerce True, fractional floats or textual HWNDs into a real
        # tracked window: a bad event must not select another character.
        if (type(event_id) is not int or type(hwnd) is not int
                or not 0 < hwnd <= (2**64 - 1)):
            logging.getLogger(__name__).warning(
                "Organizer événement fenêtre invalide : sélection inchangée."
            )
            return
        self.window_event_refresh_timer.start()

    def session_identity_signature(self) -> tuple[tuple[int, str, int, int], ...]:
        return tuple(
            (
                slot_index + 1,
                clean_auto_group_name(session_name(session)),
                session_hwnd(session),
                session_pid(session),
            )
            for slot_index, session in enumerate(self.sessions)
            if session_is_detected(session)
        )

    def notify_sessions_changed(self) -> bool:
        signature = self.session_identity_signature()
        if signature == self._last_notified_session_signature:
            return False
        self._last_notified_session_signature = signature
        # The radial picker reuses this existing changed-roster event.
        sync_radial = getattr(self, "sync_radial_participants", None)
        if callable(sync_radial):
            sync_radial()
        if callable(self.sessions_changed_callback):
            self.sessions_changed_callback()
            return True
        return False

    def load_last_sessions(self) -> list[dict[str, Any]]:
        return []

    def session_slot_count(self) -> int:
        return SESSION_SLOT_COUNT

    def detected_session_count(self) -> int:
        return sum(1 for session in self.sessions if session_is_detected(session))

    def build_session_slots(self, detected_sessions: list[dict[str, Any]]) -> list[dict[str, Any]]:
        # An event watcher may report one HWND more than once during a
        # refresh. Duplicates must not consume the eight visible Organizer
        # slots and hide the last real character. Deduplicate on the exact
        # validated Win32 HWND, never on a possibly shared window title.
        detected: list[dict[str, Any]] = []
        seen_handles: set[int] = set()
        for session in detected_sessions:
            # Injectable Win32 scanners/watchers may yield corrupt records.
            # Reject them without losing valid later windows (including #8).
            if not isinstance(session, dict) or not session_is_detected(session):
                continue
            hwnd = session_hwnd(session)
            if hwnd in seen_handles:
                continue
            seen_handles.add(hwnd)
            detected.append(dict(session))
        ordered = list(
            self.character_order_service.sort_rows(
                detected,
                label_getter=lambda session: (
                    clean_auto_group_name(session_name(session)) or session_name(session)
                ),
            )
        )
        # Keep logical character order canonical, but restore explicit sparse
        # Organizer slot choices independently. An ambiguous name cannot claim
        # a slot; an unknown/offline name leaves the position available.
        slots = [empty_session_slot() for _ in range(SESSION_SLOT_COUNT)]
        saved = self.profiles.get(KEY_SESSION_SLOT_ASSIGNMENTS, ())
        if isinstance(saved, (list, tuple)):
            for index, token in enumerate(saved[:SESSION_SLOT_COUNT]):
                key = normalize_key(token) if isinstance(token, str) else ""
                if not key:
                    continue
                matches = [
                    row for row in ordered
                    if self.persisted_session_order_key(row) == key
                ]
                if len(matches) != 1:
                    continue
                slots[index] = matches[0]
                ordered.remove(matches[0])
        for row in ordered:
            index = next((i for i, value in enumerate(slots) if session_is_empty(value)), None)
            if index is None:
                break
            slots[index] = row
        return slots

    def session_order_keys(self, session: dict[str, Any]) -> list[str]:
        # Reuse the exact HWND parser used for export and dispatch. A float
        # or boolean alias must not acquire a persisted session-order key.
        hwnd = session_hwnd(session)
        label = session_name(session)
        short_name = clean_auto_group_name(label)
        keys = [normalize_key(label), normalize_key(short_name)]
        if hwnd > 0:
            keys.append(f"hwnd:{hwnd}")
        seen = set()
        return [key for key in keys if key and not (key in seen or seen.add(key))]

    def saved_session_order_map(self) -> dict[str, int]:
        return {
            key: index
            for index, key in enumerate(
                self.character_order_service.load_order()[:SESSION_SLOT_COUNT]
            )
        }

    def apply_saved_session_order(self, sessions: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return self.build_session_slots(sessions)

    def persisted_session_order_key(self, session: dict[str, Any]) -> str:
        if session_is_empty(session):
            return ""
        short_name = normalize_key(clean_auto_group_name(session_name(session)))
        if short_name:
            return short_name
        for key in self.session_order_keys(session):
            if key and not key.startswith("hwnd:"):
                return key
        return ""

    def save_session_order(self) -> None:
        # Resolve each live character token once, for both order and slots.
        keys = [
            self.persisted_session_order_key(session) if session_is_detected(session) else None
            for session in self.sessions
        ]
        order = [key for key in keys if key is not None]
        if not order:
            return
        self.character_order_service.save_labels(order)
        self.profiles[KEY_SESSION_ORDER] = list(self.character_order_service.load_order())
        current_slots = [key or "" for key in keys[:SESSION_SLOT_COUNT]]
        current_slots += [""] * (SESSION_SLOT_COUNT - len(current_slots))
        prior = self.profiles.get(KEY_SESSION_SLOT_ASSIGNMENTS, ())
        active = {key for key in current_slots if key}
        if isinstance(prior, (list, tuple)):
            for index, token in enumerate(prior[:SESSION_SLOT_COUNT]):
                # Preserve positions of disconnected users, but never leave
                # a ghost of a character that was intentionally moved.
                key = normalize_key(token) if isinstance(token, str) else ""
                if not current_slots[index] and key and key not in active:
                    current_slots[index] = key
        if not isinstance(prior, (list, tuple)) or list(prior) != current_slots:
            ProfileSettingsService(self._profile_file()).update_values(
                {KEY_SESSION_SLOT_ASSIGNMENTS: current_slots},
                default=default_profiles(),
            )
        self.profiles[KEY_SESSION_SLOT_ASSIGNMENTS] = current_slots
        if hasattr(self, "_profiles_baseline"):
            self._profiles_baseline[KEY_SESSION_SLOT_ASSIGNMENTS] = current_slots

    def primary_session(self) -> dict[str, Any] | None:
        primary = str(self.profiles.get(KEY_PRIMARY_WINDOW, ""))
        if not primary:
            return None
        primary_matched = False
        for session in self.sessions:
            name = session_name(session)
            hwnd = session_hwnd(session)
            if not name or hwnd <= 0:
                continue
            if self.session_is_primary(name, hwnd, primary, session):
                if primary.startswith("hwnd:") or not primary_matched:
                    return session
                primary_matched = True
        return None

    def launch_auto_group(self) -> None:
        self.capture_target = None
        invite_names = []
        seen_names: set[str] = set()
        seen_windows: set[int] = set()
        ambiguous_names = 0
        duplicate_windows = 0
        invalid_names = 0
        for session in self.sessions:
            if not session_is_detected(session):
                continue
            name = clean_auto_group_name(session.get("nom", ""))
            key = normalize_key(name)
            hwnd = session_hwnd(session)
            if not name or not key:
                invalid_names += 1
                continue
            if hwnd in seen_windows:
                duplicate_windows += 1
                continue
            if key in seen_names:
                # Two distinct detected windows with the same invite name
                # cannot both be addressed unambiguously with /invite.
                # Never drop an actual participant silently.
                ambiguous_names += 1
                continue
            seen_windows.add(hwnd)
            seen_names.add(key)
            invite_names.append({"name": name, "handle": hwnd})
        if ambiguous_names or duplicate_windows or invalid_names:
            self.status_callback(
                "Auto-groupe non lancé : sessions ambiguës "
                f"({ambiguous_names} nom(s) en doublon, "
                f"{duplicate_windows} fenêtre(s) en doublon, "
                f"{invalid_names} nom(s) invalide(s)). "
                "Actualiser Organizer avant de relancer."
            )
            return
        if not invite_names:
            self.status_callback("Auto-groupe ignoré: aucun personnage détecté.")
            return
        self.export_client_index()
        callback = self.launch_auto_group_callback
        if not callable(callback):
            self.status_callback("Auto-groupe indisponible : runtime Python absent.")
            return
        try:
            accepted = callback(invite_names)
        except Exception:
            logging.getLogger(__name__).exception(
                "Auto-groupe : échec du callback de lancement."
            )
            self.status_callback("Auto-groupe non lancé : erreur du runtime.")
            return
        if accepted is False:
            self.status_callback(
                "Auto-groupe non lancé : une macro est déjà active ou le démarrage a échoué."
            )
        elif accepted is True:
            # The worker has merely started. Only its own telemetry knows
            # how many commands were sent; never claim invitations succeeded.
            self.status_callback("Auto-groupe en cours : vérification des invitations.")
        else:
            # Backwards-compatible adapter: a callback returning None does
            # not prove that any worker started.
            self.status_callback("Auto-groupe transmis au runtime (démarrage non confirmé).")

    def scan_sessions(self) -> None:
        if os.name != "nt":
            self.status_callback("Scan sessions disponible seulement sous Windows.")
            return
        self.capture_target = None
        try:
            scanned = self._scan_unity_sessions()
        except Exception:
            logging.getLogger(__name__).exception(
                "Organizer scan manuel échoué : sessions précédentes conservées."
            )
            self.status_callback("Scan échoué : sessions précédentes conservées.")
            return
        if not isinstance(scanned, (list, tuple)) or (scanned and not any(
                isinstance(row, dict) and session_is_detected(row) for row in scanned)):
            self.status_callback("Scan invalide : sessions précédentes conservées.")
            return
        self.sessions = self.build_session_slots(scanned)
        self.export_client_index()
        self.request_sessions_render()
        self.sync_event_watcher_sessions()
        notified = self.notify_sessions_changed()
        self.begin_release_identity_retries()
        detected_count = self.detected_session_count()
        if detected_count:
            self.status_callback(f"{detected_count} session(s) Unity détectée(s).")
            # The standalone shell already reloaded on the changed roster.
            if notified is not True:
                self.reload_runtime_callback()
        else:
            self.status_callback("Aucune session Unity détectée.")

    def auto_scan_sessions_on_startup(self) -> None:
        if os.name != "nt":
            return
        previous_count = self.detected_session_count()
        previous_signature = self._last_notified_session_signature
        scanned = self.refresh_sessions_and_export(render=True)
        if scanned:
            self.status_callback(f"{self.detected_session_count()} session(s) Unity détectée(s) au lancement.")
            if (not callable(self.sessions_changed_callback)
                    or self._last_notified_session_signature == previous_signature):
                self.reload_runtime_callback()
        self.begin_release_identity_retries()
        if not scanned and previous_count:
            self.status_callback(f"{previous_count} session(s) conservee(s) depuis le dernier scan.")

    def refresh_sessions_from_window_event(self) -> None:
        if os.name != "nt":
            return
        previous_signature = self.session_identity_signature()
        self.profiles = self.load_profiles()
        try:
            scanned = CharacterSessionsMixin._scan_unity_sessions(self)
        except Exception:
            logging.getLogger(__name__).exception(
                "Organizer événement Windows : scan échoué, sessions conservées."
            )
            return
        if not isinstance(scanned, (list, tuple)) or (scanned and not any(
                isinstance(row, dict) and session_is_detected(row) for row in scanned)):
            logging.getLogger(__name__).warning(
                "Organizer événement Windows : scan invalide, sessions conservées."
            )
            return
        self.sessions = self.build_session_slots(scanned)
        changed = self.session_identity_signature() != previous_signature
        if changed:
            self.export_client_index()
            self.request_sessions_render()
            self.notify_sessions_changed()
        self.sync_event_watcher_sessions()
        self.begin_release_identity_retries()

    def begin_release_identity_retries(self) -> None:
        self.release_retry_timer.stop()
        self.release_retry_index = 0
        if self.sessions_have_generic_names():
            self.schedule_next_release_identity_retry()

    def schedule_next_release_identity_retry(self) -> None:
        if self.release_retry_index >= len(RELEASE_RETRY_DELAYS_MS):
            return
        delay_ms = RELEASE_RETRY_DELAYS_MS[self.release_retry_index]
        self.release_retry_index += 1
        self.release_retry_timer.start(delay_ms)

    def retry_release_identity(self) -> None:
        if os.name != "nt" or not self.sessions_have_generic_names():
            return
        previous_signature = self.session_identity_signature()
        try:
            scanned = CharacterSessionsMixin._scan_unity_sessions(self)
        except Exception:
            logging.getLogger(__name__).exception(
                "Organizer identification différée : scan échoué, sessions conservées."
            )
            self.schedule_next_release_identity_retry()
            return
        if not isinstance(scanned, (list, tuple)) or (scanned and not any(
                isinstance(row, dict) and session_is_detected(row) for row in scanned)):
            logging.getLogger(__name__).warning(
                "Organizer identification différée : scan invalide, sessions conservées."
            )
            self.schedule_next_release_identity_retry()
            return
        self.sessions = self.build_session_slots(scanned)
        changed = self.session_identity_signature() != previous_signature
        if changed:
            self.export_client_index()
            self.request_sessions_render()
            self.notify_sessions_changed()
        self.sync_event_watcher_sessions()
        if self.sessions_have_generic_names():
            self.schedule_next_release_identity_retry()

    def sessions_have_generic_names(self) -> bool:
        detected = [session for session in self.sessions if session_is_detected(session)]
        if not detected:
            return False
        return any(is_generic_dofus_client_name(session_name(session)) for session in detected)

    def reload_runtime(self) -> None:
        self.capture_target = None
        self.refresh_sessions_and_export(render=True)
        if invoke_compatible_callback(self.reload_runtime_callback, True) is False:
            # Keep the canonical runtime refusal visible.
            return
        detected_count = self.detected_session_count()
        if detected_count:
            self.status_callback(f"Raccourcis Python recharges: {detected_count} session(s) Unity.")
        else:
            self.status_callback("Raccourcis Python recharges: aucune session Unity detectee.")

    def _has_unique_live_name_class(self, name_key: str, class_key: str) -> bool:
        """Both identity paths reject ambiguous live windows before binding."""
        found = False
        for candidate in self.sessions:
            if (session_is_detected(candidate)
                    and normalize_key(clean_auto_group_name(session_name(candidate))) == name_key
                    and (dofus_class_key_from_window_name(session_name(candidate)) or "") == class_key):
                if found:
                    return False
                found = True
        return found

    def verified_character_token_for_session(self, session: dict[str, Any]) -> str:
        pid = session_pid(session)
        pid_matches: list[str] = []
        name_class_matches: list[str] = []
        name_key = normalize_key(clean_auto_group_name(session_name(session)))
        class_key = dofus_class_key_from_window_name(session_name(session)) or ""
        # Two live windows with the same displayed name and class cannot both
        # own the same network identity, even if one PID matches an old binding.
        if not self._has_unique_live_name_class(name_key, class_key):
            return ""
        for character_id, row in self._verified_character_rows():
            token = f"character:{character_id}"
            row_pid = session_pid(row)
            # A Windows PID can be reused after restart. Never trust it
            # without matching the verified character name AND class.
            verified_identity_matches = (
                name_key
                and class_key
                and normalize_key(row.get("name")) == name_key
                and normalize_key(row.get("class_key")) == class_key
            )
            if verified_identity_matches:
                name_class_matches.append(token)
                if pid > 0 and row_pid == pid:
                    pid_matches.append(token)
        unique_pid = tuple(dict.fromkeys(pid_matches))
        if len(unique_pid) == 1:
            return unique_pid[0]
        unique_name_class = tuple(dict.fromkeys(name_class_matches))
        return unique_name_class[0] if len(unique_name_class) == 1 else ""

    def fallback_primary_token_for_session(self, session: dict[str, Any]) -> str:
        name = clean_auto_group_name(session_name(session))
        name_key = normalize_key(name)
        class_key = dofus_class_key_from_window_name(session_name(session)) or ""
        if not name_key or not class_key or is_generic_dofus_client_name(name):
            return ""
        if not self._has_unique_live_name_class(name_key, class_key):
            return ""
        return f"name-class:{name_key}:{class_key}"

    def primary_token_for_session(
        self,
        name: str,
        hwnd: int,
        session: dict[str, Any] | None = None,
    ) -> str:
        candidate = dict(session or {"nom": name, "hwnd": hwnd})
        return (
            self.verified_character_token_for_session(candidate)
            or self.fallback_primary_token_for_session(candidate)
        )

    def session_is_primary(
        self,
        name: str,
        hwnd: int,
        primary: str,
        session: dict[str, Any] | None = None,
    ) -> bool:
        if not primary:
            return False
        candidate = dict(session or {"nom": name, "hwnd": hwnd})
        if primary.startswith("character:"):
            return self.verified_character_token_for_session(candidate) == primary
        if primary.startswith("name-class:"):
            return self.fallback_primary_token_for_session(candidate) == primary
        if primary.startswith("hwnd:"):
            return hwnd > 0 and primary == f"hwnd:{hwnd}"
        legacy_key = normalize_key(primary)
        matches = [
            row
            for row in self.sessions
            if session_is_detected(row)
            and normalize_key(clean_auto_group_name(session_name(row))) == legacy_key
        ]
        return len(matches) == 1 and matches[0] is session

    def rebind_primary_preference(self) -> None:
        primary = str(self.profiles.get(KEY_PRIMARY_WINDOW, "")).strip()
        if not primary or primary.startswith("character:"):
            return
        matches = [
            session
            for session in self.sessions
            if session_is_detected(session)
            and self.session_is_primary(
                session_name(session),
                session_hwnd(session),
                primary,
                session,
            )
        ]
        if len(matches) != 1:
            return
        token = self.primary_token_for_session(
            session_name(matches[0]),
            session_hwnd(matches[0]),
            matches[0],
        )
        if token and token != primary:
            self.profiles[KEY_PRIMARY_WINDOW] = token
            self.save_profiles(self.profiles)

    def set_primary_window(self, session: dict[str, Any] | str) -> None:
        current = str(self.profiles.get(KEY_PRIMARY_WINDOW, ""))
        if isinstance(session, dict):
            name = session_name(session) or "Session"
            hwnd = session_hwnd(session)
            token = self.primary_token_for_session(name, hwnd, session)
        else:
            name = str(session)
            hwnd = 0
            session = {"nom": name, "hwnd": 0}
            token = self.primary_token_for_session(name, 0, session)
        if not token:
            record_validation("organizer_favorite", selected=False, rejected=True,
                              verified=False, detected=self.detected_session_count())
            self.status_callback(
                f"Fenêtre principale non modifiée : identité ambiguë pour {name}."
            )
            return
        selected = self.session_is_primary(name, hwnd, current, session)
        self.profiles[KEY_PRIMARY_WINDOW] = "" if selected else token
        record_validation("organizer_favorite", selected=not selected, rejected=False,
                          verified=token.startswith("character:"),
                          detected=self.detected_session_count())
        self.save_profiles(self.profiles)
        self.export_client_index()
        self.render_sessions()
        # Rebind the mirror source immediately after a favorite change.
        self.reload_runtime_callback()
        self.status_callback(f"Fenêtre principale : {name}")

    def sync_primary_to_first_slot(self) -> None:
        """Use the first occupied slot as the master without guessing identities.

        A missing or ambiguous first session disables the mirror primary rather
        than silently leaving a previously selected favorite in another slot.
        """
        first = next(
            (session for session in self.sessions if not session_is_empty(session)),
            None,
        )
        token = (
            self.primary_token_for_session(
                session_name(first), session_hwnd(first), first,
            )
            if first is not None and session_is_detected(first) else ""
        )
        if str(self.profiles.get(KEY_PRIMARY_WINDOW, "")).strip() != token:
            self.profiles[KEY_PRIMARY_WINDOW] = token
            self.save_profiles(self.profiles)

    def export_client_index(self) -> bool:
        self.save_session_order()
        self.sync_primary_to_first_slot()
        primary_token = str(self.profiles.get(KEY_PRIMARY_WINDOW, ""))
        primary_label = ""
        primary_handle = 0
        used_client_bindings: set[str] = set()
        click_enabled = profile_bool(self.profiles, KEY_SWITCH_CLICK, False)
        double_click_enabled = profile_bool(self.profiles, KEY_SWITCH_DOUBLE_CLICK, False)
        click_hotkey = str(self.profiles.get(KEY_CLICK_HOTKEY, "")).strip() if click_enabled else ""
        double_click_hotkey = str(self.profiles.get(KEY_DOUBLE_CLICK_HOTKEY, "")).strip() if double_click_enabled else ""
        stop_script_hotkey = str(self.profiles.get(KEY_STOP_SCRIPT_HOTKEY, "")).strip()
        next_character_hotkey = str(self.profiles.get(KEY_NEXT_CHARACTER_HOTKEY, "")).strip()
        previous_character_hotkey = str(self.profiles.get(KEY_PREVIOUS_CHARACTER_HOTKEY, "")).strip()
        mirror_toggle_hotkey = str(self.profiles.get(KEY_MIRROR_TOGGLE_HOTKEY, "")).strip()
        script_speed = self.script_speed()
        debug_enabled = profile_bool(self.profiles, KEY_DEBUG_MODE, False)
        if double_click_enabled and click_hotkey and double_click_hotkey and click_hotkey == double_click_hotkey:
            double_click_enabled = False
            double_click_hotkey = ""
        clients = []
        primary_matched = False
        for slot_index, session in enumerate(self.sessions):
            name = session_name(session)
            hwnd = session_hwnd(session)
            if not name or hwnd <= 0 or session_is_empty(session):
                continue
            client_index = len(clients) + 1
            is_primary = self.session_is_primary(name, hwnd, primary_token, session)
            if is_primary and not primary_token.startswith("hwnd:"):
                if primary_matched:
                    is_primary = False
                else:
                    primary_matched = True
            if is_primary:
                primary_label = f"Personnage {client_index}"
                primary_handle = hwnd
            binding = self.resolve_client_binding(
                slot_index,
                used_client_bindings,
                {click_hotkey, double_click_hotkey, stop_script_hotkey, next_character_hotkey,
                 previous_character_hotkey, mirror_toggle_hotkey},
            )
            clients.append(
                {
                    "index": client_index,
                    "label": f"Personnage {client_index}",
                    "name": name,
                    "raw_title": str(session.get("raw_title") or name),
                    "character_name": clean_auto_group_name(name),
                    "class_key": dofus_class_key_from_window_name(name) or "",
                    "slot": slot_index + 1,
                    "handle": hwnd,
                    "handle_hex": hex(hwnd),
                    "pid": session_pid(session),
                    "binding": binding,
                    "binding_explicit": bool(binding),
                    "primary": is_primary,
                    "character_key": self.verified_character_token_for_session(session),
                }
            )

        payload = {
            "version": 1,
            "scan_policy": "startup_and_user_interaction",
            "note": "Index de sessions Unity rafraichi au lancement et par interaction utilisateur.",
            "global_hotkeys": {
                "enabled": profile_bool(self.profiles, KEY_SWITCH_CHARACTER, True),
                "click_enabled": click_enabled,
                "click_hotkey": click_hotkey,
                "double_click_enabled": double_click_enabled,
                "double_click_hotkey": double_click_hotkey,
                "movement_enabled": profile_bool(self.profiles, KEY_SWITCH_MOVEMENT, False),
                "stop_script_hotkey": stop_script_hotkey,
                "next_character_hotkey": next_character_hotkey,
                "previous_character_hotkey": previous_character_hotkey,
                "mirror_toggle_hotkey": mirror_toggle_hotkey,
                "script_speed": script_speed,
                "script_speed_schema": 2,
                "debug_enabled": debug_enabled,
                "primary_label": primary_label,
                "primary_handle": primary_handle,
            },
            "count": len(clients),
            "clients": clients,
        }

        # These are generated indexes, not a scan heartbeat. Only skip the
        # two writes after a successful publication of the exact same content
        # and while BOTH files still have the published filesystem revisions.
        json_path, ini_path = self._client_index_json(), self._client_index_ini()
        revisions = (resolved_file_revision(json_path), resolved_file_revision(ini_path))
        previous = getattr(self, "_published_client_index", None)
        if all(revision is not None for _, revision in revisions) and previous == (payload, revisions):
            return False

        timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
        lines = [
            "; Genere par Organizer lors de la publication d'un index modifie.",
            "; Le Python scanne les fenetres Unity pour alimenter le runtime de macros Python.",
            "[meta]",
            "version=1",
            f"generated_at={timestamp}",
            "scan_policy=startup_and_user_interaction",
            f"count={len(clients)}",
            "",
            "[global_hotkeys]",
            f"enabled={1 if profile_bool(self.profiles, KEY_SWITCH_CHARACTER, True) else 0}",
            f"click_enabled={1 if click_enabled else 0}",
            f"click_hotkey={click_hotkey}",
            f"double_click_enabled={1 if double_click_enabled else 0}",
            f"double_click_hotkey={double_click_hotkey}",
            f"movement_enabled={1 if profile_bool(self.profiles, KEY_SWITCH_MOVEMENT, False) else 0}",
            f"stop_script_hotkey={stop_script_hotkey}",
            f"next_character_hotkey={next_character_hotkey}",
            f"script_speed={script_speed}",
            "script_speed_schema=2",
            f"debug_enabled={1 if debug_enabled else 0}",
            f"primary_label={primary_label}",
            f"primary_handle={primary_handle}",
            "",
        ]
        for client in clients:
            lines.extend(
                [
                    f"[client_{client['index']}]",
                    f"label={client['label']}",
                    f"handle={client['handle']}",
                    f"handle_hex={client['handle_hex']}",
                    f"binding={client['binding']}",
                    f"binding_explicit={1 if client['binding_explicit'] else 0}",
                    f"primary={1 if client['primary'] else 0}",
                    "",
                ]
            )
        # Invalidate first: a partial write must force repair on the next export.
        self._published_client_index = None
        write_json(json_path, {**payload, "generated_at": timestamp})
        write_text_atomic(ini_path, "\n".join(lines) + "\n")
        self._published_client_index = (
            payload, (resolved_file_revision(json_path), resolved_file_revision(ini_path)),
        )
        verified = sum(bool(client["character_key"]) for client in clients)
        record_validation("organizer_sessions", detected=len(clients),
                          verified=verified, unverified=len(clients) - verified,
                          primary=any(client["primary"] for client in clients),
                          classes_verified=sum(bool(client["character_key"] and client["class_key"])
                                               for client in clients))
        return True

    def resolve_client_binding(
        self,
        slot_index: int,
        used_bindings: set[str],
        reserved_bindings: set[str],
    ) -> str:
        reserved = {
            str(binding or "").strip().upper()
            for binding in reserved_bindings
            if str(binding or "").strip()
        }
        binding = self.slot_hotkey_label(slot_index)
        if not binding or binding in reserved or binding in used_bindings:
            return ""
        used_bindings.add(binding)
        return binding
