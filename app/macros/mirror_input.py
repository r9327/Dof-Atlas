"""Bounded Unity-only sequential mirroring for discrete keyboard and wheel gestures.

No background PostMessage, long-held key replay, process injection or network
automation. Windows input is forwarded only after a native hook consumes the
physical event from the explicitly starred foreground DOFUS client.
"""
from __future__ import annotations

import math
from time import perf_counter
from typing import TYPE_CHECKING
from app.input.input_state import DeferredMirrorGesture, MirrorPointerContext

from app.macros.mirror_plan import is_dofus_unity_process
from app.windows.focus import activate_window
from app.windows.unity_windows import (
    client_point_from_ratio, client_to_screen, foreground_window,
)
from app.windows.clicks import current_cursor_pos, set_cursor_pos, send_screen_wheel

if TYPE_CHECKING:
    from app.core.runtime_state import AtlasRuntime


class MirrorInputMacro:
    def __init__(self, runtime: "AtlasRuntime") -> None:
        self.runtime = runtime

    def run_key(
        self, vk_code: int, source: int, handles: tuple[int, ...],
        *, expected_profile: object | None = None,
        deferred_gesture: DeferredMirrorGesture | None = None,
    ) -> bool:
        from app.input.hotkeys import MIRROR_DISCRETE_KEYS

        if type(vk_code) is not int or vk_code not in MIRROR_DISCRETE_KEYS:
            return False
        profile_at_dispatch = self.runtime.settings
        if (expected_profile is not None and profile_at_dispatch is not expected_profile):
            return False
        if deferred_gesture is not None and (
            type(deferred_gesture) is not DeferredMirrorGesture
            or type(deferred_gesture.context) is not MirrorPointerContext
            or deferred_gesture.kind != "key"
            or deferred_gesture.context.profile is not profile_at_dispatch
            or expected_profile is not profile_at_dispatch
            or deferred_gesture.context.handles != handles
            or deferred_gesture.context.source != source
            or deferred_gesture.payload != (vk_code,)
            or not self.runtime._deferred_mirror_is_current(deferred_gesture)
        ):
            return False
        # No native probes here: a bounded 2-8 HWND roster check is enough to
        # refuse an obsolete physical gesture before the hook consumes it.
        if not self._still_current(source, handles):
            return False
        dispatch_at = perf_counter()
        gesture_generation = self.runtime.input_state.mirror_gesture_generation()
        if deferred_gesture is not None:
            queue_age = self.runtime.input_state.deferred_mirror_queue_age(deferred_gesture)
            if queue_age is None:
                return False
            dispatch_at -= queue_age
        started = self.runtime._spawn_macro(
            "Miroir clavier",
            lambda: self._run(
                "key", vk_code, source, handles,
                profile_at_dispatch=profile_at_dispatch,
                dispatch_at=dispatch_at,
                **({"deferred_gesture": deferred_gesture} if deferred_gesture is not None else {}),
                **({"gesture_generation": gesture_generation} if type(gesture_generation) is int else {}),
            ),
        )
        # The native hook must pass through the physical key if a profile
        # reload happened during worker admission. The queued worker checks
        # this same generation again before touching Win32.
        return bool(
            started and not self.runtime.macro_lock.should_stop()
            and self.runtime.settings is profile_at_dispatch
            and self._still_current(source, handles)
        )

    def run_wheel(
        self, delta: int, horizontal: bool, x_ratio: float, y_ratio: float,
        source: int, handles: tuple[int, ...],
        *, expected_profile: object | None = None,
        deferred_gesture: DeferredMirrorGesture | None = None,
    ) -> bool:
        if (type(delta) is not int or delta == 0 or abs(delta) > 32767
                or type(horizontal) is not bool
                or any(type(v) not in (float, int)
                       or not 0 <= v <= 1
                       or (type(v) is float and not math.isfinite(v))
                       for v in (x_ratio, y_ratio))):
            return False
        profile_at_dispatch = self.runtime.settings
        if (expected_profile is not None and profile_at_dispatch is not expected_profile):
            return False
        if deferred_gesture is not None and (
            type(deferred_gesture) is not DeferredMirrorGesture
            or type(deferred_gesture.context) is not MirrorPointerContext
            or deferred_gesture.kind != "wheel"
            or deferred_gesture.context.profile is not profile_at_dispatch
            or expected_profile is not profile_at_dispatch
            or deferred_gesture.context.handles != handles
            or deferred_gesture.context.source != source
            or deferred_gesture.payload != (delta, horizontal, x_ratio, y_ratio)
            or not self.runtime._deferred_mirror_is_current(deferred_gesture)
        ):
            return False
        if not self._still_current(source, handles):
            return False
        dispatch_at = perf_counter()
        gesture_generation = self.runtime.input_state.mirror_gesture_generation()
        if deferred_gesture is not None:
            queue_age = self.runtime.input_state.deferred_mirror_queue_age(deferred_gesture)
            if queue_age is None:
                return False
            dispatch_at -= queue_age
        started = self.runtime._spawn_macro(
            "Miroir molette",
            lambda: self._run(
                "wheel", (delta, horizontal, x_ratio, y_ratio), source, handles,
                profile_at_dispatch=profile_at_dispatch,
                dispatch_at=dispatch_at,
                **({"deferred_gesture": deferred_gesture} if deferred_gesture is not None else {}),
                **({"gesture_generation": gesture_generation} if type(gesture_generation) is int else {}),
            ),
        )
        # Reject a newly obsolete wheel before the hook swallows its native
        # physical event; do not queue a stale follow-up for a new profile.
        return bool(
            started and not self.runtime.macro_lock.should_stop()
            and self.runtime.settings is profile_at_dispatch
            and self._still_current(source, handles)
        )

    def _still_current(self, source: int, handles: tuple[int, ...]) -> bool:
        """Cheap roster check; native DOFUS identity is validated separately.

        Do not treat True as authorization to send input. The worker must
        verify all processes at preflight and the recipient before each send.
        """
        settings = self.runtime.settings
        # A Stop/reload may temporarily detach the active Organizer profile.
        # Preserve native input without querying Win32 or raising from hooks.
        if (settings is None or getattr(settings, "macro_mode", None) != "mirror"
                or type(getattr(settings, "primary_handle", None)) is not int
                or settings.primary_handle != source):
            return False
        if (
            type(source) is not int
            or not isinstance(handles, tuple)
            or not 2 <= len(handles) <= 8
            or any(type(hwnd) is not int or not 0 < hwnd <= (2**64 - 1)
                   for hwnd in handles)
            or len(set(handles)) != len(handles)
            or handles[0] != source
        ):
            return False
        # This check runs for every recipient: compare the in-memory roster
        # without re-querying every Windows process O(n²) per gesture.
        # Native process identity is verified once for the whole roster at
        # dispatch, then for each recipient immediately before sending.
        clients = getattr(settings, "clients", None)
        if not isinstance(clients, (list, tuple)) or len(clients) != len(handles):
            return False
        # A malformed or concurrently replaced client record must not raise
        # from a hook callback, worker preflight, or emergency cleanup.
        live = tuple(getattr(c, "handle", None) for c in clients)
        # Python considers 202.0 == 202 and True == 1: never let a
        # non-Win32 roster alias authorize consuming a physical gesture.
        if any(type(hwnd) is not int or not 0 < hwnd <= (2**64 - 1)
               for hwnd in live):
            return False
        if source not in live:
            return False
        # Favorite-first is the dispatch order, not necessarily the saved
        # Organizer slot order. Do not invalidate a legitimate non-first star.
        expected = (source, *(hwnd for hwnd in live if hwnd != source))
        return expected == handles

    def _run(
        self, kind: str, payload: object, source: int, handles: tuple[int, ...],
        *, profile_at_dispatch: object | None = None,
        dispatch_at: float | None = None,
        deferred_gesture: DeferredMirrorGesture | None = None,
        gesture_generation: int | None = None,
    ) -> None:
        runtime = self.runtime
        initial_foreground = (runtime.input_state.deferred_mirror_expected_foreground(deferred_gesture)
                              if deferred_gesture is not None else source)

        def still_current() -> bool:
            return self._still_current(source, handles) and (
                deferred_gesture is None or runtime._deferred_mirror_is_current(deferred_gesture)
            ) and (
                gesture_generation is None
                or runtime.input_state.mirror_gesture_generation() == gesture_generation
            )

        pointer_context = None

        def target_pid_is_current(hwnd: int) -> bool:
            context = deferred_gesture.context if deferred_gesture is not None else pointer_context
            if context is None:
                return True
            from app.windows_embed import window_process_id
            try:
                pid = window_process_id(hwnd)
                return type(pid) is int and pid == dict(context.process_ids).get(hwnd)
            except (OSError, ValueError, TypeError, OverflowError):
                return False

        def target_process_is_current(hwnd: int) -> bool:
            return is_dofus_unity_process(hwnd) and target_pid_is_current(hwnd)


        def note_preflight_abort() -> None:
            # This worker accepted a physical key/wheel but never emitted it.
            # The UI status callback need not be persisted in the log file.
            runtime.logger.info(
                "Miroir %s: refus_avant_envoi=1 cibles=%s", kind, len(handles),
            )
        # A queued callback belongs to the profile that accepted the physical
        # gesture. Identical HWNDs after a reload are still a new generation.
        # Reject BEFORE cursor reads, process probes or focus changes.
        profile_at_start = runtime.settings
        if (profile_at_dispatch is not None
                and profile_at_start is not profile_at_dispatch):
            runtime.logger.warning(
                "Miroir %s annulé: profil Organizer remplacé avant worker.", kind,
            )
            runtime._emit_status(
                "Miroir non diffusé : profil Organizer modifié."
            )
            note_preflight_abort()
            return
        # Dispatch-to-worker gaps can mutate the same in-memory Organizer
        # profile. Refuse the old key/wheel before even reading the cursor,
        # not only when the settings object was replaced.
        if profile_at_dispatch is not None and not still_current():
            runtime.logger.warning(
                "Miroir %s annulé: favori ou roster modifié avant worker.", kind,
            )
            runtime._emit_status("Miroir non diffusé : profil Organizer modifié.")
            note_preflight_abort()
            return
        if runtime.macro_lock.should_stop():
            runtime.logger.info("Miroir %s annulé: Stop avant worker.", kind)
            runtime._emit_status("Miroir non diffusé : Stop urgence.")
            note_preflight_abort()
            return
        # A profile reload can detach timing configuration after the
        # gesture was admitted. Never let an uncaught attribute error
        # escape a background worker before it can report the cancellation.
        timings = getattr(profile_at_start, "timings", None)
        if timings is None:
            runtime.logger.warning(
                "Miroir %s annulé: paramètres Organizer indisponibles.", kind,
            )
            runtime._emit_status("Miroir non diffusé : paramètres Organizer absents.")
            note_preflight_abort()
            return
        # An input was physically consumed on the favorite when admitted.
        # If the user changed applications before the queued worker starts,
        # replaying it now would steal focus for a stale gesture.
        if profile_at_dispatch is not None:
            try:
                if foreground_window() != initial_foreground:
                    runtime.logger.info(
                        "Miroir %s annulé: source non active avant worker.", kind,
                    )
                    runtime._emit_status("Miroir non diffusé : focus source perdu.")
                    note_preflight_abort()
                    return
            except Exception:
                runtime.logger.exception(
                    "Miroir %s annulé: focus source illisible avant worker.", kind,
                )
                runtime._emit_status("Miroir non diffusé : focus source perdu.")
                note_preflight_abort()
                return
        start = perf_counter()
        last_emission_at: float | None = None
        delivered = 0
        send_samples_ms: list[float] = []
        focus_samples_ms: list[float] = []
        cursor = None
        focus_lost = False
        delivery_failed = False
        roster_verified = False
        last_activated_hwnd: int | None = None
        if kind == "wheel":
            try:
                cursor = current_cursor_pos()
            except Exception:
                runtime.logger.exception("Miroir molette: lecture curseur impossible.")
                runtime._emit_status(
                    f"Miroir Molette incomplet : 0/{len(handles)} fenêtres."
                )
                note_preflight_abort()
                return
        # Keyboard-only replay never moves the pointer. Blocking the real
        # mouse here discards user clicks throughout the 2–8 client fan-out.
        # Wheel replay does move the pointer and needs the native guard.
        mouse_blocked = False
        pointer_snapshot = None
        mouse_block_started_at: float | None = None
        pointer_collision = False
        pointer_probe_failed = False

        def pointer_interrupted() -> bool:
            nonlocal pointer_probe_failed
            if kind != "wheel" or not mouse_blocked:
                return False
            try:
                check = getattr(runtime.input_state, "mouse_block_interrupted", None)
                return bool(callable(check) and check() is True)
            except Exception:
                # Fail closed: never send another wheel tick into a window
                # when the safety latch cannot be read. Keep the error
                # distinct from a genuinely intercepted native gesture.
                pointer_probe_failed = True
                return True

        try:
            if (runtime.settings is not profile_at_start
                    or not still_current()):
                runtime.logger.warning("Miroir %s annulé: profil, favori ou sessions modifiés.", kind)
                return
            # Fail closed before the first emission if ANY configured HWND
            # has become an unrelated process. Avoid partial delivery caused
            # by a foreign/stale handle discovered halfway through a gesture.
            if not all(
                not runtime.macro_lock.should_stop()
                and target_process_is_current(hwnd)
                for hwnd in handles
            ):
                if runtime.macro_lock.should_stop():
                    runtime.logger.info(
                        "Miroir %s annulé: Stop pendant le contrôle des clients.", kind,
                    )
                else:
                    runtime.logger.warning("Miroir %s annulé: roster non DOFUS.", kind)
                return
            roster_verified = True
            if runtime.settings is not profile_at_start:
                runtime.logger.warning("Miroir %s annulé: profil remplacé pendant le contrôle des clients.", kind)
                return
            if runtime.macro_lock.should_stop():
                runtime.logger.info("Miroir %s annulé: Stop pendant le contrôle des clients.", kind)
                return
            # A native process probe may yield to a browser or a different
            # game. Verify the original source is still foreground BEFORE
            # activating a target or blocking the physical pointer.
            if profile_at_dispatch is not None:
                try:
                    if foreground_window() != initial_foreground:
                        focus_lost = True
                        runtime.logger.warning(
                            "Miroir %s annulé: source perdue pendant preflight.", kind,
                        )
                        return
                except Exception:
                    focus_lost = True
                    runtime.logger.exception(
                        "Miroir %s annulé: focus source illisible après preflight.", kind,
                    )
                    return
            # Authenticate the entire roster before taking a mouse block.
            # This keeps slow Win32 process probes outside the blocked interval.
            if kind == "wheel":
                from app.macros.mirror_plan import mirror_pointer_context
                pointer_context = mirror_pointer_context(profile_at_start, source, handles)
                if pointer_context is None:
                    runtime.input_state.begin_mouse_block("Miroir molette")
                else:
                    runtime.input_state.begin_mouse_block(
                        "Miroir molette", mirror_context=pointer_context, mirror_generation=gesture_generation,
                    )
                if pointer_context is not None:
                    runtime.input_state.set_mirror_pointer_target(initial_foreground)
                    pointer_snapshot = runtime.input_state.mirror_pointer_snapshot()
                mouse_blocked = True
                mouse_block_started_at = perf_counter()
            for index, hwnd in enumerate(handles):
                if pointer_interrupted():
                    delivery_failed = True
                    runtime.logger.warning(
                        "Miroir molette interrompu: geste physique sous blocage souris.",
                    )
                    break
                if (runtime.macro_lock.should_stop()
                        or runtime.settings is not profile_at_start
                        or not still_current()):
                    break
                if not target_process_is_current(hwnd):
                    # A validated roster can change identity during fan-out.
                    # Never restore cursor/focus on a partial unsafe delivery.
                    delivery_failed = True
                    runtime.logger.warning("Miroir %s: HWND non DOFUS, annulation.", kind)
                    break
                # Native identity probes can yield even with no settle delay.
                # Check AFTER those probes, before activating the next client,
                # so a user focus change aborts instead of being overwritten.
                expected_foreground = last_activated_hwnd
                if expected_foreground is None and profile_at_dispatch is not None:
                    expected_foreground = initial_foreground
                if expected_foreground is not None:
                    try:
                        if foreground_window() != expected_foreground:
                            focus_lost = True
                            runtime.logger.warning(
                                "Miroir %s: focus utilisateur changé entre cibles.",
                                kind,
                            )
                            break
                    except Exception:
                        focus_lost = True
                        runtime.logger.exception(
                            "Miroir %s: focus illisible entre cibles.", kind,
                        )
                        break
                focus_started_at = perf_counter()
                try:
                    # Only skip a no-op settle if the source is STILL
                    # foreground at native activation time, not merely
                    # when the gesture was admitted on the hook thread.
                    activated = activate_window(
                        hwnd, timings.switch_background_pre_click_ms,
                        timings.activate_attempts, timings.activate_retry_ms,
                        runtime.logger, "Miroir " + kind,
                        prefer_direct=getattr(profile_at_start, "script_speed", "") == "instantane",
                        skip_settle_if_active=(index == 0 and hwnd == source),
                        should_stop=lambda: (
                            runtime.macro_lock.should_stop()
                            or pointer_interrupted()
                            or runtime.settings is not profile_at_start
                            or not still_current()
                        ),
                    )
                except Exception:
                    focus_lost = True
                    runtime.logger.exception(
                        "Miroir %s: exception pendant activation hwnd=%s.", kind, hwnd,
                    )
                    break
                finally:
                    focus_samples_ms.append((perf_counter() - focus_started_at) * 1000.0)
                if not activated:
                    # Do not force the previous favorite back when the user
                    # may have intentionally switched to another application.
                    focus_lost = True
                    runtime.logger.warning("Miroir %s: activation non confirmée hwnd=%s.", kind, hwnd)
                    break
                if runtime.macro_lock.should_stop():
                    break
                if pointer_interrupted():
                    delivery_failed = True
                    runtime.logger.warning(
                        "Miroir molette interrompu: geste physique pendant activation hwnd=%s.",
                        hwnd,
                    )
                    break
                # Activation may run callbacks or release the GIL. Recheck the
                # exact roster and Win32 process identity AFTER focus changes,
                # not only before activating the target.
                if (runtime.settings is not profile_at_start
                        or not still_current()):
                    delivery_failed = True
                    runtime.logger.warning(
                        "Miroir %s: favori ou roster changé après activation hwnd=%s.",
                        kind, hwnd,
                    )
                    break
                if not target_process_is_current(hwnd):
                    delivery_failed = True
                    runtime.logger.warning(
                        "Miroir %s: processus DOFUS remplacé après activation hwnd=%s.",
                        kind, hwnd,
                    )
                    break
                # The native identity probe can yield to another window.
                # Make foreground the LAST Win32 check before input.
                try:
                    foreground_confirmed = foreground_window() == hwnd
                except Exception:
                    focus_lost = True
                    runtime.logger.exception(
                        "Miroir %s: focus illisible avant envoi hwnd=%s.", kind, hwnd,
                    )
                    break
                if not foreground_confirmed:
                    focus_lost = True
                    runtime.logger.warning("Miroir %s: focus volé avant envoi hwnd=%s.", kind, hwnd)
                    break
                last_activated_hwnd = hwnd
                if pointer_snapshot is not None:
                    runtime.input_state.set_mirror_pointer_target(hwnd)
                if runtime.macro_lock.should_stop():
                    break
                if pointer_interrupted():
                    delivery_failed = True
                    runtime.logger.warning(
                        "Miroir molette interrompu: geste physique avant émission hwnd=%s.",
                        hwnd,
                    )
                    break
                try:
                    sent_at = perf_counter()
                    if kind == "key":
                        from app.macros.input_tools import key_down, key_up
                        vk = int(payload)
                        # The final foreground probe can yield to Stop,
                        # reload or another native gesture. Recheck pure
                        # ownership after it, immediately before KEYDOWN.
                        if runtime.settings is not profile_at_start or not still_current():
                            delivery_failed = True
                            break
                        # Only a successful DOWN owns a matching synthetic
                        # UP. If Windows refused DOWN, an orphaned UP could
                        # affect a different foreground application.
                        key_down(vk)
                        try:
                            runtime.macro_lock.wait(
                                min(40, max(10, timings.switch_click_down_ms))
                            )
                        finally:
                            try:
                                key_up(vk)
                            except OSError:
                                # A refused KEYUP can leave the synthetic key
                                # logically held across clients. Retry once
                                # without changing focus or starting a worker.
                                # Diagnostics must not persist the actual
                                # physical key captured from the user.
                                try:
                                    runtime.logger.warning(
                                        "Miroir clavier: relâchement refusé, tentative de secours."
                                    )
                                except Exception:
                                    # Logging is not allowed to skip the only
                                    # remaining synthetic KEYUP attempt.
                                    pass
                                key_up(vk)
                    else:
                        delta, horizontal, xr, yr = payload
                        point = client_point_from_ratio(hwnd, xr, yr)
                        screen = client_to_screen(hwnd, *point) if point is not None else None
                        if screen is None:
                            delivery_failed = True
                            runtime.logger.warning("Miroir molette: coordonnées indisponibles.")
                            break
                        runtime.synthetic_guard.begin(200)
                        try:
                            set_cursor_pos(*screen)
                            # Cursor motion can activate a different window on
                            # some desktop configurations. Verify again before
                            # dispatching the physical wheel gesture.
                            # Cursor movement can invoke native hooks and user
                            # actions; never emit a wheel tick on a stale
                            # favorite, changed roster or stopped worker.
                            if runtime.macro_lock.should_stop():
                                break
                            if pointer_interrupted():
                                delivery_failed = True
                                runtime.logger.warning(
                                    "Miroir molette interrompu: geste physique avant SendInput hwnd=%s.",
                                    hwnd,
                                )
                                break
                            if (runtime.settings is not profile_at_start
                                    or not still_current()):
                                delivery_failed = True
                                runtime.logger.warning(
                                    "Miroir molette: roster changé après déplacement hwnd=%s.", hwnd,
                                )
                                break
                            if not target_process_is_current(hwnd):
                                delivery_failed = True
                                runtime.logger.warning(
                                    "Miroir molette: processus remplacé après déplacement hwnd=%s.", hwnd,
                                )
                                break
                            # Final focus check occurs AFTER identity/roster
                            # validation and immediately before SendInput.
                            try:
                                foreground_confirmed = foreground_window() == hwnd
                            except Exception:
                                focus_lost = True
                                runtime.logger.exception(
                                    "Miroir molette: focus illisible après déplacement hwnd=%s.", hwnd,
                                )
                                break
                            if not foreground_confirmed:
                                focus_lost = True
                                runtime.logger.warning(
                                    "Miroir molette: focus volé après déplacement hwnd=%s.", hwnd,
                                )
                                break
                            if runtime.macro_lock.should_stop():
                                break
                            if pointer_interrupted():
                                delivery_failed = True
                                break
                            if runtime.settings is not profile_at_start or not still_current():
                                delivery_failed = True
                                break
                            if not send_screen_wheel(delta, horizontal=horizontal):
                                delivery_failed = True
                                runtime.logger.warning("Miroir molette: SendInput refusé.")
                                break
                        finally:
                            runtime.synthetic_guard.end(120)
                    delivered += 1
                    # Count a completed physical emission even if the
                    # pointer collision occurs immediately after SendInput.
                    # The collision still aborts the remaining recipients.
                    last_emission_at = perf_counter()
                    send_samples_ms.append((last_emission_at - sent_at) * 1000.0)
                    if pointer_interrupted():
                        delivery_failed = True
                        runtime.logger.warning(
                            "Miroir molette interrompu: geste physique après envoi hwnd=%s.",
                            hwnd,
                        )
                        break
                except Exception:
                    delivery_failed = True
                    runtime.logger.exception("Miroir %s: échec SendInput.", kind)
                    break
                # The final recipient does not need a client-switch gap.
                if index < len(handles) - 1:
                    settle_ms = max(0, timings.switch_client_settle_ms)
                    if kind == "wheel":
                        interrupted_wait = runtime.macro_lock.wait(
                            settle_ms, interrupted=pointer_interrupted,
                        )
                    else:
                        interrupted_wait = runtime.macro_lock.wait(settle_ms)
                    if interrupted_wait:
                        if kind == "wheel" and pointer_interrupted():
                            delivery_failed = True
                        break
        finally:
            # Wheel-only block stays active during cursor/focus restoration.
            # Keyboard never acquires the physical mouse block.
            try:
                # A fully sent command does not authorize taking focus or
                # moving the pointer after the user has switched apps.
                # This is one O(1) native probe per completed worker.
                user_focus_changed = False
                if (
                    roster_verified and not focus_lost and not delivery_failed
                    and not runtime.macro_lock.should_stop()
                    and not pointer_interrupted()
                    and last_activated_hwnd is not None
                ):
                    try:
                        if foreground_window() != last_activated_hwnd:
                            user_focus_changed = True
                            runtime.logger.info(
                                "Miroir %s: restauration ignorée, focus utilisateur changé.",
                                kind,
                            )
                    except Exception:
                        user_focus_changed = True
                        runtime.logger.exception(
                            "Miroir %s: focus non vérifiable avant restauration.", kind,
                        )
                # Stop, failed SendInput or a stolen focus must not move the
                # user's pointer after the macro has relinquished control.
                if (
                    cursor is not None and roster_verified
                    and not user_focus_changed
                    and not focus_lost and not delivery_failed
                    and not runtime.macro_lock.should_stop()
                    and not pointer_interrupted()
                    and runtime.settings is profile_at_start
                    and still_current()
                ):
                    try:
                        set_cursor_pos(*cursor)
                        # A cursor restoration can itself dispatch a desktop
                        # hook, so never restore favorite without checking
                        # foreground once more after the pointer moves.
                        if foreground_window() != last_activated_hwnd:
                            user_focus_changed = True
                            runtime.logger.info(
                                "Miroir %s: retour au favori ignoré, focus changé après curseur.",
                                kind,
                            )
                    except Exception:
                        user_focus_changed = True
                        runtime.logger.exception(
                            "Miroir molette: restauration curseur impossible."
                        )
                # A changed favorite must not be activated as a side effect of
                # aborting the original gesture (same policy as mouse clicks).
                if (roster_verified and not user_focus_changed
                        and not focus_lost and not delivery_failed
                        and not runtime.macro_lock.should_stop()
                        and not pointer_interrupted()
                        and runtime.settings is profile_at_start
                        and still_current()
                        and target_process_is_current(source)
                        # Native process checks can invoke hooks or release the
                        # GIL. A changed favorite, roster, mode or Stop must
                        # never restore a different client's foreground.
                        and runtime.settings is profile_at_start
                        and still_current()
                        and not runtime.macro_lock.should_stop()):
                    try:
                        runtime.switch_character.restore_preferred_client("Miroir " + kind)
                    except Exception:
                        runtime.logger.exception("Miroir %s: retour au favori impossible.", kind)
            finally:
                if mouse_blocked:
                    # Preserve the collision reason before releasing the
                    # lease, which resets the per-worker interruption flag.
                    pointer_collision = pointer_interrupted()
                    # Release the physical pointer before diagnostics: a
                    # slow logger must not extend the saturation window.
                    runtime.input_state.end_mouse_block()
                    # The low-level hook can observe a new gesture right
                    # before the release lock is acquired. Use the atomic
                    # per-worker release snapshot to preserve that evidence.
                    if runtime.input_state.last_release_interrupted() is True:
                        pointer_collision = True
                    handoff_owner = deferred_gesture if deferred_gesture is not None else pointer_snapshot
                    if handoff_owner is not None:
                        runtime._handoff_deferred_mirror_focus(
                            handoff_owner, (source, last_activated_hwnd),
                            successful=(delivered == len(handles) and not delivery_failed
                                        and not focus_lost and not pointer_collision
                                        and still_current()),
                        )
                    blocked_count = runtime.input_state.last_release_blocked_count()
                    if type(blocked_count) is int and blocked_count > 0:
                        try:
                            runtime.logger.info(
                                "Miroir molette collisions_physiques=%s cibles=%s",
                                blocked_count, len(handles),
                            )
                        except Exception:
                            # Failure of diagnostics cannot mask the lost
                            # physical gesture or strand worker teardown.
                            pass
                    if mouse_block_started_at is not None:
                        runtime.logger.info(
                            "Miroir molette blocage_souris_ms=%.2f cibles=%s",
                            max(0.0, (perf_counter() - mouse_block_started_at) * 1000.0),
                            len(handles),
                        )
            if kind == "key" and deferred_gesture is not None:
                runtime._handoff_deferred_mirror_focus(
                    deferred_gesture, (source, last_activated_hwnd),
                    successful=(delivered == len(handles) and not delivery_failed
                                and not focus_lost and still_current()),
                )
            from app.macros.mirror_plan import mirror_latency_percentiles_ms

            latency = mirror_latency_percentiles_ms(send_samples_ms)
            focus_latency = mirror_latency_percentiles_ms(focus_samples_ms)
            worker_total_ms = (perf_counter() - start) * 1000.0
            if dispatch_at is not None:
                # This measures scheduler start and last successful SendInput
                # issuance, NOT the observed Unity response. A refused/preflight
                # gesture has no last emission and must say NOT_MEASURED.
                runtime.logger.info(
                    "Miroir %s: dispatch_to_worker_ms=%.2f "
                    "dispatch_to_last_emit_ms=%s cibles=%s (envoi, pas rendu Unity)",
                    kind, max(0.0, (start - dispatch_at) * 1000.0),
                    (f"{max(0.0, (last_emission_at - dispatch_at) * 1000.0):.2f}"
                     if last_emission_at is not None else "NOT_MEASURED"),
                    len(handles),
                )
            label = "Clavier" if kind == "key" else "Molette"
            # A completed SendInput count is still valid when Organizer
            # changes just after the last key/wheel, but it is not a fully
            # completed gesture under the original profile generation.
            # Keep both facts visible without claiming Unity received input.
            if pointer_collision:
                reason = (
                    "contrôle souris indisponible" if pointer_probe_failed
                    else "geste physique intercepté"
                )
                outcome = "interrupted"
                message = (
                    f"Miroir {label} interrompu : {delivered}/{len(handles)} "
                    f"fenêtres ({reason})."
                )
            elif delivered != len(handles) or runtime.macro_lock.should_stop():
                outcome = "partial"
                message = f"Miroir {label} incomplet : {delivered}/{len(handles)} fenêtres."
            elif (runtime.settings is not profile_at_start
                  or not still_current()):
                outcome = "partial"
                message = (
                    f"Miroir {label} : {delivered}/{len(handles)} fenêtres "
                    "(profil modifié après envoi)."
                )
            else:
                outcome = "complete"
                message = f"Miroir {label} : {delivered}/{len(handles)} fenêtres."
            runtime.logger.info(
                "Miroir %s: envoyés=%s/%s worker_total_ms=%.2f outcome=%s "
                "delivery_step_ms=%s focus_activation_ms=%s",
                kind, delivered, len(handles), worker_total_ms, outcome,
                latency if latency is not None else "NOT_MEASURED",
                focus_latency if focus_latency is not None else "NOT_MEASURED",
            )
            runtime._emit_status(message)
