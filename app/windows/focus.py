from __future__ import annotations

import ctypes
import os
from logging import Logger
from typing import Callable

from app.windows.timing import wait_ms
from app.windows.unity_windows import foreground_window, is_unity_window


def activate_window(
    hwnd: int,
    settle_ms: int,
    attempts: int,
    retry_ms: int,
    logger: Logger,
    action_label: str,
    should_stop: Callable[[], bool] | None = None,
    *, skip_settle_if_active: bool = False, own_window: bool = False,
    prefer_direct: bool = False,
) -> bool:
    if os.name != "nt" or not hwnd:
        return False
    # Stop is authoritative before importing pywin32, checking windows or
    # changing foreground. A currently active HWND is not an exception.
    if should_stop is not None and should_stop():
        logger.info("%s activation stoppee avant preflight hwnd=%s", action_label, hwnd)
        return False
    try:
        import win32con
        import win32gui
        import win32api
        import win32process
    except Exception:
        logger.error("%s activation impossible: pywin32 introuvable.", action_label)
        return False

    if own_window:
        try:
            if int(win32process.GetWindowThreadProcessId(int(hwnd))[1]) != os.getpid():
                return False
        except (OSError, ValueError, TypeError, win32api.error):
            return False
    elif not is_unity_window(hwnd):
        logger.info("%s activation impossible: cible non Unity hwnd=%s", action_label, hwnd)
        return False

    def attach_threads() -> list[tuple[int, int]]:
        current_thread = int(win32api.GetCurrentThreadId())
        try:
            target_thread = int(win32process.GetWindowThreadProcessId(int(hwnd))[0])
        except Exception:
            target_thread = 0
        try:
            foreground = int(win32gui.GetForegroundWindow() or 0)
            foreground_thread = (
                int(win32process.GetWindowThreadProcessId(foreground)[0])
                if foreground
                else 0
            )
        except Exception:
            foreground_thread = 0

        attached: list[tuple[int, int]] = []
        seen: set[tuple[int, int]] = set()
        for source_thread, target in (
            (current_thread, target_thread),
            (current_thread, foreground_thread),
            (foreground_thread, target_thread),
        ):
            if (
                source_thread <= 0
                or target <= 0
                or source_thread == target
            ):
                continue
            pair = (source_thread, target)
            if pair in seen:
                continue
            seen.add(pair)
            try:
                win32process.AttachThreadInput(source_thread, target, True)
                attached.append(pair)
            except Exception as exc:
                logger.debug(
                    "%s activation attach thread echec: source=%s cible=%s error=%s",
                    action_label,
                    source_thread,
                    target,
                    exc,
                )
        return attached

    def detach_threads(attached: list[tuple[int, int]]) -> None:
        for source_thread, target_thread in reversed(attached):
            try:
                win32process.AttachThreadInput(
                    source_thread,
                    target_thread,
                    False,
                )
            except Exception as exc:
                logger.debug(
                    "%s activation detach thread echec: source=%s cible=%s error=%s",
                    action_label,
                    source_thread,
                    target_thread,
                    exc,
                )

    try:
        hwnd = int(hwnd)
        # Both normal/fast Organizer profiles use at most eight retries.
        # Bound corrupted/oversized values instead of looping indefinitely.
        attempt_count = max(1, min(8, int(attempts)))
        settle_ms = max(0, int(settle_ms))
        retry_ms = max(0, int(retry_ms))
    except (TypeError, ValueError, OverflowError):
        # A corrupted timing profile must not tear down a macro worker
        # outside its cancellable SendInput/Stop cleanup path.
        logger.warning(
            "%s activation refusee: temporisations ou hwnd invalides.", action_label,
        )
        return False

    # Normal/fast profiles are below 30 ms. A finite but corrupt timer could
    # otherwise hold a blocked macro for hours, especially at eight clients.
    # Refuse clearly invalid settings instead of silently changing timings.
    if settle_ms > 1000 or retry_ms > 1000:
        logger.warning(
            "%s activation refusee: temporisation excessive settle=%s retry=%s.",
            action_label, settle_ms, retry_ms,
        )
        return False

    try:
        if not win32gui.IsWindow(hwnd):
            logger.info(
                "%s activation impossible: fenetre absente hwnd=%s",
                action_label,
                hwnd,
            )
            return False
    except Exception:
        return False

    if foreground_window() == hwnd:
        # Opt-in for callers that need only a *window-switch* settle.
        # No switch happened: avoid an unnecessary delay, but still
        # recheck Stop and foreground before confirming activation.
        if settle_ms > 0 and not skip_settle_if_active and wait_ms(settle_ms, should_stop):
            return False
        # The user can focus a different app during Unity's settle delay,
        # even when the target was foreground at the first native probe.
        # Do not report success on an obsolete foreground snapshot.
        if should_stop is not None and should_stop():
            return False
        return foreground_window() == hwnd

    # Instantané can avoid cross-thread attachment and z-order changes when
    # Windows grants direct foreground activation. Refusal keeps the full
    # bounded fallback below; no native success is assumed.
    if prefer_direct:
        if should_stop is not None and should_stop():
            return False
        try:
            iconic = win32gui.IsIconic(hwnd)
        except Exception:
            iconic = True
        if not iconic:
            if should_stop is not None and should_stop():
                return False
            try:
                win32gui.SetForegroundWindow(hwnd)
            except Exception as exc:
                logger.debug("%s activation directe refusée: %s", action_label, exc)
            if should_stop is not None and should_stop():
                return False
            if foreground_window() == hwnd:
                if settle_ms > 0 and wait_ms(settle_ms, should_stop):
                    return False
                if should_stop is not None and should_stop():
                    return False
                return foreground_window() == hwnd

    for attempt in range(attempt_count):
        if should_stop is not None and should_stop():
            logger.info(
                "%s activation stoppee avant tentative hwnd=%s",
                action_label,
                hwnd,
            )
            return False

        attached: list[tuple[int, int]] = []
        try:
            try:
                ctypes.windll.user32.AllowSetForegroundWindow(-1)
            except Exception as exc:
                logger.debug(
                    "%s activation AllowSetForegroundWindow indisponible: %s",
                    action_label,
                    exc,
                )

            attached = attach_threads()
            # This pre-activation check matters on a slow desktop: the
            # emergency Stop may arrive while AttachThreadInput is running.
            # The surrounding finally must detach even on early return.
            if should_stop is not None and should_stop():
                logger.info(
                    "%s activation stoppee avant manipulation hwnd=%s",
                    action_label, hwnd,
                )
                return False

            if win32gui.IsIconic(hwnd):
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            else:
                win32gui.ShowWindow(hwnd, win32con.SW_SHOW)

            if should_stop is not None and should_stop():
                logger.info(
                    "%s activation stoppee apres ShowWindow hwnd=%s",
                    action_label, hwnd,
                )
                return False

            win32gui.BringWindowToTop(hwnd)
            if should_stop is not None and should_stop():
                logger.info(
                    "%s activation stoppee apres BringWindowToTop hwnd=%s",
                    action_label, hwnd,
                )
                return False

            win32gui.SetWindowPos(
                hwnd,
                win32con.HWND_TOP,
                0,
                0,
                0,
                0,
                win32con.SWP_NOMOVE
                | win32con.SWP_NOSIZE
                | win32con.SWP_SHOWWINDOW,
            )

            # ShowWindow/SetWindowPos can yield to an emergency Stop. Do not
            # initiate a new foreground change once the owner cancelled.
            if should_stop is not None and should_stop():
                logger.info(
                    "%s activation stoppee avant foreground hwnd=%s",
                    action_label, hwnd,
                )
                return False

            try:
                win32gui.SetActiveWindow(hwnd)
            except Exception as exc:
                logger.debug(
                    "%s activation SetActiveWindow echec tentative=%s error=%s",
                    action_label,
                    attempt + 1,
                    exc,
                )

            if should_stop is not None and should_stop():
                logger.info(
                    "%s activation stoppee apres SetActiveWindow hwnd=%s",
                    action_label, hwnd,
                )
                return False

            try:
                win32gui.SetForegroundWindow(hwnd)
            except Exception as exc:
                # A normal Windows focus refusal must not skip the final
                # bounded TOPMOST fallback.
                logger.debug(
                    "%s activation SetForegroundWindow refusée tentative=%s error=%s",
                    action_label, attempt + 1, exc,
                )

            # A cancelled action must not issue an additional SetFocus after
            # SetForegroundWindow yields to another desktop thread.
            if should_stop is not None and should_stop():
                logger.info(
                    "%s activation stoppee avant SetFocus hwnd=%s",
                    action_label, hwnd,
                )
                return False

            try:
                win32gui.SetFocus(hwnd)
            except Exception as exc:
                logger.debug(
                    "%s activation SetFocus echec tentative=%s error=%s",
                    action_label,
                    attempt + 1,
                    exc,
                )

            # Dernier recours bref. La fenetre est immediatement retiree du
            # mode topmost pour ne jamais rester au-dessus des autres applis.
            if (
                attempt == attempt_count - 1
                and foreground_window() != hwnd
            ):
                # The final TOPMOST/not-TOPMOST fallback must not override
                # an emergency Stop that arrived during the native attempt.
                if should_stop is not None and should_stop():
                    logger.info(
                        "%s activation stoppee avant topmost hwnd=%s",
                        action_label, hwnd,
                    )
                    return False
                flags = (
                    win32con.SWP_NOMOVE
                    | win32con.SWP_NOSIZE
                    | win32con.SWP_SHOWWINDOW
                )
                try:
                    win32gui.SetWindowPos(
                        hwnd, win32con.HWND_TOPMOST,
                        0, 0, 0, 0, flags,
                    )
                finally:
                    # Even a raised SetWindowPos may have partially applied
                    # TOPMOST. Always attempt NOTOPMOST before leaving the
                    # worker, including on Stop or a native API exception.
                    try:
                        win32gui.SetWindowPos(
                            hwnd, win32con.HWND_NOTOPMOST,
                            0, 0, 0, 0, flags,
                        )
                    except Exception:
                        logger.exception(
                            "%s: retrait topmost echec hwnd=%s, nouvel essai.",
                            action_label, hwnd,
                        )
                        # Exactly one bounded retry; if it fails too the
                        # outer handler refuses the final foreground step.
                        try:
                            win32gui.SetWindowPos(
                                hwnd, win32con.HWND_NOTOPMOST,
                                0, 0, 0, 0, flags,
                            )
                        except Exception:
                            logger.error(
                                "%s: fenetre potentiellement bloquee topmost hwnd=%s.",
                                action_label, hwnd,
                            )
                            raise
                if should_stop is not None and should_stop():
                    logger.info(
                        "%s activation stoppee apres topmost hwnd=%s",
                        action_label, hwnd,
                    )
                    return False
                win32gui.SetForegroundWindow(hwnd)
        except Exception as exc:
            logger.debug(
                "%s activation tentative=%s erreur=%s",
                action_label,
                attempt + 1,
                exc,
            )
        finally:
            detach_threads(attached)

        if settle_ms > 0 and wait_ms(settle_ms, should_stop):
            logger.info(
                "%s activation stoppee pendant settle hwnd=%s",
                action_label,
                hwnd,
            )
            return False

        foreground = foreground_window()
        if foreground == hwnd:
            # Stop can arrive after SetForegroundWindow succeeds but before
            # this worker is allowed to send any virtual input. Don't certify
            # an activation that the owner already cancelled.
            if should_stop is not None and should_stop():
                logger.info(
                    "%s activation stoppee apres tentative hwnd=%s", action_label, hwnd,
                )
                return False
            logger.debug(
                "%s activation reussie hwnd=%s tentative=%s/%s",
                action_label,
                hwnd,
                attempt + 1,
                attempt_count,
            )
            return True

        logger.debug(
            "%s activation non confirmee hwnd=%s foreground=%s tentative=%s/%s",
            action_label,
            hwnd,
            foreground,
            attempt + 1,
            attempt_count,
        )

        if (
            attempt < attempt_count - 1
            and retry_ms > 0
            and wait_ms(retry_ms, should_stop)
        ):
            logger.info(
                "%s activation stoppee pendant retry hwnd=%s",
                action_label,
                hwnd,
            )
            return False

    logger.info(
        "%s activation echec hwnd=%s foreground=%s",
        action_label,
        hwnd,
        foreground_window(),
    )
    return False
