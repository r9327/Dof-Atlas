"""Developer runtime: open one Atlas module through the real AtlasWindow factory.

Usage (source checkout only)::

    py -3.13 -m app.dev_runtime --module Equipement
    py -3.13 -m app.dev_runtime --module Almanax --integrated
    py -3.13 -m app.dev_runtime --module Craft --smoke --report out.json
    py -3.13 -m app.dev_runtime --module Equipement --section PvP --cycle --smoke

The module page is created by ``AtlasWindow.show_page`` and therefore by the
same ``page_factories`` entry as the normal application: no second shell or
business runtime. Before any ``app`` import, every mutable Atlas location is
redirected to an explicit development profile (temporary by default):
``DOFUS_ATLAS_USER_ROOT`` (profiles, config, routes, logs, map SQLite),
``APPDATA``/``LOCALAPPDATA``/``TEMP`` and the XDG directories (Qt caches).

Isolated mode (default) skips the startup preload of every other module; the
requested factory still triggers its own on-demand preparation exactly as in
Atlas. ``--integrated`` keeps the full startup preload, then opens the module.
Both modes never start the tray, input hooks, the network capture or the
post-preload services. A module listed in ``SHELL_ENTRIES`` (V4-07 pilot:
Stuffs) opens through the shell's own menu action, so both modes follow the
user's journey (sub-navigation and section included). ``--cycle`` then goes
back Home, checks that the shell released the page to its lazy factory, and
reopens it through the same entry. Derived, signature-addressed source caches under the
checkout's ``.cache`` directory stay shared: they contain no player data.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path
from typing import Any, Sequence

PROFILE_ENV = "DOFUS_ATLAS_USER_ROOT"
_PROFILE_MARKER = ".atlas-dev-profile"
_REDIRECTED = ("APPDATA", "LOCALAPPDATA", "TEMP", "TMP",
               "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME")


# Pilot V4-07: modules whose user entry is a shell menu action, not show_page.
# Value: (AtlasWindow method, default section the menu button opens).
SHELL_ENTRIES: dict[str, tuple[str, str]] = {"Equipement": ("open_stuffs_tab", "PvM")}


class DevRuntimeError(RuntimeError):
    """Fail closed rather than touching a real Atlas profile."""


def _forbidden_roots(environ: dict[str, str]) -> list[Path]:
    roots = [Path(__file__).resolve().parents[1] / "data"]
    for key in ("APPDATA", "LOCALAPPDATA"):
        value = environ.get(key)
        if value:
            roots.append(Path(value).resolve() / "DofusAtlas")
    current = environ.get(PROFILE_ENV)
    if current and not (Path(current) / _PROFILE_MARKER).is_file():
        roots.append(Path(current).resolve())
    return roots


def prepare_profile(profile: Path, environ: dict[str, str] | None = None) -> dict[str, str]:
    """Create a development profile and return the environment overrides."""
    environ = dict(os.environ if environ is None else environ)
    profile = profile.resolve()
    for root in _forbidden_roots(environ):
        if profile == root or profile.is_relative_to(root) or root.is_relative_to(profile):
            raise DevRuntimeError(f"Refusing a development profile over real Atlas data: {root}")
    if profile.exists() and any(profile.iterdir()) and not (profile / _PROFILE_MARKER).is_file():
        raise DevRuntimeError("Refusing a non-empty directory that is not a development profile")
    overrides = {PROFILE_ENV: str(profile / "user_root")}
    for key, name in zip(_REDIRECTED, ("appdata", "localappdata", "temp", "temp",
                                       "xdg_cache", "xdg_config", "xdg_data")):
        overrides[key] = str(profile / name)
    for value in {*overrides.values()}:
        Path(value).mkdir(parents=True, exist_ok=True)
    (profile / _PROFILE_MARKER).write_text("Dofus Atlas development profile\n", encoding="utf-8")
    return overrides


def _dev_window_type(base: type) -> type:
    class DevAtlasWindow(base):  # type: ignore[misc, valid-type]
        """AtlasWindow without tray, hooks, network capture or global preload."""

        dev_integrated = False

        def start_startup_preload_sequence(self) -> None:
            if self.dev_integrated:
                super().start_startup_preload_sequence()

        def setup_tray(self) -> None:
            return None

        def _start_post_preload_services(self) -> None:
            # Hooks, capture and the Almanax/equipment warmups stay off.
            self._post_preload_services_started = True

    return DevAtlasWindow


def open_entry(window: Any, module: str, section: str | None = None) -> None:
    """Open ``module`` exactly as the shell's own navigation does."""
    entry = SHELL_ENTRIES.get(module)
    if entry is None:
        if section:
            raise DevRuntimeError(f"--section is only supported for {sorted(SHELL_ENTRIES)}")
        window.show_page(module)
        return
    method, default = entry
    getattr(window, method)(section or default)


def _snapshot(window: Any, module: str) -> dict[str, Any]:
    page = window.page_widgets.get(module)
    section = getattr(page, "section", None)
    return {
        "module": module,
        "page_type": type(page).__name__ if page is not None else None,
        "section": section if isinstance(section, str) else None,
        "nav_group": window.page_nav_group.get(module),
        "subnav_visible": bool(window.module_subnav.isVisible()),
        "webengine_loaded": any(name.startswith("PySide6.QtWebEngine") for name in sys.modules),
        "current": window.stack.currentWidget() is page,
        "factory_pending": module in window.page_factories,
        "preload_states": dict(window.preload_states),
    }


def run(module: str, *, integrated: bool = False, smoke: bool = False,
        report: Path | None = None, timeout: float = 300.0,
        section: str | None = None, cycle: bool = False) -> int:
    constants = sys.modules.get("app.constants")
    expected = os.environ.get(PROFILE_ENV, "")
    if not expected or (constants is not None
                        and str(getattr(constants, "USER_DATA_ROOT", "") or "") != expected):
        raise DevRuntimeError("Atlas paths were imported before the development profile")
    if section and module not in SHELL_ENTRIES:
        raise DevRuntimeError(f"--section is only supported for {sorted(SHELL_ENTRIES)}")
    from PySide6.QtCore import QEvent, QTimer
    from PySide6.QtWidgets import QApplication
    import shiboken6
    import main as atlas_main

    atlas_main.configure_logging()
    app = QApplication.instance() or QApplication(sys.argv[:1])
    atlas_main.register_unity_fonts()
    app.setStyleSheet(atlas_main.atlas_stylesheet())
    window_type = _dev_window_type(atlas_main.AtlasWindow)
    window_type.dev_integrated = integrated
    window = window_type()
    known = sorted(window.page_indexes)
    if module not in window.page_indexes:
        window.quit_requested = True
        window.close()
        raise DevRuntimeError(f"Unknown Atlas module {module!r}; expected one of {known}")
    result: dict[str, Any] = {
        "schema_version": 1, "kind": "atlas_dev_runtime",
        "mode": "integrated" if integrated else "isolated",
        "user_root": os.environ.get(PROFILE_ENV, ""), "modules": known,
    }

    def finish(status: int) -> None:
        result.update(_snapshot(window, module))
        result["timed_out"] = status == 3
        window.quit_requested = True
        window.close()
        # Flush paint/filter events while the window still exists.
        app.processEvents()
        window.deleteLater()
        QApplication.sendPostedEvents(window, QEvent.DeferredDelete)
        result["closed"] = True
        if status == 0 and (not result.get("current") or result.get("factory_pending")):
            status = 1
        if status == 0 and cycle and not all(result.get("cycle", {}).values()):
            status = 1
        app.exit(status)

    def when(ready: Any, then: Any) -> None:
        # Navigation is queued on the shell's owned callbacks: poll, never block.
        QTimer.singleShot(10, lambda: then() if ready() else when(ready, then))

    def is_current() -> bool:
        page = window.page_widgets.get(module)
        return module not in window.page_factories and window.stack.currentWidget() is page

    def run_cycle(done: Any) -> None:
        first = window.page_widgets.get(module)
        steps: dict[str, bool] = {}
        result["cycle"] = steps

        def released() -> bool:
            return window.stack.currentWidget() is window.page_widgets.get("Home")

        def after_home() -> None:
            QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            steps["released_to_factory"] = module in window.page_factories
            steps["previous_page_destroyed"] = not shiboken6.isValid(first)
            open_entry(window, module, section)
            when(is_current, reopened)

        def reopened() -> None:
            steps["reopened_new_page"] = window.page_widgets.get(module) is not first
            done()

        window.show_page("Home")
        when(released, after_home)

    def open_module() -> None:
        window.show()
        open_entry(window, module, section)
        result["opened"] = True
        if smoke and cycle:
            when(is_current, lambda: run_cycle(lambda: finish(0)))
        elif smoke:
            QTimer.singleShot(0, lambda: finish(0))

    if smoke:
        deadline = QTimer(app)
        deadline.setSingleShot(True)
        deadline.timeout.connect(lambda: finish(3))
        deadline.start(int(timeout * 1000))
    if integrated:
        window.preload_popup.readyForMainWindow.connect(lambda: QTimer.singleShot(0, open_module))
    else:
        QTimer.singleShot(0, open_module)
    status = int(app.exec())
    result["exit_code"] = status
    if report is not None:
        report.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return status


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.dev_runtime", description=__doc__.splitlines()[0])
    parser.add_argument("--module", required=True, help="AtlasWindow page name, e.g. Equipement")
    parser.add_argument("--integrated", action="store_true", help="keep the full startup preload")
    parser.add_argument("--profile", type=Path, help="persistent development profile directory")
    parser.add_argument("--smoke", action="store_true", help="open the module, verify it, then close")
    parser.add_argument("--timeout", type=float, default=300.0, help="smoke deadline in seconds")
    parser.add_argument("--report", type=Path, help="write a JSON report")
    parser.add_argument("--section", help="shell menu section, e.g. PvP for Equipement")
    parser.add_argument("--cycle", action="store_true",
                        help="with --smoke: go Home, check the release, reopen")
    args = parser.parse_args(argv)
    if not 1 <= args.timeout <= 1800:
        parser.error("--timeout must be between 1 and 1800 seconds")
    if args.cycle and not args.smoke:
        parser.error("--cycle requires --smoke")
    with ExitStack() as stack:
        profile = args.profile or Path(stack.enter_context(
            tempfile.TemporaryDirectory(prefix="atlas-dev-", ignore_cleanup_errors=True)))
        try:
            os.environ.update(prepare_profile(profile))
            return run(args.module, integrated=args.integrated, smoke=args.smoke,
                       report=args.report, timeout=args.timeout,
                       section=args.section, cycle=args.cycle)
        except DevRuntimeError as exc:
            print(f"atlas dev runtime: {exc}", file=sys.stderr)
            return 2


if __name__ == "__main__":
    raise SystemExit(main())
