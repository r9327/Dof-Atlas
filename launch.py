"""Run Organizer from a source checkout or a frozen Windows distribution."""

from __future__ import annotations

import argparse
import logging
import os
import shutil
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from typing import TYPE_CHECKING
from time import perf_counter, process_time

_PYTHON_STARTED = perf_counter()

from PySide6.QtCore import QTimer
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QMessageBox,
    QVBoxLayout,
)

if TYPE_CHECKING:
    from app.core.runtime_state import AtlasRuntime


class OrganizerWindow(QMainWindow):
    """Connect the existing Organizer surface to its Windows runtime."""

    def __init__(self) -> None:
        super().__init__()
        from app.pages.organizer_page import OrganizerPage
        from app.ui.unity_skin import UnityBackdrop

        self.runtime: AtlasRuntime | None = None
        self.closing = False
        self.refreshing = False
        self._reconfiguring = False
        self.roster: tuple[tuple[int, str, int, int], ...] = ()
        self.setWindowTitle("Organizer")
        self.resize(1200, 520)
        self.setMinimumSize(420, 400)
        surface = UnityBackdrop()
        layout = QVBoxLayout(surface)
        layout.setContentsMargins(0, 0, 0, 0)
        self.page = OrganizerPage(
            self.set_status,
            lambda force_restart=False: self.reload_runtime(force_restart, refresh=False),
            self.stop_runtime,
            self.launch_auto_group,
            self.launch_travel,
            sessions_changed_callback=self.sessions_changed,
            next_character_callback=self.next_character,
            previous_character_callback=self.previous_character,
            mirror_arm_callback=self.toggle_mirror,
            radial_activate_callback=self.activate_radial_client,
        )
        layout.addWidget(self.page)
        self.setCentralWidget(surface)
        self.set_status("En attente de fenêtres DOFUS.")

    def set_status(self, message: str) -> None:
        self.statusBar().showMessage(message)

    def update_runtime_badge(self, connected: bool) -> None:
        runtime = self.runtime
        if self.closing or runtime is None:
            return
        self.page.set_runtime_active(connected and not runtime.macro_lock.emergency_latched)
        self.page.set_mirror_arm_active(runtime.mirror_armed)

    def sessions_changed(self) -> None:
        if self.closing or self.refreshing:
            return
        signature = self.page.session_identity_signature()
        if signature == self.roster:
            return
        runtime = self.runtime
        if (runtime is not None and runtime._running
                and not getattr(self, "_reconfiguring", False)):
            # An HWND/identity change invalidates every captured destination.
            # Cancel the old generation before replacing its runtime profile.
            self.stop_runtime(temporary=True)
        self.roster = signature
        if signature or runtime is not None:
            self.reload_runtime(refresh=False)

    def reload_runtime(self, force_restart: bool = False, *, refresh: bool = True) -> bool:
        if self.closing:
            return False
        if refresh:
            self.refreshing = True
            try:
                self.page.refresh_sessions_and_export(render=True)
                signature = self.page.session_identity_signature()
                runtime = self.runtime
                if (not self.closing and signature != self.roster
                        and runtime is not None and runtime._running
                        and not getattr(self, "_reconfiguring", False)):
                    self.stop_runtime(temporary=True)
                self.roster = signature
            finally:
                self.refreshing = False
        if self.closing:
            return False
        if self.runtime is None:
            if not self.roster:
                self.set_status("Aucune session DOFUS détectée.")
                return False
            from app.core.runtime_state import AtlasRuntime

            self.runtime = AtlasRuntime(self.set_status, self.update_runtime_badge)
        runtime = self.runtime
        if force_restart and not runtime.macro_lock.resume_after_stop():
            self.update_runtime_badge(False)
            self.set_status("Relancer impossible : attendre l’arrêt de la macro en cours.")
            return False
        if runtime._running:
            runtime.reload_hotkeys(force_restart)
        else:
            runtime.start()
        if getattr(self, "_reconfiguring", False):
            self._reconfiguring = False
            runtime.macro_lock.resume_after_reconfiguration()
        return True

    def stop_runtime(self, temporary: bool = False) -> None:
        if self.runtime is not None:
            self._reconfiguring = temporary
            if temporary:
                self.runtime.macro_lock.pause_for_reconfiguration()
            reason = "reconfiguration Organizer" if temporary else "bouton stop"
            self.runtime.emergency_stop(reason, latch=not temporary)

    def _launch(self, action: str, *args, **kwargs) -> bool:
        if self.closing:
            return False
        runtime = self.runtime
        if runtime is not None and (
            runtime.macro_lock.emergency_latched or runtime.macro_lock.active_label
            or runtime.macro_lock.should_stop()
        ):
            return False
        if not self.reload_runtime() or self.closing:
            return False
        runtime = self.runtime
        if (runtime is None or not runtime._running or not runtime._admin_ok
                or runtime.macro_lock.emergency_latched
                or runtime.macro_lock.should_stop()):
            return False
        return bool(getattr(runtime, action)(*args, refresh_settings=False, **kwargs))

    def launch_auto_group(self, entries: list[dict[str, object]]) -> bool:
        return self._launch("launch_auto_group", entries)

    def launch_travel(self, text: str) -> bool:
        return self._launch("launch_travel", text)

    def _switch_character(self, *, previous: bool) -> None:
        if self.closing:
            return
        runtime = self.runtime
        direction = "précédent" if previous else "suivant"
        if runtime is not None:
            if (not runtime._running or not runtime._admin_ok
                    or runtime.macro_lock.emergency_latched or runtime.macro_lock.should_stop()):
                self.set_status(f"Personnage {direction} indisponible : scripts arrêtés ou en reconfiguration.")
                return
            if runtime.mirror_armed:
                self.set_status("Arrêter Miroir avant de changer de personnage.")
                return
            if runtime.macro_lock.active_label:
                self.set_status(f"Personnage {direction} indisponible : macro déjà en cours.")
                return
            profile = runtime.settings
            if not profile.switch_character_enabled:
                self.set_status(f"Personnage {direction} indisponible : Switch Personnage désactivé.")
                return
            switch = runtime.switch_character
            activate = switch.activate_previous if previous else switch.activate_next
            if activate(expected_profile=profile):
                return
        self.set_status(f"Personnage {direction} : aucune autre fenêtre DOFUS activable.")

    def activate_radial_client(self, handle: int, origin: int) -> bool:
        """Use the same exclusive, verified activation worker as shortcuts."""
        runtime = self.runtime
        if (self.closing or runtime is None or not runtime._running or not runtime._admin_ok
                or runtime.mirror_armed or runtime.macro_lock.active_label
                or runtime.macro_lock.emergency_latched or runtime.macro_lock.should_stop()
                or type(handle) is not int or handle <= 0
                or type(origin) is not int or origin <= 0):
            return False
        profile = runtime.settings
        matches = [client for client in profile.clients
                   if type(client.handle) is int and client.handle == handle]
        if len(matches) != 1:
            return False
        return bool(runtime.switch_character.activate_by_index(
            matches[0].index, expected_profile=profile,
            expected_handle=handle, expected_source_hwnd=origin,
        ))

    def next_character(self) -> None:
        self._switch_character(previous=False)

    def previous_character(self) -> None:
        self._switch_character(previous=True)

    def toggle_mirror(self) -> bool:
        runtime = self.runtime
        if self.closing or runtime is None:
            self.set_status("Miroir indisponible : runtime arrêté.")
            return False
        armed = runtime.toggle_mirror()
        self.update_runtime_badge(runtime._running and runtime._admin_ok)
        return armed

    def closeEvent(self, event: QCloseEvent) -> None:
        self.shutdown()
        super().closeEvent(event)

    def shutdown(self) -> None:
        if self.closing:
            return
        self.closing = True
        self.page.startup_scan_timer.stop()
        self.page._radial_controller.cancel()
        try:
            self.page.stop_session_event_watcher()
        finally:
            if self.runtime is not None:
                self.runtime.stop()


def _copy_missing(source: Path, target: Path) -> None:
    if target.exists() or not source.is_file():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with NamedTemporaryFile(dir=target.parent, delete=False) as copy:
            temporary = Path(copy.name)
            with source.open("rb") as stream:
                shutil.copyfileobj(stream, copy)
            copy.flush()
            os.fsync(copy.fileno())
        # Windows rename preserves an existing destination, including a file
        # created while the import was copying. The hard link gives the same
        # atomic no-replace contract for tests on POSIX.
        try:
            if os.name == "nt":
                temporary.rename(target)
            else:
                os.link(temporary, target)
        except FileExistsError:
            pass
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)



def _prepare_user_files(user_root: Path, import_root: Path | None) -> None:
    if import_root is not None:
        for relative in (
            "data/client_profiles.json",
            "data/local/network_character_bindings.json",
        ):
            _copy_missing(import_root / relative, user_root / relative)
        legacy_theme = import_root.parent / "themes/dofus_unity"
        from app.ui.unity_skin import PERSONAL_THEME_FILES

        for theme_asset in PERSONAL_THEME_FILES:
            _copy_missing(legacy_theme / theme_asset, user_root / "themes/dofus_unity" / theme_asset)


def _schedule_smoke_metrics(window: OrganizerWindow, output: Path) -> None:
    """Optional benchmark: no hooks, no game, no user data in the report."""
    import json
    import win32api
    import win32process

    def begin() -> None:
        ready = perf_counter()
        cpu = process_time()

        def finish() -> None:
            wall = max(perf_counter() - ready, 0.001)
            idle_cpu = process_time() - cpu
            try:
                memory = win32process.GetProcessMemoryInfo(win32api.GetCurrentProcess())
                output.write_text(json.dumps({
                    "python_to_event_loop_ms": round((ready - _PYTHON_STARTED) * 1000, 3),
                    "idle_sample_ms": round(wall * 1000, 3),
                    "idle_cpu_percent_one_core": round(100 * idle_cpu / wall, 3),
                    "working_set_mib": round(memory["WorkingSetSize"] / 1024**2, 3),
                    "peak_working_set_mib": round(memory["PeakWorkingSetSize"] / 1024**2, 3),
                }), encoding="utf-8")
            except Exception:
                logging.exception("Organizer startup benchmark failed")
                QApplication.exit(5)
                return
            window.close()

        QTimer.singleShot(500, finish)

    QTimer.singleShot(0, begin)


def _run(user_root: Path, import_root: Path | None, *, smoke: bool) -> int:
    # The Organizer services bind paths at import time, before any user read.
    os.environ["ORGANIZER_USER_ROOT"] = str(user_root)
    from app.constants import LOGGER, log_uncaught_exception
    from app.logging_setup import configure_logging
    from app.ui.components import atlas_application_icon
    from app.ui.theme import atlas_stylesheet
    from app.ui.unity_skin import register_unity_fonts
    from app.windows.single_instance import SingleInstanceGuard
    from app.windows.unity_windows import enable_dpi_awareness

    instance = SingleInstanceGuard()
    if not smoke and not instance.acquire():
        return 2
    previous_hook = sys.excepthook
    existing_handlers = tuple(LOGGER.handlers)
    try:
        enable_dpi_awareness()
        app = QApplication([])
        app.setApplicationName("Organizer")
        configure_logging()
        sys.excepthook = log_uncaught_exception
        _prepare_user_files(user_root, import_root)
        fonts = register_unity_fonts()
        app.setWindowIcon(atlas_application_icon())
        app.setStyleSheet(atlas_stylesheet())
        window = OrganizerWindow()
        app.aboutToQuit.connect(window.shutdown)
        window.show()
        if smoke:
            from app.core.runtime_state import AtlasRuntime
            from app.pages.organizer.common import class_icon_candidates

            if ("Lexend" not in fonts or app.windowIcon().isNull()
                    or not any(icon.is_file() for icon in class_icon_candidates("cra"))):
                window.close()
                return 3
            # Instantiate the real runtime without starting any Win32 hooks.
            runtime = AtlasRuntime(window.set_status, window.update_runtime_badge)
            if runtime.is_starting:
                window.close()
                return 4
            metrics_path = os.environ.get("ORGANIZER_SMOKE_METRICS_FILE")
            if metrics_path:
                _schedule_smoke_metrics(window, Path(metrics_path))
            else:
                QTimer.singleShot(0, window.close)
        return app.exec()
    except (OSError, ValueError) as error:
        if smoke:
            raise
        QMessageBox.critical(None, "Organizer", f"Impossible de démarrer Organizer.\n\n{error}")
        return 1
    finally:
        sys.excepthook = previous_hook
        for handler in tuple(LOGGER.handlers):
            if handler not in existing_handlers:
                LOGGER.removeHandler(handler)
                handler.close()
        if smoke:
            logging.shutdown()
        instance.release()


def main() -> int:
    parser = argparse.ArgumentParser(description="Organizer pour DOFUS Unity")
    parser.add_argument("--user-root", type=Path, help="Dossier de données Organizer")
    parser.add_argument("--import-atlas-user-root", type=Path, help="Source des profils, favoris et classes")
    parser.add_argument("--smoke-test", action="store_true", help=argparse.SUPPRESS)
    options = parser.parse_args()
    if options.smoke_test:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        with TemporaryDirectory(prefix="organizer-smoke-") as directory:
            return _run(Path(directory), None, smoke=True)

    local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    root = options.user_root or local / "DofusOrganizer" / "user"
    previous = options.import_atlas_user_root or local / "DofusAtlas" / "user"
    return _run(root.resolve(), previous.resolve(), smoke=False)


if __name__ == "__main__":
    raise SystemExit(main())
