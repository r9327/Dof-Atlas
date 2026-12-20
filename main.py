from __future__ import annotations

import ctypes
import gc
import os
import sys
from collections import deque
from pathlib import Path
from queue import Empty, Queue
from threading import Lock, Thread
from time import monotonic, sleep
from typing import TYPE_CHECKING, Any, Callable
from weakref import WeakSet

from PySide6.QtCore import QSignalBlocker, QDate, QDateTime, QObject, QEvent, QPoint, QSize, Qt, QTime, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QColor, QCursor, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCalendarWidget,
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QSplashScreen,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from app.background_work import PreloadUserTaskSet, background_io_priority
from app.core.character_identity import is_character_key
from app.core.numbers import format_grouped_int
from app.constants import (
    APP_NAME,
    CLIENT_INDEX_JSON,
    CRAFT_SELECTION_FILE,
    DATA_DIR,
    DEFAULT_WINDOW_HEIGHT,
    DEFAULT_WINDOW_WIDTH,
    JOB_RESOURCE_GROUPS,
    KEY_SELECTED_CHARACTER,
    KEY_TOPMOST,
    LEVELING_FILE,
    KEY_RADIAL_ENABLED,
    KEY_RADIAL_HOTKEY,
    LOGGER,
    log_uncaught_exception,
    LOGO_PATH,
    MIN_WINDOW_HEIGHT,
    MIN_WINDOW_WIDTH,
    NETWORK_CHARACTER_BINDINGS_FILE,
    PROFILE_FILE,
    QUEST_PROGRESS_FILE,
)
from app.logging_setup import configure_logging
from app.validation_log import record_validation
from app.modules.encyclopedia.constants import (
    ACHIEVEMENTS_TAB, GUIDES_TAB, QUESTS_TAB, BESTIARY_TABS, DUNGEONS_TAB,
    encyclopedia_tab_group, encyclopedia_visible_tabs,
)
from app.pages.home_page import HomePage, local_character_preview
from app.preload import PreloadTask, StartupPreloader
from app.distribution.startup_trace import record_startup_event
from app.services.character_data_service import CharacterDataService
from app.services.character_order_service import CharacterOrderService
from app.storage import default_profiles, item_id, normalize_key, profile_bool, read_json, write_json
from app.ui.components import (
    AtlasBreadcrumb, AtlasButton, AtlasComboBox, AtlasDialog, AtlasPageTitle,
    AtlasStatusBadge, AtlasUnavailablePage, apply_unity_calendar_weekdays, atlas_application_icon,
    refresh_unity_widget_style, fill_unity_navigation_menu,
)
from app.ui.preload_popup import PreloadProgressPopup
from app.ui.splash_image import clear_connected_dark_background
from app.ui.theme import atlas_stylesheet
from app.ui.unity_palette import UNITY_MODULE_GEOMETRY_PX, UNITY_SIZES_PX, unity_painted_ui_color
from app.ui.unity_skin import (
    UnityBackdrop, apply_unity_panel_shadow, unity_enabled,
    register_unity_fonts, sprite_icon_path, unity_settings_icon,
)
from app.windows.unity_windows import enable_dpi_awareness
from app.windows.single_instance import SingleInstanceGuard

SPLASH_MIN_VISIBLE_SECONDS = 0.25
STARTUP_PRELOAD_DELAY_MS = 500
STARTUP_PRELOAD_TIMEOUT_SECONDS = 90.0
# Page whose visible demand makes a preload user-requested (V4-09): leaving it
# returns the load to background priority instead of blocking hotkeys/runtime.
PRELOAD_USER_PAGES = {"craft": "Craft", "quests": "Quetes", "encyclopedia": "Quetes"}
EQUIPMENT_PRELOAD_DELAY_MS = 0
POST_RENDER_TRAY_DELAY_MS = 75
POST_RENDER_RUNTIME_DELAY_MS = 150
POST_RENDER_NETWORK_DELAY_MS = 300
GLOBAL_QUEST_PRELOAD_DELAY_MS = 650
GLOBAL_CRAFT_PRELOAD_DELAY_MS = 2000

PRELOAD_IDLE = "IDLE"
PRELOAD_LOADING = "LOADING"
PRELOAD_READY = "READY"
PRELOAD_FAILED = "FAILED"

# Compatibility patch points used by a few focused tests. Runtime code resolves
# the concrete classes only on first use, keeping them out of the startup path.
CharacterPage: Any = None
CraftPage: Any = None
EncyclopediaPage: Any = None
EquipmentPage: Any = None
OrganizerPage: Any = None
QuestProvider: Any = None
load_quest_characters: Any = None

if TYPE_CHECKING:
    from app.core.runtime_state import AtlasRuntime


def configure_windows_app_id() -> None:
    """Give the shell a stable Windows taskbar identity before Qt starts."""

    if os.name != "nt":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "DofusAtlas.Desktop"
        )
    except (AttributeError, OSError):
        LOGGER.exception("Windows AppUserModelID impossible à configurer.")


def build_lookup_index(items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        for field in ("name", "name_fr", "name_en"):
            key = normalize_key(item.get(field))
            if key:
                index.setdefault(key, item)
                for prefix in ("bois_de_", "bois_d_"):
                    if key.startswith(prefix):
                        index.setdefault(key.removeprefix(prefix), item)
    return index


def find_lookup_item(name: str, index: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    key = normalize_key(name)
    if not key:
        return None
    item = index.get(key)
    if item is not None:
        return item

    # A fuzzy fallback is useful for aliases such as "Frene" vs "Bois de
    # Frene", but returning the first substring match made the result depend on
    # dictionary insertion order. Refuse ambiguity instead of silently choosing
    # the wrong craft/resource.
    matches: list[dict[str, Any]] = []
    seen_candidates: set[int] = set()
    for item_key, candidate in index.items():
        if key not in item_key and item_key not in key:
            continue
        marker = id(candidate)
        if marker in seen_candidates:
            continue
        seen_candidates.add(marker)
        matches.append(candidate)
    return matches[0] if len(matches) == 1 else None


def _resolve_character_page() -> type:
    global CharacterPage
    if CharacterPage is None:
        from app.pages.character_page import CharacterPage as resolved

        CharacterPage = resolved
    return CharacterPage


def _resolve_craft_page() -> type:
    global CraftPage
    if CraftPage is None:
        from app.pages.craft_page import CraftPage as resolved

        CraftPage = resolved
    return CraftPage


def _resolve_encyclopedia_page() -> type:
    global EncyclopediaPage
    if EncyclopediaPage is None:
        from app.modules.encyclopedia.views import EncyclopediaPage as resolved

        EncyclopediaPage = resolved
    return EncyclopediaPage


def _resolve_equipment_page() -> type:
    global EquipmentPage
    if EquipmentPage is None:
        from app.pages.equipment_page import EquipmentPage as resolved

        EquipmentPage = resolved
    return EquipmentPage


def _resolve_organizer_page() -> type:
    global OrganizerPage
    if OrganizerPage is None:
        from app.pages.organizer_page import OrganizerPage as resolved

        OrganizerPage = resolved
    return OrganizerPage


def _resolve_quest_provider() -> type:
    global QuestProvider
    if QuestProvider is None:
        from app.modules.encyclopedia.providers import QuestProvider as resolved

        QuestProvider = resolved
    return QuestProvider


def _load_quest_characters(*args: Any, **kwargs: Any) -> list[Any]:
    loader = load_quest_characters
    if loader is None:
        from app.quest_catalog import load_quest_characters as loader

    return list(loader(*args, **kwargs))


def build_craft_preload() -> dict[str, Any]:
    """Prepare small Craft metadata in a disposable worker.

    Searchable item rows stay in SQLite and are queried only when the user types.
    """

    import json

    fallback: dict[str, Any] = {
        "items": [],
        "items_by_name": {},
        "jobs": [],
        "guides": {},
        "selection": {},
        "lookup_items": [],
        "_prepared": False,
        "_lazy_items": True,
        "errors": [],
    }
    try:
        raw = _run_preload_module_result("app.craft_preload")
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise RuntimeError("Résultat du preload Craft compact invalide")
        return payload
    except Exception as exc:
        fallback["errors"].append(str(exc))
        return fallback

def _run_preload_module_status(module: str, *arguments: str) -> None:
    """Run one disposable cache builder without Qt process objects or pipes."""

    # subprocess.run/CreateProcess is safe from the preload worker threads.
    # DEVNULL avoids parent-side capture buffers, while keeping every rich
    # catalogue/cache build inside the disposable child process.
    import subprocess
    import tempfile

    root = str(Path(__file__).resolve().parent)
    environment = dict(os.environ)
    current_pythonpath = str(environment.get("PYTHONPATH") or "")
    environment["PYTHONPATH"] = (
        root
        if not current_pythonpath
        else root + os.pathsep + current_pythonpath
    )
    options: dict[str, Any] = {
        "cwd": root,
        "env": environment,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "check": False,
    }
    if os.name == "nt":
        options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    # Keep rich output outside Atlas' heap, but retain a bounded diagnostic
    # when one of several concurrent disposable workers fails.
    with tempfile.TemporaryFile() as diagnostics:
        options["stderr"] = diagnostics
        completed = subprocess.run(
            [sys.executable, "-m", module, *arguments],
            **options,
        )
        exit_code = int(completed.returncode)
        if exit_code != 0:
            length = diagnostics.seek(0, os.SEEK_END)
            diagnostics.seek(max(0, length - 8192))
            detail = diagnostics.read(8192).decode("utf-8", errors="replace").strip()
            # Doctor's compact preload reports retain the first 240 chars.
            # Put the terminal exception before the traceback frames.
            summary = detail.splitlines()[-1][:120] if detail else ""
            raise RuntimeError(
                f"Worker preload en échec: {module} (code {exit_code})"
                + (f": {summary}\n{detail}" if detail else "")
            )


def _run_preload_module_result(module: str, *arguments: str) -> str:
    """Run a worker through a tiny result file instead of parent-side pipes."""

    root = Path(__file__).resolve().parent
    result_dir = root / ".cache" / "dofus_atlas" / "preload_results"
    result_dir.mkdir(parents=True, exist_ok=True)
    safe_name = module.replace(".", "_").replace("/", "_")
    result_path = result_dir / f"{os.getpid()}_{safe_name}.txt"
    try:
        result_path.unlink(missing_ok=True)
        _run_preload_module_status(
            module,
            *arguments,
            "--result-file",
            str(result_path),
        )
        raw = result_path.read_text(encoding="utf-8").strip()
        if not raw:
            raise RuntimeError(f"Worker preload vide: {module}")
        return raw
    finally:
        result_path.unlink(missing_ok=True)


STARTUP_CACHE_WARMUP_TOKEN_ENV = "DOFUS_ATLAS_CACHE_WARMUP_TOKEN"
STARTUP_CACHE_WARMUP_RESULT = (
    Path(__file__).resolve().parent
    / ".cache"
    / "dofus_atlas"
    / "startup_cache_warmup_v1.json"
)


def _startup_cache_warmup_payload() -> dict[str, Any]:
    """Read only the result produced for this exact launcher invocation."""

    token = os.environ.get(STARTUP_CACHE_WARMUP_TOKEN_ENV, "").strip()
    if not token:
        return {}
    payload = read_json(STARTUP_CACHE_WARMUP_RESULT, {})
    if not isinstance(payload, dict) or int(payload.get("schema_version") or 0) != 1:
        return {}
    if str(payload.get("token") or "") != token:
        return {}
    return payload


def _startup_cache_warmup_stamp() -> tuple[int, int] | None:
    """Return a cheap change token so polling does not reparse stable JSON."""

    try:
        stat = STARTUP_CACHE_WARMUP_RESULT.stat()
    except OSError:
        return None
    return int(stat.st_mtime_ns), int(stat.st_size)


def _await_startup_cache_warmup(
    timeout_seconds: float = 75.0, *, required_domain: str = "",
) -> dict[str, Any]:
    """Await one validated domain, not unrelated warmup work or the Qt UI."""

    if not os.environ.get(STARTUP_CACHE_WARMUP_TOKEN_ENV, "").strip():
        return {}
    deadline = monotonic() + max(0.0, float(timeout_seconds))
    last_stamp: tuple[int, int] | None = None
    while True:
        stamp = _startup_cache_warmup_stamp()
        if stamp is not None and stamp != last_stamp:
            last_stamp = stamp
            payload = _startup_cache_warmup_payload()
            status = str(payload.get("status") or "")
            if status in {"ready", "failed"}:
                return payload
            completed = payload.get("completed_domains")
            if (
                required_domain in {"quest", "guide", "success"}
                and status == "running"
                and isinstance(completed, list)
                and required_domain in completed
            ):
                return payload
        if monotonic() >= deadline:
            return {}
        sleep(0.25)


def _warm_encyclopedia_compact_stores() -> None:
    """Prepare Guide/Success indexes outside the long-lived Atlas process."""

    prewarmed = _await_startup_cache_warmup(required_domain="success")
    if str(prewarmed.get("status") or "") in {"ready", "running"} and bool(
        prewarmed.get("encyclopedia_ready")
    ):
        return

    # Direct/dev launches retain the safe fallback. Normal DOFUS.bat launches
    # arrive here only if the disposable startup warmup did not complete.
    _run_preload_module_status(
        "app.modules.encyclopedia.providers.memory_bound_achievement_provider",
        "--ensure-compact-cache",
    )
    _run_preload_module_status(
        "app.modules.encyclopedia.services.achievement_index_warmup",
    )
    _run_preload_module_status(
        "app.modules.encyclopedia.providers.memory_bound_guide_provider",
        "--ensure-compact-cache",
    )
    _run_preload_module_status(
        "app.modules.encyclopedia.providers.dofus_item_provider",
        "--ensure-guide-index",
    )


def build_quest_related_preload(catalog: Any | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "achievement_provider": None,
        "guide_provider": None,
        "quest_graph": None,
        "guide_progress_by_guide": None,
        "guide_progress_character_key": "",
        "errors": [],
    }
    try:
        if catalog is None:
            _warm_encyclopedia_compact_stores()
            return payload

        from app.modules.encyclopedia.services import build_related_encyclopedia_data
        related = build_related_encyclopedia_data(catalog)
        achievement_provider = related.achievement_provider
        guide_provider = related.guide_provider
        payload["quest_graph"] = related.quest_graph
        payload["achievement_provider"] = achievement_provider
        payload["guide_provider"] = guide_provider
        if isinstance(catalog, QuestCatalog):
            guide_progress, character_key = build_guide_progress_preload(catalog, guide_provider)
            payload["guide_progress_by_guide"] = guide_progress
            payload["guide_progress_character_key"] = character_key
    except Exception as exc:
        payload["errors"].append(str(exc))
    return payload


def build_guide_progress_preload(
    catalog: Any,
    guide_provider: Any,
) -> tuple[dict[str, tuple[int, int, str]], str]:
    load_all = getattr(guide_provider, "load_all", None)
    guides = tuple(load_all()) if callable(load_all) else ()
    if not guides:
        return {}, ""

    from app.modules.encyclopedia.services import (
        ACHIEVEMENT_PROGRESS_FILE,
        GUIDE_PROGRESS_FILE,
        AchievementProgressService,
        GuideProgressCalculator,
        GuideProgressService,
        QuestProgressService,
    )
    characters = _load_quest_characters(
        PROFILE_FILE,
        CLIENT_INDEX_JSON,
        connected_only=True,
    )
    character_key = characters[0].key if characters else ""
    calculator = GuideProgressCalculator(
        QuestProgressService(QUEST_PROGRESS_FILE),
        GuideProgressService(GUIDE_PROGRESS_FILE),
        AchievementProgressService(ACHIEVEMENT_PROGRESS_FILE),
        catalog.by_id,
    )
    progress_by_guide: dict[str, tuple[int, int, str]] = {}
    for guide in guides:
        progress = calculator.guide_progress(guide, character_key)
        progress_by_guide[guide.id] = (
            progress.completed,
            progress.total,
            guide_progress_state(progress.completed, progress.total),
        )
    return progress_by_guide, character_key


def guide_progress_state(completed: int, total: int) -> str:
    if total and completed >= total:
        return "Terminé"
    if completed > 0:
        return "En cours"
    return "Non commencé"


def _warm_quest_catalogue() -> int:
    """Build/validate the Quest SQLite store outside the long-lived Atlas process."""

    prewarmed = _await_startup_cache_warmup(required_domain="quest")
    try:
        prewarmed_count = int(prewarmed.get("quest_count") or 0)
    except (TypeError, ValueError):
        prewarmed_count = 0
    if str(prewarmed.get("status") or "") in {"ready", "running"} and prewarmed_count > 0:
        return prewarmed_count

    raw = _run_preload_module_result(
        "app.quest_catalog_details",
        "--ensure-cache",
    )
    return max(0, int(raw))


def build_quest_preload(
    owned_items: dict[int, dict[str, Any]] | None = None,
    include_related: bool = True,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        # Preload owns disk artefacts only. A live QuestCatalog is created on
        # explicit Encyclopedia use and released again when the page sleeps.
        "catalog": None,
        "catalog_count": 0,
        "owned_items": owned_items or {},
        "achievement_provider": None,
        "guide_provider": None,
        "quest_graph": None,
        "guide_progress_by_guide": None,
        "guide_progress_character_key": "",
        "errors": [],
    }
    try:
        payload["catalog_count"] = _warm_quest_catalogue()
        if include_related:
            related = build_quest_related_preload(None)
            payload.update({key: value for key, value in related.items() if key != "errors"})
            payload["errors"].extend(related.get("errors") or [])
    except Exception as exc:
        payload["errors"].append(str(exc))
    return payload


def build_preload_payload() -> dict[str, Any]:
    return {
        "quests": build_quest_preload(include_related=False),
    }


def splash_logo_pixmap() -> QPixmap:
    image = QImage(str(LOGO_PATH)).convertToFormat(QImage.Format_ARGB32)
    image = image.scaled(420, 260, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    if image.isNull() or image.width() <= 0 or image.height() <= 0:
        return QPixmap(str(LOGO_PATH)).scaled(420, 260, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return QPixmap.fromImage(clear_connected_dark_background(image))


def keep_splash_visible(app: QApplication, started_at: float) -> None:
    while monotonic() - started_at < SPLASH_MIN_VISIBLE_SECONDS:
        app.processEvents()
        sleep(0.03)


def release_abandoned_preload_priority(shell: Any, visible: str) -> None:
    """Drop user priority for a preload whose page the user has left (V4-09).

    Otherwise an abandoned Craft/Quests load keeps foreground priority and
    ``start_runtime`` (hotkeys, macros) waits for it although nobody does.
    Module-level so lightweight shell substitutes keep working.
    """

    tasks = getattr(shell, "preload_user_tasks", None)
    lock = getattr(shell, "preload_state_lock", None)
    if not isinstance(tasks, set) or not tasks or lock is None:
        return
    keep = {visible, str(getattr(shell, "pending_page_name", "") or ""), None}
    with lock:
        abandoned = [task for task in tuple(tasks) if PRELOAD_USER_PAGES.get(task) not in keep]
        for task in abandoned:
            tasks.discard(task)
    retry_priority = getattr(shell, "preload_retry_priority", None)
    if isinstance(retry_priority, dict):
        for task in abandoned:
            if task in retry_priority:
                retry_priority[task] = False


def run_startup_preload(app: QApplication, splash: QSplashScreen | None = None) -> dict[str, Any]:
    def update_status(label: str) -> None:
        if splash is None:
            return
        splash.showMessage(
            f"Préchargement · {label}",
            Qt.AlignBottom | Qt.AlignCenter,
            QColor(unity_painted_ui_color("splash.status")),
        )
        splash.repaint()

    tasks = (
        PreloadTask(
            "Index des quêtes",
            lambda _payload: {"quests": build_quest_preload(include_related=False)},
        ),
    )
    report = StartupPreloader(
        app,
        logger=LOGGER,
        timeout_seconds=STARTUP_PRELOAD_TIMEOUT_SECONDS,
    ).run(tasks, status_callback=update_status)
    LOGGER.info(
        "[preload] data ready elapsed=%.3fs tasks=%s error=%r",
        report.elapsed_seconds,
        report.completed_tasks,
        report.error,
    )
    payload = dict(report.payload)
    if report.error:
        payload["_startup_error"] = report.error
    return payload


class HoverMenuButton(AtlasButton):
    """Menu de navigation au survol avec passage direct entre les boutons."""

    _instances: WeakSet["HoverMenuButton"] = WeakSet()
    _active_button: "HoverMenuButton | None" = None
    _POLL_MS = 25
    _CLOSE_GRACE_TICKS = 6

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent, variant="navigation")
        # Tab must reach the same menu family as mouse hover. Mouse-only
        # NoFocus made its actions unreachable without a pointer.
        self.setFocusPolicy(Qt.TabFocus)
        self._hover_menu: QMenu | None = None
        self._cursor_at_menu_close: QPoint | None = None
        self._outside_ticks = 0
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(self._POLL_MS)
        self._poll_timer.timeout.connect(self._poll_cursor)
        HoverMenuButton._instances.add(self)

    def set_hover_menu(self, menu: QMenu) -> None:
        self._hover_menu = menu
        menu.aboutToHide.connect(self._menu_hidden)

    def enterEvent(self, event) -> None:
        # Qt can send a new enter event when a popup releases the mouse.
        # A stationary cursor must not immediately reopen the dismissed menu.
        if QCursor.pos() != self._cursor_at_menu_close:
            self._cursor_at_menu_close = None
            self.open_hover_menu()
        super().enterEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key_Down, Qt.Key_F4) and self._hover_menu is not None:
            self.open_hover_menu(keyboard=True)
            event.accept()
            return
        super().keyPressEvent(event)

    def open_hover_menu(self, *, keyboard: bool = False) -> None:
        menu = self._hover_menu
        if menu is None:
            return

        previous = HoverMenuButton._active_button
        if previous is not None and previous is not self:
            previous.close_hover_menu()

        if menu.isVisible():
            self._outside_ticks = 0
            if keyboard:
                # Native QMenu handles Escape/Enter itself. Cursor polling is
                # only valid for hover-open menus, not a keyboard popup.
                self._poll_timer.stop()
                self._select_first_menu_action(menu)
            return

        HoverMenuButton._active_button = self
        self._outside_ticks = 0
        self.setDown(False)
        if not keyboard:
            self.clearFocus()
        menu.popup(self.mapToGlobal(QPoint(0, self.height())))
        if keyboard:
            self._poll_timer.stop()
            self._select_first_menu_action(menu)
        elif not self._poll_timer.isActive():
            self._poll_timer.start()

    @staticmethod
    def _select_first_menu_action(menu: QMenu) -> None:
        for action in menu.actions():
            if action.isEnabled() and action.isVisible() and not action.isSeparator():
                menu.setActiveAction(action)
                return

    def close_hover_menu(self) -> None:
        self._poll_timer.stop()
        self._outside_ticks = 0
        menu = self._hover_menu
        if menu is not None and menu.isVisible():
            menu.close()
        self.setDown(False)
        self.clearFocus()
        if HoverMenuButton._active_button is self:
            HoverMenuButton._active_button = None
        refresh_unity_widget_style(self)

    def _menu_hidden(self) -> None:
        self._cursor_at_menu_close = QCursor.pos()
        self._poll_timer.stop()
        self._outside_ticks = 0
        self.setDown(False)
        self.clearFocus()
        if HoverMenuButton._active_button is self:
            HoverMenuButton._active_button = None
        refresh_unity_widget_style(self)

    @staticmethod
    def _contains_global(widget: QWidget, pos) -> bool:
        return widget.isVisible() and widget.rect().contains(widget.mapFromGlobal(pos))

    @classmethod
    def _button_under_cursor(cls, pos) -> "HoverMenuButton | None":
        for button in tuple(cls._instances):
            if cls._contains_global(button, pos):
                return button
        return None

    def _poll_cursor(self) -> None:
        menu = self._hover_menu
        if menu is None or not menu.isVisible():
            self._menu_hidden()
            return

        pos = QCursor.pos()

        # QMenu est une popup et capte la souris : on détecte directement
        # la position globale pour passer d'un bouton de menu au suivant.
        other = self._button_under_cursor(pos)
        if other is not None and other is not self:
            self.close_hover_menu()
            QTimer.singleShot(0, other.open_hover_menu)
            return

        if self._contains_global(self, pos) or self._contains_global(menu, pos):
            self._outside_ticks = 0
            return

        self._outside_ticks += 1
        if self._outside_ticks >= self._CLOSE_GRACE_TICKS:
            self.close_hover_menu()


class CloseActionDialog(AtlasDialog):
    """Themed shell dialog used when the main window is closed."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("CloseActionDialog")
        self.setWindowTitle("Fermer Dofus Atlas")
        self.setWindowIcon(atlas_application_icon())
        self.setMinimumWidth(470)
        self._selected_action = "cancel"

        self.add_header(
            "Fermer Dofus Atlas ?",
            "Choisis si l'application doit rester disponible en arrière-plan.",
            icon=atlas_application_icon(),
        )

        body = QLabel(
            "Réduire conserve Dofus Atlas dans la zone de notification. "
            "Quitter arrête complètement l'application et ses services."
        )
        body.setObjectName("DialogBody")
        body.setWordWrap(True)
        self.content_layout.addWidget(body)

        divider = QFrame()
        divider.setObjectName("DialogDivider")
        divider.setFrameShape(QFrame.HLine)
        self.content_layout.addWidget(divider)

        actions = QWidget()
        actions.setObjectName("DialogActions")
        actions_layout = QHBoxLayout(actions)
        actions_layout.setContentsMargins(0, 0, 0, 0)
        actions_layout.setSpacing(8)

        cancel_button = AtlasButton("Annuler", variant="secondary")
        cancel_button.clicked.connect(self.reject)
        actions_layout.addWidget(cancel_button)
        actions_layout.addStretch(1)

        quit_button = AtlasButton("Quitter", variant="danger")
        quit_button.clicked.connect(lambda: self._finish("quit"))
        actions_layout.addWidget(quit_button)

        reduce_button = AtlasButton("Réduire", variant="primary")
        reduce_button.setDefault(True)
        reduce_button.clicked.connect(lambda: self._finish("minimize"))
        actions_layout.addWidget(reduce_button)
        self.content_layout.addWidget(actions)

    def _finish(self, action: str) -> None:
        self._selected_action = action
        self.accept()

    def selected_action(self) -> str:
        if self.exec() != QDialog.Accepted:
            return "cancel"
        return self._selected_action


class AtlasWindow(QMainWindow):
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        # A real QWidget Paint event is stronger evidence than show() or a
        # zero-delay timer; it still does not certify user interactivity.
        if watched is getattr(self, "home_page", None) and self.isVisible():
            if event.type() == QEvent.Paint:
                if not getattr(self, "_home_first_paint_recorded", False):
                    self._home_first_paint_recorded = True
                    record_startup_event("home_first_paint")
                if not getattr(self, "_home_ready_acknowledged", False):
                    QTimer.singleShot(0, self._ack_home_after_first_paint)
            elif (event.type() == QEvent.Show and self._home_first_paint_recorded
                  and not self._home_ready_acknowledged):
                # A hidden or switched page may have invalidated the first
                # callback. Re-check when the already-painted Home reappears.
                QTimer.singleShot(0, self._ack_home_after_first_paint)
        return super().eventFilter(watched, event)

    def _ack_home_after_first_paint(self) -> None:
        # A paint alone isn't an interactive Home. Require a subsequent Qt
        # event-loop turn and the real, visible Home widget before handoff.
        if self._home_ready_acknowledged:
            return
        if (not self.isVisible() or not self.home_page.isVisible()
                or self.stack.currentWidget() is not self.home_page):
            return
        self._home_ready_acknowledged = True
        record_startup_event("home_event_loop")
        from app.distribution.health import announce_home_ready
        announce_home_ready()

    def __init__(self, initial_preload: dict[str, Any] | None = None):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowFlags(
            Qt.Window
            | Qt.WindowSystemMenuHint
            | Qt.WindowMinimizeButtonHint
            | Qt.WindowMaximizeButtonHint
            | Qt.WindowCloseButtonHint
        )
        self.setMinimumSize(MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT)
        self.resize(DEFAULT_WINDOW_WIDTH, DEFAULT_WINDOW_HEIGHT)
        self.shell_icon = atlas_application_icon()
        self.setWindowIcon(self.shell_icon)

        self.runtime: AtlasRuntime | None = None
        self.nav_buttons: list[tuple[QPushButton, str]] = []
        self.page_nav_group = {
            "Organizer": "Organizer",
            "Quetes": "Encyclopédie",
            "Scan Monde": "Outils",
            "Craft": "Outils",
            "Equipement": "Stuffs",
            "Almanax": "Almanax",
        }
        self.page_indexes: dict[str, int] = {}
        self.page_widgets: dict[str, QWidget] = {}
        self.page_factories: dict[str, Any] = {}
        # Only primitive Map Monde navigation state survives a Home hibernation.
        self._world_scan_return_state: dict[str, Any] | None = None
        self.preload_results: dict[str, Any] = dict(initial_preload) if isinstance(initial_preload, dict) else {}
        initial_quests = self.preload_results.get("quests")
        initial_related_ready = bool(
            isinstance(initial_quests, dict)
            and initial_quests.get("guide_provider") is not None
            and initial_quests.get("achievement_provider") is not None
            and initial_quests.get("quest_graph") is not None
        )
        self.preload_started = False
        self._home_revealed = False
        self._post_preload_services_started = False
        self.preload_finished = bool(initial_preload) and initial_related_ready
        self.preload_states = {
            "quests": PRELOAD_READY if "quests" in self.preload_results else PRELOAD_IDLE,
            "encyclopedia": PRELOAD_READY if initial_related_ready else PRELOAD_IDLE,
            "craft": PRELOAD_READY if "craft" in self.preload_results else PRELOAD_IDLE,
        }
        self.preload_state_lock = Lock()
        self.preload_user_tasks: set[str] = set()
        self.preload_retry_timers: dict[str, QTimer] = {}
        self.preload_retry_priority: dict[str, bool] = {}
        self.pending_page_name = ""
        self._navigation_generation = 0
        self.pending_encyclopedia_tab = ""
        self.pending_guide_target: tuple[str, int | None] | None = None
        self.preload_queue: Queue[dict[str, Any]] = Queue(maxsize=8)
        self.preload_poll_timer = QTimer(self)
        self.preload_poll_timer.setInterval(120)
        self.preload_poll_timer.timeout.connect(self.collect_preload_result)
        self.last_status_text = ""
        profiles = read_json(PROFILE_FILE, default_profiles())
        self.topmost_enabled = bool(profiles.get(KEY_TOPMOST, False)) if isinstance(profiles, dict) else False
        self.current_character_key = str(profiles.get(KEY_SELECTED_CHARACTER, "") or "") if isinstance(profiles, dict) else ""
        self.current_character_label = ""
        self.characters = []
        self.quit_requested = False
        self.close_prompt_visible = False
        self.tray_icon: QSystemTrayIcon | None = None
        self._background_services_stopped = False
        self._last_active_dofus_hwnd = 0
        # Network changes to a hidden Encyclopedia are refreshed on return,
        # not by rebuilding an invisible Qt tab for every completed quest.
        self._pending_network_progress_character = ""
        self._almanax_service = None  # Lazy, after Home is visible.
        # One lightweight wake-up at the next local midnight; no polling
        # and no Almanax HTTP request during startup/preload.
        self._almanax_rollover_timer = QTimer(self)
        self._almanax_rollover_timer.setSingleShot(True)
        self._almanax_rollover_timer.timeout.connect(self._refresh_almanax_today)

        central = UnityBackdrop() if unity_enabled() else QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.stack = QStackedWidget()
        if unity_enabled():
            self.stack.setObjectName("AtlasUnityStack")
        self.pages: list[tuple[str, QWidget]] = []

        self._home_first_paint_recorded = False
        self._home_ready_acknowledged = False
        self.home_page = HomePage()
        self.home_page.installEventFilter(self)
        self.home_page.continueRequested.connect(self.open_guide_progress)
        self.home_page.changeCharacterRequested.connect(self.open_character_selector)
        self.home_page.almanaxRequested.connect(lambda: self.show_page("Almanax"))
        self.home_page.network_bridge.charactersIdentified.connect(
            self.on_network_characters_identified
        )
        self.home_page.network_bridge.connectionsChanged.connect(
            self.on_network_connections_changed
        )
        self.home_page.network_bridge.localSessionsChanged.connect(
            self.on_local_dofus_sessions_changed
        )
        self.home_page.network_bridge.progressChanged.connect(self.on_network_progress_changed)
        self.register_page("Home", self.home_page)

        self.register_page("Organizer", self.loading_page("Organizer"))
        self.register_page("Scan Monde", self.loading_page("Scan Monde"))
        self.register_page("Craft", self.loading_page("Craft"))
        self.register_page("Quetes", self.loading_page("Encyclopédie"))
        self.register_page("Equipement", self.loading_page("Équipement"))
        self.register_page("Almanax", self.loading_page("Almanax"))
        self.register_page("Settings", self.create_settings_page())
        self.register_page("Dev UI", self.loading_page("Dev · UI"))

        self.page_factories["Organizer"] = self.create_organizer_page
        self.page_factories["Scan Monde"] = self.create_world_scan_page
        self.page_factories["Craft"] = self.create_craft_page
        self.page_factories["Quetes"] = self.create_encyclopedia_page
        self.page_factories["Equipement"] = self.create_equipment_page
        self.page_factories["Almanax"] = self.create_almanax_page
        # Loaded only when requested via Settings; never part of normal startup.
        self.page_factories["Dev UI"] = self.create_dev_ui_page

        self.top_nav = self.build_top_nav()
        root.addWidget(self.top_nav)

        self.module_subnav = QFrame()
        self.module_subnav.setObjectName("ModuleSubNav")
        self.module_subnav_layout = QHBoxLayout(self.module_subnav)
        self.module_subnav_layout.setContentsMargins(
            *UNITY_MODULE_GEOMETRY_PX["shell"]["subnav_margins"]
        )
        self.module_subnav_layout.setSpacing(
            UNITY_MODULE_GEOMETRY_PX["shell"]["subnav_spacing"]
        )
        self.module_subnav.setVisible(False)
        root.addWidget(self.module_subnav)

        root.addWidget(self.stack, 1)

        self.refresh_global_characters()
        if self.preload_results:
            self.hydrate_preloaded_pages()
        self.stack.setCurrentWidget(self.home_page)

        self.apply_style()
        self.preload_popup = PreloadProgressPopup(self)
        self.preload_popup.readyForMainWindow.connect(self._reveal_after_preload)
        self._schedule_owned_callback(0, self.start_startup_preload_sequence)
        self._schedule_owned_callback(POST_RENDER_TRAY_DELAY_MS, self.setup_tray)
        self.update_topmost_button()
        self.refresh_nav_selection("")
        # Do not start the runtime/hooks/network while preload subprocesses
        # are active. Overlapping initializers inflated the process-tree peak.
        # These independent services start after the real UI becomes visible.

    def _schedule_owned_callback(self, delay_ms: int, callback: Callable[[], None]) -> None:
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(callback)
        timer.timeout.connect(timer.deleteLater)
        timer.start(max(0, int(delay_ms)))

    def _schedule_preload_retry(
        self,
        task: str,
        *,
        user_requested: bool,
        delay_ms: int,
    ) -> None:
        """Reuse one timer per preload task while another stage owns the worker."""

        key = str(task or "").strip().casefold()
        if not key:
            return
        self.preload_retry_priority[key] = bool(
            self.preload_retry_priority.get(key, False) or user_requested
        )
        timer = self.preload_retry_timers.get(key)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(
                lambda target=key: self._run_preload_retry(target)
            )
            self.preload_retry_timers[key] = timer
        if not timer.isActive():
            timer.start(max(0, int(delay_ms)))

    def _run_preload_retry(self, task: str) -> None:
        priority = bool(self.preload_retry_priority.pop(task, False))
        self.start_preload(task, user_requested=priority)

    def build_top_nav(self) -> QFrame:
        nav = QFrame()
        nav.setObjectName("TopNav")
        layout = QHBoxLayout(nav)
        layout.setContentsMargins(*UNITY_MODULE_GEOMETRY_PX["shell"]["top_nav_margins"])
        layout.setSpacing(UNITY_MODULE_GEOMETRY_PX["shell"]["top_nav_spacing"])

        self.brand_button = AtlasButton("")
        self.brand_button.setObjectName("TopNavBrand")
        self.brand_button.setIcon(self.shell_icon)
        self.brand_button.setIconSize(QSize(0, 0))
        self.brand_button.setMinimumWidth(UNITY_MODULE_GEOMETRY_PX["shell"]["brand_min_width"])
        brand_layout = QHBoxLayout(self.brand_button)
        brand_inset = UNITY_MODULE_GEOMETRY_PX["shell"]["brand_padding_x"]
        brand_layout.setContentsMargins(brand_inset, 0, brand_inset, 0)
        brand_layout.setSpacing(UNITY_MODULE_GEOMETRY_PX["shell"]["brand_spacing"])
        self.brand_icon_label = QLabel()
        self.brand_icon_label.setObjectName("TopNavBrandIcon")
        brand_box = UNITY_MODULE_GEOMETRY_PX["shell"]["brand_icon_box"]
        self.brand_icon_label.setFixedSize(brand_box, brand_box)
        self.brand_icon_label.setAlignment(Qt.AlignCenter)
        brand_artwork = UNITY_MODULE_GEOMETRY_PX["shell"]["brand_artwork"]
        self.brand_icon_label.setPixmap(self.shell_icon.pixmap(QSize(brand_artwork, brand_artwork)))
        self.brand_icon_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        brand_layout.addWidget(self.brand_icon_label)
        brand_text = QLabel(APP_NAME)
        brand_text.setObjectName("TopNavBrandText")
        brand_text.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        brand_layout.addWidget(brand_text, 1)
        self.brand_button.clicked.connect(lambda: self.show_page("Home"))
        layout.addWidget(self.brand_button)
        layout.addSpacing(UNITY_MODULE_GEOMETRY_PX["shell"]["nav_content_gap"])

        organizer = AtlasButton("Organizer", variant="navigation")
        inventory_sprite = sprite_icon_path("inventory")
        if inventory_sprite:
            organizer.setIcon(QIcon(str(inventory_sprite)))
            nav_icon = UNITY_MODULE_GEOMETRY_PX["shell"]["nav_icon"]
            organizer.setIconSize(QSize(nav_icon, nav_icon))
        organizer.clicked.connect(lambda: self.show_page("Organizer"))
        layout.addWidget(organizer)
        self.nav_buttons.append((organizer, "Organizer"))

        encyclopedia_menu = QMenu(nav)
        for title, icon_name, tab in (
            ("Guide", "guide", GUIDES_TAB),
            ("Quêtes", "quest", QUESTS_TAB),
            ("Succès", "success", ACHIEVEMENTS_TAB),
        ):
            action = encyclopedia_menu.addAction(
                title, lambda _checked=False, chosen=tab: self.open_encyclopedia_tab(chosen)
            )
            icon_path = sprite_icon_path(icon_name)
            if icon_path:
                action.setIcon(QIcon(str(icon_path)))

        encyclopedia = HoverMenuButton("Encyclopédie")
        encyclopedia_sprite = sprite_icon_path("encyclopedia")
        if encyclopedia_sprite:
            encyclopedia.setIcon(QIcon(str(encyclopedia_sprite)))
            encyclopedia.setIconSize(QSize(18, 18))
        encyclopedia.set_hover_menu(encyclopedia_menu)
        encyclopedia.clicked.connect(
            lambda: self.open_encyclopedia_tab(GUIDES_TAB)
        )
        layout.addWidget(encyclopedia)
        self.nav_buttons.append((encyclopedia, "Encyclopédie"))

        def add_menu_button(label: str, menu: QMenu, on_click: Callable[[], None]) -> None:
            button = HoverMenuButton(label)
            button.set_hover_menu(menu)
            button.clicked.connect(on_click)
            layout.addWidget(button)
            self.nav_buttons.append((button, label))

        bestiary_menu = fill_unity_navigation_menu(
            QMenu(nav),
            tuple((label.capitalize(), label) for label in BESTIARY_TABS),
            self.open_encyclopedia_tab,
        )

        add_menu_button("Bestiaire", bestiary_menu, lambda: self.open_encyclopedia_tab(DUNGEONS_TAB))

        tools_menu = fill_unity_navigation_menu(
            QMenu(nav),
            (("Crafts", "Crafts"), ("Map monde", "Map monde"),
             ("Chasse au trésor", "Chasse au trésor"), ("Ocre", "Ocre")),
            self.open_tools_tab,
        )

        add_menu_button("Outils", tools_menu, lambda: self.open_tools_tab("Crafts"))

        stuffs_menu = fill_unity_navigation_menu(
            QMenu(nav),
            (("PvM", "PvM"), ("PvP", "PvP"), ("Builders", "Builders")),
            self.open_stuffs_tab,
        )

        add_menu_button("Stuffs", stuffs_menu, lambda: self.open_stuffs_tab("PvM"))

        almanax = AtlasButton("Almanax", variant="navigation")
        almanax.clicked.connect(lambda: self.show_page("Almanax"))
        layout.addWidget(almanax)
        self.nav_buttons.append((almanax, "Almanax"))

        tutorials_menu = QMenu(nav)
        tutorials_menu.addAction("Dofus Noob", lambda: self.show_placeholder("Dofus Noob", "L'intégration des tutoriels Dofus Noob sera ajoutée ici.", "Tutoriels"))
        tutorials = HoverMenuButton("Tutoriels")
        tutorials.set_hover_menu(tutorials_menu)
        tutorials.clicked.connect(lambda: self.show_placeholder("Tutoriels", "Les tutoriels seront intégrés ici.", "Tutoriels"))
        layout.addWidget(tutorials)
        self.nav_buttons.append((tutorials, "Tutoriels"))

        layout.addStretch(1)

        self.character_combo = AtlasComboBox()
        self.character_combo.setObjectName("TopNavCharacterCombo")
        portrait_size = UNITY_SIZES_PX["icon_normal"]
        self.character_combo.setIconSize(QSize(portrait_size, portrait_size))
        self.character_combo.setMinimumWidth(UNITY_MODULE_GEOMETRY_PX["shell"]["character_selector_min_width"])
        self.character_combo.setMaximumWidth(UNITY_MODULE_GEOMETRY_PX["shell"]["character_selector_max_width"])
        self.character_combo.setToolTip("Personnage actif")
        self.character_combo.setPlaceholderText("Choisir un personnage")
        self.character_combo.currentIndexChanged.connect(self.on_global_character_changed)
        layout.addWidget(self.character_combo)

        self.settings_button = AtlasButton("")
        self.settings_button.setObjectName("TopNavSettings")
        self.settings_button.setAccessibleName("Paramètres")
        settings_icon = UNITY_MODULE_GEOMETRY_PX["shell"]["settings_icon"]
        self.settings_button.setIcon(unity_settings_icon(settings_icon))
        self.settings_button.setIconSize(QSize(settings_icon, settings_icon))
        settings_box = UNITY_MODULE_GEOMETRY_PX["shell"]["settings_button_box"]
        self.settings_button.setFixedSize(settings_box, settings_box)
        self.settings_button.setToolTip("Paramètres")
        self.settings_button.clicked.connect(lambda: self.show_page("Settings"))
        layout.addWidget(self.settings_button)
        return nav

    def refresh_global_characters(
        self, *, verified_initial_key: str = "", allow_default_selection: bool = True,
        network_refresh: bool = False,
    ) -> None:
        previous_key = str(self.current_character_key or "")
        known_characters = self._known_characters()
        connected_characters = self._connected_characters(known_characters)
        known_by_key = {character.key: character for character in known_characters}
        connected_keys = {character.key for character in connected_characters}
        self.characters = connected_characters
        record_validation("shell_characters", known=len(known_characters),
                          connected=len(connected_characters),
                          with_verified_class=sum(bool(character.class_key)
                                                  for character in connected_characters))

        selected_index = next(
            (
                index
                for index, character in enumerate(known_characters)
                if character.key == previous_key
            ),
            -1,
        )
        if selected_index < 0 and not previous_key and verified_initial_key:
            matches = [
                index
                for index, character in enumerate(known_characters)
                if character.key == verified_initial_key and character.key in connected_keys
            ]
            # A network packet can initialize only an unambiguous verified ID.
            # No heuristics based on window name or the list's first entry.
            if len(matches) == 1:
                selected_index = matches[0]

        local_sessions = getattr(self.home_page, "_local_dofus_sessions", ())
        known_labels = {normalize_key(character.label) for character in known_characters}
        preview_titles = (
            tuple(dict.fromkeys(
                title for title in local_sessions
                if title and normalize_key(title.partition(" - ")[0]) not in known_labels
            ))
            if isinstance(local_sessions, tuple) else ()
        )
        preview_title = self.character_combo.currentData() if preview_titles else None
        if preview_titles and preview_title not in preview_titles:
            preview_title = preview_titles[0] if len(preview_titles) == 1 and not known_characters else None
        # A Home return should not recreate combo items when the rows are unchanged.
        # Keep the profile/runtime refresh below; only skip redundant widgets.
        character_rows = [
            (
                character,
                self.character_icon_path(
                    character.label, class_key=getattr(character, "class_key", "")
                ),
            )
            for character in known_characters
        ]
        previews = [(title, *local_character_preview(title)) for title in preview_titles]
        selected_preview = next((row for row in previews if row[0] == preview_title), None)
        combo_signature = tuple(
            (
                str(character.key),
                str(character.label),
                str(getattr(character, "class_key", "")),
                icon_path,
            )
            for character, icon_path in character_rows
        ) + tuple(previews)
        projection_changed = combo_signature != getattr(
            self, "_character_combo_signature", None
        )
        previous_blocked = self.character_combo.blockSignals(True)
        try:
            if projection_changed:
                self.character_combo.clear()
                for index, (character, icon_path) in enumerate(character_rows):
                    icon = QIcon(icon_path) if icon_path else QIcon()
                    self.character_combo.addItem(icon, character.label, character)
                    self.character_combo.setItemData(
                        index,
                        character.label,
                        Qt.ToolTipRole,
                    )
                for index, (title, label, icon_path) in enumerate(previews, start=len(character_rows)):
                    self.character_combo.addItem(QIcon(icon_path) if icon_path else QIcon(), label, title)
                    self.character_combo.setItemData(
                        index,
                        "Aperçu du client DOFUS • identité réseau en attente",
                        Qt.ToolTipRole,
                    )
                self._character_combo_signature = combo_signature

            if selected_preview is not None:
                self.character_combo.setCurrentIndex(len(character_rows) + preview_titles.index(preview_title))
            elif selected_index >= 0:
                self.character_combo.setCurrentIndex(selected_index)
                selected = known_characters[selected_index]
                self.current_character_key = selected.key
                self.current_character_label = selected.label
            elif connected_characters and allow_default_selection:
                selected = connected_characters[0]
                self.character_combo.setCurrentIndex(
                    next(index for index, character in enumerate(known_characters)
                         if character.key == selected.key)
                )
                self.current_character_key = selected.key
                self.current_character_label = selected.label
            else:
                self.character_combo.setCurrentIndex(-1)
                self.current_character_key = ""
                self.current_character_label = (
                    "Aucun personnage sélectionné" if known_characters or preview_titles
                    else "Aucun personnage connecté"
                )
        finally:
            self.character_combo.blockSignals(previous_blocked)

        # Only repeated network identity notifications may skip persistence.
        # Manual actions (notably deletion, which clears the key *before*
        # calling here) still save even if the final key is already empty.
        if not network_refresh or self.current_character_key != previous_key:
            self.persist_selected_character()
        if selected_preview is not None:
            self.home_page.set_character("", selected_preview[1], selected_preview[2])
        else:
            self.home_page.set_character(
                self.current_character_key,
                self.current_character_label,
                self.character_icon_path(self.current_character_label, class_key=getattr(known_by_key.get(self.current_character_key), "class_key", "")),
            )
        # Scope deduplication to network notifications. Home navigation,
        # manual profile edits and Organizer reorders must still resync pages
        # even if their connected-combo projection did not change.
        if not network_refresh or projection_changed or self.current_character_key != previous_key:
            self.sync_selected_character_to_pages()
        else:
            # A local DOFUS window can remain open after its capture session
            # disappeared. The combo is unchanged, but connection-dependent
            # Guide actions still need to recheck their current evidence.
            self._refresh_visible_guide_connections()
        self._refresh_runtime_hotkeys_for_client_mapping()

    @staticmethod
    def _ordered_characters(characters: list[Any]) -> list[Any]:
        return list(
            CharacterOrderService().sort_rows(
                tuple(characters),
                label_getter=lambda row: row.label,
            )
        )

    def _known_characters(self) -> list[Any]:
        return self._ordered_characters(
            _load_quest_characters(
                PROFILE_FILE,
                CLIENT_INDEX_JSON,
                binding_path=NETWORK_CHARACTER_BINDINGS_FILE,
                connected_only=False,
            )
        )

    def _connected_characters(self, known_characters: list[Any]) -> list[Any]:
        from app.network.character_runtime_state import character_runtime_state

        runtime_store = character_runtime_state()
        connected = []
        for character in known_characters:
            # The quest character loader already validated the modern
            # Organizer index against verified network bindings. A bare
            # window display name cannot establish that a character is online.
            snapshot = runtime_store.snapshot(character.key)
            if not character.connected and not (
                snapshot is not None and snapshot.connected
            ):
                continue
            character.connected = True
            connected.append(character)
        return self._ordered_characters(connected)

    def character_icon_path(self, label: str, *, class_key: str = "") -> str:
        fallback = str(LOGO_PATH) if LOGO_PATH.exists() else ""
        if not str(label or "").strip() or label == "Aucun personnage connecté":
            return fallback
        from app.pages.organizer.common import (
            DOFUS_CLASS_DEFINITIONS,
            class_icon_candidates,
        )

        verified_class = str(class_key or "").strip().casefold()
        if verified_class not in DOFUS_CLASS_DEFINITIONS:
            # Window titles can supply a portrait for display, never an
            # identity for progression. Ambiguous local names stay neutral.
            local_sessions = getattr(getattr(self, "home_page", None), "_local_dofus_sessions", ())
            if isinstance(local_sessions, tuple):
                normalized_label = normalize_key(label)
                matches = [
                    title for title in local_sessions
                    if title and normalize_key(title.partition(" - ")[0]) == normalized_label
                ]
                if len(matches) == 1:
                    return local_character_preview(matches[0])[1] or fallback
            return fallback
        for path in class_icon_candidates(verified_class):
            if path.is_file():
                return str(path)
        return fallback

    def on_global_character_changed(self) -> None:
        character = self.character_combo.currentData()
        if character is None:
            return
        if isinstance(character, str):
            self.home_page.set_character("", *local_character_preview(character))
            return
        key = str(getattr(character, "key", "") or "")
        if not key:
            return
        label = str(getattr(character, "label", "Personnage") or "Personnage")
        if key == self.current_character_key and label == self.current_character_label:
            return
        self.current_character_key = key
        self.current_character_label = label
        self.persist_selected_character()
        self.home_page.set_character(
            key, label,
            self.character_icon_path(label, class_key=getattr(character, "class_key", "")),
        )
        self.sync_selected_character_to_pages()

    def on_local_dofus_sessions_changed(self, sessions: object) -> None:
        if self._background_services_stopped:
            return
        self.refresh_global_characters(allow_default_selection=False, network_refresh=True)
        if sessions and "Organizer" in self.page_factories:
            # Organizer owns the configured global shortcut. Once a client is
            # discovered, initialize that owner even if the Home stays visible.
            profiles = read_json(PROFILE_FILE, {})
            if (
                isinstance(profiles, dict)
                and profiles.get(KEY_RADIAL_HOTKEY)
                and profile_bool(profiles, KEY_RADIAL_ENABLED, True)
            ):
                self.ensure_page_loaded("Organizer")

    def on_network_progress_changed(self, character_key: str) -> None:
        from app.ui.network_bridge import refresh_visible_encyclopedia_widgets

        target = str(character_key or "").strip()
        if not target:
            return
        page = self.page_widgets.get("Quetes")
        if page is not None and refresh_visible_encyclopedia_widgets((page,), target):
            if getattr(self, "_pending_network_progress_character", "") == target:
                self._pending_network_progress_character = ""
            return
        # A hidden page is never rebuilt in the background. Track only the
        # currently selected character; selecting another already reloads it.
        if target == self.current_character_key:
            self._pending_network_progress_character = target

    def on_network_characters_identified(self, character_keys: object) -> None:
        """Refresh account choices once for a batch of verified identities."""

        if not isinstance(character_keys, (tuple, list)):
            return
        identities = tuple(dict.fromkeys(
            str(key or "").strip() for key in character_keys
            if str(key or "").strip()
        ))
        if not identities:
            return
        if len(identities) == 1:
            # Keep the existing single-account path and verified-ID guard.
            self.on_network_character_activated(identities[0])
            return
        # Several sessions do not prove which window is foreground.
        # In particular, a fresh profile must not default to the first
        # connected account merely because its packet arrived first.
        self.refresh_global_characters(
            allow_default_selection=False, network_refresh=True,
        )

    def on_network_connections_changed(self, character_keys: object) -> None:
        """Refresh live account membership without inventing a focus event."""

        if not isinstance(character_keys, (tuple, list)):
            return
        if not any(
            isinstance(key, str) and is_character_key(key)
            for key in character_keys
        ):
            return
        # An ended transport does not necessarily mean an account is offline
        # (another session may exist). Recompute from the verified runtime
        # snapshots and preserve manual selection without disk churn.
        self.refresh_global_characters(
            allow_default_selection=False, network_refresh=True,
        )

    def on_network_character_activated(self, character_key: str) -> None:
        """Refresh verified identities without mistaking login for window focus."""

        target = str(character_key or "").strip()
        if not target:
            return
        # An identified TCP session is not proof of window focus. Preserve
        # existing manual selection. Only an initially unselected account may
        # be initialized from its exact verified character:<id>, atomically
        # with the one profile refresh (never two intermediary selections).
        self.refresh_global_characters(
            verified_initial_key=target,
            allow_default_selection=False,
            network_refresh=True,
        )

    def start_network_tracking(self) -> None:
        """Load the compact network context on its worker after Home is ready."""

        bridge = getattr(self.home_page, "network_bridge", None)
        configure = getattr(bridge, "configure_compact_context", None)
        if callable(configure):
            configure()

    def on_organizer_active_window(self, hwnd: int) -> None:
        """Keep the foreground handle without guessing which account owns it."""

        try:
            self._last_active_dofus_hwnd = max(0, int(hwnd))
        except (TypeError, ValueError, OverflowError):
            return
        # A foreground HWND alone does not establish a verified character
        # identity. Reconcile connected profiles but never pick the first
        # account from an otherwise neutral multi-account selection.
        self.refresh_global_characters(allow_default_selection=False)

    def persist_selected_character(self) -> None:
        profiles = read_json(PROFILE_FILE, default_profiles())
        if not isinstance(profiles, dict):
            profiles = default_profiles()
        profiles[KEY_SELECTED_CHARACTER] = self.current_character_key
        write_json(PROFILE_FILE, profiles)

    def _refresh_visible_guide_connections(self) -> None:
        """Recheck Guide commands without loading pages or repainting progress."""
        if "Quetes" in self.page_factories:
            return
        page = self.page_widgets.get("Quetes")
        if page is None or not page.isVisible():
            return
        if not isinstance(page, _resolve_encyclopedia_page()):
            return
        guide = getattr(page, "guides_view", None)
        refresh = getattr(guide, "refresh_connection_state", None)
        if callable(refresh):
            refresh()

    def sync_selected_character_to_pages(self) -> None:
        page = self.page_widgets.get("Quetes")
        if "Quetes" not in self.page_factories and isinstance(
            page, _resolve_encyclopedia_page()
        ):
            page.refresh_characters()
            page.set_character_key(self.current_character_key)

        character_page = self.page_widgets.get("Personnage")
        if "Personnage" not in self.page_factories and isinstance(
            character_page, _resolve_character_page()
        ):
            character_page.refresh_from_sources(self.current_character_key)

    def open_character_selector(self) -> None:
        character_page_type = _resolve_character_page()
        page = self.page_widgets.get("Personnage")
        if not isinstance(page, character_page_type):
            page = character_page_type()
            page.characterSelected.connect(self._activate_character_from_page)
            page.characterDeleteRequested.connect(self._delete_character_from_page)
            page.characterOrderChanged.connect(self._apply_character_order_from_page)
            self.register_page("Personnage", page)
            self.page_nav_group["Personnage"] = ""
        page.refresh_from_sources(self.current_character_key)
        self.show_page("Personnage")

    def _activate_character_from_page(self, character_key: str) -> None:
        key = str(character_key or "").strip()
        if not key:
            return
        page = self.page_widgets.get("Personnage")
        if not isinstance(page, _resolve_character_page()):
            return
        known = next((row for row in page.characters if row.key == key), None)
        if known is None:
            return

        matching_index = next(
            (
                index
                for index in range(self.character_combo.count())
                if str(getattr(self.character_combo.itemData(index), "key", "") or "") == key
            ),
            -1,
        )
        if matching_index >= 0:
            if self.character_combo.currentIndex() != matching_index:
                self.character_combo.setCurrentIndex(matching_index)
            else:
                self.on_global_character_changed()
        else:
            previous_blocked = self.character_combo.blockSignals(True)
            try:
                self.character_combo.setCurrentIndex(-1)
            finally:
                self.character_combo.blockSignals(previous_blocked)
            self.current_character_key = known.key
            self.current_character_label = known.label
            self.persist_selected_character()
            self.home_page.set_character(
                known.key,
                known.label,
                self.character_icon_path(known.label, class_key=known.class_key),
            )
            self.sync_selected_character_to_pages()
        page.refresh_from_sources(self.current_character_key)

    def _delete_character_from_page(self, character_key: str) -> None:
        key = str(character_key or "").strip()
        if not key:
            return
        CharacterDataService().delete_character(key)
        if self.current_character_key == key:
            self.current_character_key = ""
            self.current_character_label = ""
        self.refresh_global_characters()

    def _apply_character_order_from_page(self) -> None:
        client_index_exported = False
        organizer = self.page_widgets.get("Organizer")
        if organizer is not None:
            load_profiles = getattr(organizer, "load_profiles", None)
            apply_saved_order = getattr(organizer, "apply_saved_session_order", None)
            export_client_index = getattr(organizer, "export_client_index", None)
            request_render = getattr(organizer, "request_sessions_render", None)
            if all(
                callable(callback)
                for callback in (
                    load_profiles,
                    apply_saved_order,
                    export_client_index,
                    request_render,
                )
            ):
                existing_sessions = list(getattr(organizer, "sessions", []) or [])
                organizer.profiles = load_profiles()
                organizer.sessions = apply_saved_order(existing_sessions)
                export_client_index()
                client_index_exported = True
                request_render()
                sync_event_watcher = getattr(organizer, "sync_event_watcher_sessions", None)
                if callable(sync_event_watcher):
                    sync_event_watcher()

        self.refresh_global_characters()
        if client_index_exported:
            self._refresh_runtime_hotkeys_for_client_mapping(force_if_untracked=True)

    @staticmethod
    def _int_value(value: Any) -> int:
        try:
            return int(value)
        except (TypeError, ValueError, OverflowError):
            return 0

    def _runtime_client_mapping_signature(self) -> tuple[tuple[int, int, str], ...]:
        payload = read_json(CLIENT_INDEX_JSON, {})
        clients = payload.get("clients", []) if isinstance(payload, dict) else []
        if not isinstance(clients, list):
            return ()
        return tuple(
            (
                self._int_value(client.get("index")),
                self._int_value(client.get("handle")),
                str(client.get("binding") or "").strip().upper(),
            )
            for client in clients
            if isinstance(client, dict)
        )

    def _loaded_runtime_client_mapping_signature(self) -> tuple[tuple[int, int, str], ...]:
        settings = getattr(self.runtime, "settings", None)
        clients = getattr(settings, "clients", ()) if settings is not None else ()
        return tuple(
            (
                self._int_value(getattr(client, "index", 0)),
                self._int_value(getattr(client, "handle", 0)),
                str(getattr(client, "binding", "") or "").strip().upper(),
            )
            for client in clients
        )

    def _refresh_runtime_hotkeys_for_client_mapping(
        self,
        *,
        force_if_untracked: bool = False,
    ) -> bool:
        desired = self._runtime_client_mapping_signature()
        if bool(getattr(self, "quit_requested", False)) or bool(
            getattr(self, "_background_services_stopped", False)
        ):
            return False
        runtime = getattr(self, "runtime", None)
        if runtime is None:
            if not desired:
                return False
            runtime = self._ensure_runtime()
            self._atlas_runtime_client_mapping_signature = desired
            start = getattr(runtime, "start", None)
            if callable(start):
                start()
                return True
            return False

        marker_name = "_atlas_runtime_client_mapping_signature"
        running = getattr(runtime, "_running", None)
        if bool(getattr(runtime, "is_starting", False)):
            if getattr(self, marker_name, None) == desired:
                return False
            self._atlas_runtime_client_mapping_signature = desired
            start = getattr(runtime, "start", None)
            if callable(start):
                start()
                return True
            return False

        if running is True:
            if self._loaded_runtime_client_mapping_signature() == desired:
                self._atlas_runtime_client_mapping_signature = desired
                return False
            reload_hotkeys = getattr(runtime, "reload_hotkeys", None)
            if not callable(reload_hotkeys):
                return False
            reload_hotkeys(False)
            self._atlas_runtime_client_mapping_signature = desired
            return True

        if running is False:
            return False

        sentinel = object()
        previous = getattr(self, marker_name, sentinel)
        if previous is not sentinel and previous == desired:
            return False
        if previous is sentinel and not force_if_untracked:
            return False
        reload_hotkeys = getattr(runtime, "reload_hotkeys", None)
        if not callable(reload_hotkeys):
            return False
        reload_hotkeys(False)
        self._atlas_runtime_client_mapping_signature = desired
        return True

    def open_encyclopedia_tab(self, tab_label: str) -> None:
        label = str(tab_label or QUESTS_TAB)

        group = encyclopedia_tab_group(label)
        if group:
            self.page_nav_group["Quetes"] = group

        self.pending_encyclopedia_tab = label
        page = self.page_widgets.get("Quetes")
        prepare_navigation = getattr(page, "prepare_external_tab_navigation", None)
        if callable(prepare_navigation):
            prepare_navigation(label)
        self.show_page("Quetes")
        self._schedule_owned_callback(0, self.finish_pending_encyclopedia_tab)

    def finish_pending_encyclopedia_tab(self) -> None:
        label = str(getattr(self, "pending_encyclopedia_tab", "") or "")
        if not label:
            return

        page = self.page_widgets.get("Quetes")
        if "Quetes" in self.page_factories or not isinstance(
            page, _resolve_encyclopedia_page()
        ):
            return

        page.set_character_key(self.current_character_key)

        labels = page.tab_labels()
        if label not in labels:
            self.pending_encyclopedia_tab = ""
            return

        target_index = labels.index(label)
        tab_bar = page.tabs.tabBar()
        allowed_tabs = encyclopedia_visible_tabs(label, tuple(labels))

        def restore_tab_group_visibility() -> None:
            # Reuse one visibility rule before and after lazy tab hydration.
            # Qt may make a hidden sibling visible during removeTab/insertTab.
            for index, tab_name in enumerate(page.tab_labels()):
                tab_bar.setTabVisible(index, tab_name in allowed_tabs)

        was_blocked = page.tabs.blockSignals(True)
        try:
            restore_tab_group_visibility()
            page.tabs.setCurrentIndex(target_index)
        finally:
            page.tabs.blockSignals(was_blocked)

        self.pending_encyclopedia_tab = ""
        page.on_tab_changed(target_index)

        refreshed_labels = page.tab_labels()
        if label in refreshed_labels:
            final_index = refreshed_labels.index(label)
            was_blocked = page.tabs.blockSignals(True)
            try:
                # The view may have replaced its selected lazy tab above;
                # enforce the group once more on the *final* tab bar.
                restore_tab_group_visibility()
                if page.tabs.currentIndex() != final_index:
                    page.tabs.setCurrentIndex(final_index)
            finally:
                page.tabs.blockSignals(was_blocked)

        active_group = self.page_nav_group.get("Quetes", "")
        self.refresh_nav_selection(active_group)

    def open_guide_progress(self, guide_id: str, quest_id: object = None) -> None:
        resolved_quest: int | None = None
        try:
            if quest_id is not None:
                resolved_quest = int(quest_id)
        except (TypeError, ValueError):
            resolved_quest = None
        self.pending_guide_target = (str(guide_id), resolved_quest)
        # Deep links must restore the Encyclopedia tab group, even after a
        # Bestiary visit hid Guide/Quest/Success tabs in the shared shell.
        self.open_encyclopedia_tab(GUIDES_TAB)
        self._schedule_owned_callback(0, self.finish_pending_guide_target)

    def finish_pending_guide_target(self) -> None:
        target = self.pending_guide_target
        if target is None:
            return
        page = self.page_widgets.get("Quetes")
        if "Quetes" in self.page_factories or not isinstance(
            page, _resolve_encyclopedia_page()
        ):
            return
        if not getattr(page, "_related_ready", False):
            page.request_related_preload(GUIDES_TAB)
            self._schedule_owned_callback(160, self.finish_pending_guide_target)
            return
        page.set_character_key(self.current_character_key)
        guides = page.ensure_guides_view()
        labels = page.tab_labels()
        if GUIDES_TAB in labels:
            page.tabs.setCurrentIndex(labels.index(GUIDES_TAB))
        guide_id, quest_id = target
        if not guides.select_guide(guide_id):
            self.pending_guide_target = None
            return
        if quest_id is not None:
            guides.show_quest_detail(quest_id)
        self.pending_guide_target = None

    def clear_module_subnav(self) -> None:
        if not hasattr(self, "module_subnav_layout"):
            return

        self._module_subnav_spec = None
        self._module_subnav_buttons = ()
        while self.module_subnav_layout.count():
            item = self.module_subnav_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def configure_module_subnav(
        self,
        group: str,
        labels: tuple[str, ...],
        active_label: str,
        callback,
    ) -> None:
        # Reuse the actual Qt controls when only the active tool/stuff changes.
        # Recreating the whole row on every click causes geometry flicker and
        # briefly duplicates deleted Qt widgets until their deferred teardown.
        spec = (group, tuple(labels), callback)
        if getattr(self, "_module_subnav_spec", None) != spec:
            self.clear_module_subnav()
            buttons: list[AtlasButton] = []
            for label in labels:
                button = AtlasButton(label, variant="navigation")
                button.clicked.connect(
                    lambda _checked=False, value=label: callback(value)
                )
                self.module_subnav_layout.addWidget(button)
                buttons.append(button)
            self.module_subnav_layout.addStretch(1)
            self._module_subnav_buttons = tuple(buttons)
            self._module_subnav_spec = spec

        for label, button in zip(labels, self._module_subnav_buttons):
            button.set_variant(
                "navigation_active" if label == active_label else "navigation"
            )

        self.module_subnav.setVisible(True)
        self.refresh_nav_selection(group)

    def hide_module_subnav(self) -> None:
        if hasattr(self, "module_subnav"):
            self.module_subnav.setVisible(False)

    def open_tools_tab(self, label: str) -> None:
        labels = (
            "Crafts",
            "Map monde",
            "Chasse au trésor",
            "Ocre",
        )

        self.configure_module_subnav(
            "Outils",
            labels,
            label,
            self.open_tools_tab,
        )

        if label == "Crafts":
            self.page_nav_group["Craft"] = "Outils"
            self.show_page("Craft")
            return

        if label == "Map monde":
            self.page_nav_group["Scan Monde"] = "Outils"
            self.show_page("Scan Monde")
            return

        if label == "Chasse au trésor":
            self.show_placeholder(
                "Chasse au trésor",
                "Le module Chasse au trésor sera intégré ici.",
                "Outils",
            )
            return

        if label == "Ocre":
            self.show_placeholder(
                "Ocre",
                "Le module Ocre sera intégré ici.",
                "Outils",
            )

    def open_stuffs_tab(self, label: str) -> None:
        labels = (
            "PvM",
            "PvP",
            "Builders",
        )

        self.configure_module_subnav(
            "Stuffs",
            labels,
            label,
            self.open_stuffs_tab,
        )

        self.page_nav_group["Equipement"] = "Stuffs"

        page = self.ensure_page_loaded("Equipement")

        if page is not None:
            setter = getattr(page, "set_section", None)

            if callable(setter):
                setter(label)

        self.show_page("Equipement")

    def show_placeholder(self, title: str, message: str, group: str) -> None:
        name = f"Placeholder::{title}"
        if name not in self.page_widgets:
            self.register_page(name, self.placeholder_page(title, message, badge="En travaux"))
        self.page_nav_group[name] = group
        # Use the same navigation entry point as real modules: a pending
        # lazy factory must not steal focus after an explicit placeholder click.
        self.show_page(name)

    def placeholder_page(self, title: str, message: str, badge: str = "") -> QWidget:
        return AtlasUnavailablePage(title, message, badge=badge)

    def _ensure_almanax_service(self):
        if self._almanax_service is None:
            from app.services.almanax_service import AlmanaxDataService

            service = AlmanaxDataService(self)
            service.dayAvailable.connect(self._on_almanax_day_available)
            service.dayUnavailable.connect(self._on_almanax_day_unavailable)
            service.itemIconAvailable.connect(self._on_almanax_item_icon_available)
            self._almanax_service = service
        return self._almanax_service

    def _request_almanax_day(self, day_key: str, *, refresh: bool = False) -> None:
        if not self.quit_requested:
            self._ensure_almanax_service().request_day(day_key, refresh=refresh)

    def _refresh_almanax_today(self) -> None:
        if self.quit_requested:
            return
        day_key = QDate.currentDate().toString("yyyy-MM-dd")
        self.home_page.set_almanax_loading(day_key)
        self._request_almanax_day(day_key)
        # Re-arm after every refresh (including navigation back to Home).
        # QDateTime uses local civil time, including the DST transition,
        # rather than assuming that every day lasts exactly 24 hours.
        tomorrow = QDate.currentDate().addDays(1)
        midnight = QDateTime(tomorrow, QTime(0, 0, 1))
        delay_ms = max(1000, QDateTime.currentDateTime().msecsTo(midnight))
        self._almanax_rollover_timer.start(delay_ms)

    def _on_almanax_day_available(self, day_key: str, day: object, cached: bool) -> None:
        if self.quit_requested:
            return
        if day_key == QDate.currentDate().toString("yyyy-MM-dd"):
            self.home_page.set_almanax_day(day, cached=cached)
        calendar = getattr(self, "almanax_calendar", None)
        if calendar is None or calendar.selectedDate().toString("yyyy-MM-dd") != day_key:
            return
        offering = str(getattr(day, "offering", "") or "")
        quantity = int(getattr(day, "quantity", 0) or 0)
        bonus = str(getattr(day, "bonus", "") or "")
        category = str(getattr(day, "bonus_type", "") or "")
        reward = int(getattr(day, "reward_kamas", 0) or 0)
        rows = [
            f"Offrande : {format_grouped_int(quantity)} × {offering}" if offering
            else "Offrande non renseignée par la source",
            f"Bonus : {bonus}" if bonus else "Bonus non renseigné par la source",
        ]
        if category:
            rows.append(f"Catégorie : {category}")
        if reward > 0:
            rows.append(f"Récompense : {format_grouped_int(reward)} kamas")
        self.almanax_day_detail.setText("\n".join(rows))
        self.almanax_status_badge.setText(
            "Dofusdude · cache local" if cached else "Dofusdude · Dofus 3"
        )
        self.almanax_status_badge.set_state("info" if cached else "active")

    def _on_almanax_item_icon_available(self, day_key: str, icon: QPixmap) -> None:
        if self.quit_requested:
            return
        if day_key == QDate.currentDate().toString("yyyy-MM-dd"):
            self.home_page.set_almanax_item_icon(day_key, icon)
        calendar = getattr(self, "almanax_calendar", None)
        if calendar is None or calendar.selectedDate().toString("yyyy-MM-dd") != day_key:
            return
        self.almanax_offering_icon.setPixmap(
            icon.scaled(64, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )
        self.almanax_offering_icon.show()

    def _on_almanax_day_unavailable(self, day_key: str, _reason: str) -> None:
        if self.quit_requested:
            return
        if day_key == QDate.currentDate().toString("yyyy-MM-dd"):
            self.home_page.set_almanax_unavailable(day_key)
        calendar = getattr(self, "almanax_calendar", None)
        if calendar is None or calendar.selectedDate().toString("yyyy-MM-dd") != day_key:
            return
        self.almanax_status_badge.setText("Données indisponibles")
        self.almanax_status_badge.set_state("blocked")
        self.almanax_day_detail.setText(
            "Aucune offrande ni bonus sourcé pour cette date. "
            "Vérifiez la connexion ou réessayez."
        )
        self.almanax_offering_icon.clear()
        self.almanax_offering_icon.hide()

    def create_almanax_page(self) -> QWidget:
        """Browse sourced Almanax offerings, including future calendar dates."""
        page = QWidget()
        page.setObjectName("AlmanaxPage")
        page.setProperty("atlasUnityPage", True)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 16, 24, 24)
        layout.setSpacing(12)
        breadcrumb = AtlasBreadcrumb(compact=True)
        breadcrumb_home = AtlasButton("Accueil", variant="guide_breadcrumb")
        breadcrumb_home.clicked.connect(lambda: self.show_page("Home"))
        breadcrumb.row.addWidget(breadcrumb_home)
        breadcrumb.add_separator()
        breadcrumb.add_current("Almanax")
        apply_unity_panel_shadow(breadcrumb)
        layout.addWidget(breadcrumb)
        layout.addWidget(AtlasPageTitle("Almanax"))
        self.almanax_status_badge = AtlasStatusBadge(
            "Chargement des données…", state="neutral",
        )
        layout.addWidget(self.almanax_status_badge, 0, Qt.AlignLeft)
        self.almanax_calendar = QCalendarWidget(page)
        calendar = self.almanax_calendar
        calendar.setObjectName("AlmanaxCalendar")
        calendar.setFirstDayOfWeek(Qt.Monday)
        apply_unity_calendar_weekdays(calendar)
        calendar.setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
        calendar.setGridVisible(True)
        calendar.setSelectedDate(QDate.currentDate())
        calendar.setMaximumWidth(680)
        apply_unity_panel_shadow(calendar)
        layout.addWidget(calendar, 0, Qt.AlignHCenter)

        day_nav = QHBoxLayout()
        day_nav.setContentsMargins(0, 0, 0, 0)
        day_nav.addStretch()
        previous_day = AtlasButton("‹ Jour précédent", variant="secondary")
        previous_day.setObjectName("AlmanaxPreviousDayButton")
        previous_day.clicked.connect(
            lambda: calendar.setSelectedDate(calendar.selectedDate().addDays(-1))
        )
        day_nav.addWidget(previous_day)
        today_button = AtlasButton("Aujourd’hui", variant="secondary")
        today_button.setObjectName("AlmanaxTodayButton")
        today_button.clicked.connect(
            lambda: calendar.setSelectedDate(QDate.currentDate())
        )
        day_nav.addWidget(today_button)
        next_day = AtlasButton("Jour suivant ›", variant="secondary")
        next_day.setObjectName("AlmanaxNextDayButton")
        next_day.clicked.connect(
            lambda: calendar.setSelectedDate(calendar.selectedDate().addDays(1))
        )
        day_nav.addWidget(next_day)
        day_nav.addStretch()
        layout.addLayout(day_nav)

        self.almanax_selected_date_label = QLabel(page)
        self.almanax_selected_date_label.setObjectName("AlmanaxSelectedDate")
        self.almanax_selected_date_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.almanax_selected_date_label)
        self.almanax_offering_icon = QLabel(page)
        self.almanax_offering_icon.setObjectName("AlmanaxOfferingIcon")
        self.almanax_offering_icon.setFixedSize(64, 64)
        self.almanax_offering_icon.setAlignment(Qt.AlignCenter)
        self.almanax_offering_icon.hide()
        layout.addWidget(self.almanax_offering_icon, 0, Qt.AlignHCenter)
        self.almanax_day_detail = QLabel("Chargement de l'offrande et du bonus…", page)
        self.almanax_day_detail.setObjectName("AlmanaxDayDetails")
        self.almanax_day_detail.setWordWrap(True)
        self.almanax_day_detail.setAlignment(Qt.AlignCenter)
        self.almanax_day_detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.almanax_day_detail)

        source = QLabel("Source : Dofusdude · Dofus 3 · données communautaires", page)
        source.setObjectName("MutedLabel")
        source.setAlignment(Qt.AlignCenter)
        layout.addWidget(source)

        refresh_button = AtlasButton("Actualiser", variant="secondary")
        refresh_button.setObjectName("AlmanaxRefreshButton")
        refresh_button.clicked.connect(
            lambda: self._request_almanax_day(
                calendar.selectedDate().toString("yyyy-MM-dd"), refresh=True,
            )
        )
        layout.addWidget(refresh_button, 0, Qt.AlignHCenter)

        def update_date() -> None:
            self.almanax_selected_date_label.setText(
                calendar.selectedDate().toString("dddd d MMMM yyyy")
            )
            self.almanax_status_badge.setText("Chargement des données…")
            self.almanax_status_badge.set_state("neutral")
            self.almanax_day_detail.setText(
                "Recherche des données pour le jour sélectionné…"
            )
            self.almanax_offering_icon.clear()
            self.almanax_offering_icon.hide()
            self._request_almanax_day(
                calendar.selectedDate().toString("yyyy-MM-dd")
            )

        calendar.selectionChanged.connect(update_date)
        update_date()
        layout.addStretch(1)
        return page

    def create_settings_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("SettingsPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        title = AtlasPageTitle("Paramètres")
        layout.addWidget(title)
        self.settings_topmost_check = QCheckBox("Toujours au premier plan")
        self.settings_topmost_check.setChecked(self.topmost_enabled)
        self.settings_topmost_check.toggled.connect(self.set_topmost)
        layout.addWidget(self.settings_topmost_check)
        info = QLabel("Les autres paramètres seront regroupés ici progressivement.")
        info.setObjectName("MutedLabel")
        info.setWordWrap(True)
        layout.addWidget(info)
        developer_button = AtlasButton("Dev · Bibliothèque UI Unity", variant="secondary")
        developer_button.setToolTip(
            "Prévisualiser les vrais composants UI communs et tester leurs clics."
        )
        developer_button.clicked.connect(lambda: self.show_page("Dev UI"))
        layout.addWidget(developer_button)
        layout.addStretch(1)
        return page

    def create_dev_ui_page(self) -> QWidget:
        from app.pages.dev_ui_page import DevUiPage

        return DevUiPage(on_back=lambda: self.show_page("Settings"))

    def loading_page(self, name: str) -> QWidget:
        page = QWidget()
        if unity_enabled():
            page.setProperty("atlasUnityPage", True)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 6, 8, 8)
        title = AtlasPageTitle(name)
        layout.addWidget(title)
        label = QLabel("Préparation...")
        label.setObjectName("CompactLabel")
        label.setAlignment(Qt.AlignCenter)
        layout.addWidget(label, 1)
        return page

    def register_page(self, name: str, page: QWidget) -> int:
        # The shell paints the wallpaper once; page roots must not hide it.
        if unity_enabled():
            page.setProperty("atlasUnityPage", True)
        index = self.stack.addWidget(page)
        self.page_indexes[name] = index
        self.page_widgets[name] = page
        self.pages.append((name, page))
        return index

    def show_page(self, name: str) -> None:
        if self.quit_requested:
            return
        self._navigation_generation += 1
        generation = self._navigation_generation
        self.pending_page_name = name
        if name == "Home":
            self.refresh_global_characters()
            if self._post_preload_services_started:
                self._refresh_almanax_today()
        if name in self.page_factories:
            self._schedule_owned_callback(0, lambda: self.ensure_pending_page_loaded(name, generation))
            return
        if name in self.page_widgets:
            self.ensure_pending_page_loaded(name, generation)
            return
        if not self._is_pending_navigation(name, generation):
            return
        self.pending_page_name = ""
        self.switch_to_page(name)

    def switch_to_page(self, name: str) -> None:
        group = self.page_nav_group.get(name, "")

        if group not in {"Outils", "Stuffs"}:
            self.hide_module_subnav()

        index = self.page_indexes.get(name)
        if index is None:
            return
        self.stack.setCurrentIndex(index)
        release_abandoned_preload_priority(self, name)
        group = self.page_nav_group.get(name, "")
        self.refresh_nav_selection(group)
        if name == "Home":
            release_context = getattr(self.home_page, "release_encyclopedia_context", None)
            if callable(release_context):
                release_context(preserve_display=True)
            # Encyclopedia is reconstructible from compact stores. Destroy the
            # whole page on Home instead of retaining its Qt/runtime shell.
            self.release_reconstructible_page("Quetes", self.create_encyclopedia_page)
            self.release_reconstructible_page("Craft", self.create_craft_page)
            self.release_reconstructible_page("Equipement", self.create_equipment_page)
            self.release_reconstructible_page("Dev UI", self.create_dev_ui_page)
            # The cartography canvas is reconstructible; keep only the last
            # selected world/map and history, never the loaded Qt widget tree.
            # Active I/O deliberately prevents hibernation until a safe visit.
            self._hibernate_world_scan_on_home()
            # Dynamically generated "not implemented" screens are cheap but
            # otherwise accumulate for the whole session. Recreate on demand.
            self.release_transient_placeholders()
            # deleteLater() tears down the Qt side, but signal/layout cycles can
            # keep Python wrappers alive until a generational GC eventually runs.
            # Flush deferred deletes once Home is visible, then collect only the
            # now-unreachable wrappers. This is lifecycle cleanup, not a working-
            # set trim: live caches/providers have already been explicitly released.
            self._schedule_owned_callback(0, self.collect_released_page_cycles)
            self.home_page.refresh_progress()
        elif name == "Quetes":
            page = self.page_widgets.get("Quetes")
            if "Quetes" not in self.page_factories and isinstance(
                page, _resolve_encyclopedia_page()
            ):
                page.set_character_key(self.current_character_key)
                if (self.current_character_key
                        and getattr(self, "_pending_network_progress_character", "")
                        == self.current_character_key):
                    current = page.tabs.currentWidget()
                    refresh = getattr(current, "refresh_external_progress", None)
                    if callable(refresh):
                        refresh()
                        self._pending_network_progress_character = ""
            self._schedule_owned_callback(0, self.finish_pending_encyclopedia_tab)
            self._schedule_owned_callback(0, self.finish_pending_guide_target)

    def _hibernate_world_scan_on_home(self) -> None:
        # Worker completion is queued from the map pane. If the player
        # navigated away from Home in the meantime, keep their live page.
        if self.stack.currentWidget() is not self.page_widgets.get("Home"):
            return
        if self.pending_page_name == "Scan Monde":
            return
        if "Scan Monde" in self.page_factories:
            return
        page = self.page_widgets.get("Scan Monde")
        snapshot = getattr(page, "export_lightweight_navigation_state", None)
        if not callable(snapshot):
            return
        state = snapshot()
        if not isinstance(state, dict):
            # A map worker may still be computing a generation. Do not tear
            # down its Qt receiver or discard the pending result.
            return
        self._world_scan_return_state = state
        self.release_reconstructible_page("Scan Monde", self.create_world_scan_page)

    def _on_world_scan_load_finished(self, _generation: int, _payload: object) -> None:
        """Finish a previously deferred Home eviction after map I/O completes."""
        if self.stack.currentWidget() is self.page_widgets.get("Home"):
            # Let WorldScanPanel first apply or defer its worker result and
            # start any coalesced request; never delete a receiver mid-signal.
            self._schedule_owned_callback(0, self._hibernate_world_scan_on_home)

    @staticmethod
    def collect_released_page_cycles() -> None:
        """Finalize deferred Qt deletion and reclaim unreachable wrapper cycles."""

        QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        gc.collect()

    def release_reconstructible_page(
        self,
        name: str,
        factory: Callable[[], QWidget],
    ) -> None:
        """Replace a loaded heavy page with its tiny lazy slot."""

        if name in self.page_factories:
            return
        page = self.page_widgets.get(name)
        if page is None or page is self.stack.currentWidget():
            return
        index = self.stack.indexOf(page)
        if index < 0:
            return
        release = getattr(page, "release_runtime", None)
        if callable(release):
            release()
        placeholder = self.loading_page(name)
        self.stack.removeWidget(page)
        self.stack.insertWidget(index, placeholder)
        self.page_widgets[name] = placeholder
        self.page_factories[name] = factory
        self.pages = [
            (page_name, placeholder if page_name == name else widget)
            for page_name, widget in self.pages
        ]
        page.deleteLater()
        self.rebuild_page_indexes()

    def release_transient_placeholders(self) -> None:
        """Drop transient navigation-only screens; keep real modules intact."""

        removed = False
        for name, page in tuple(self.page_widgets.items()):
            if not name.startswith("Placeholder::"):
                continue
            if self.stack.currentWidget() is page:
                continue
            self.stack.removeWidget(page)
            self.page_widgets.pop(name, None)
            self.page_nav_group.pop(name, None)
            self.page_factories.pop(name, None)
            self.pages = [
                (page_name, widget)
                for page_name, widget in self.pages
                if page_name != name
            ]
            page.deleteLater()
            removed = True
        if removed:
            self.rebuild_page_indexes()

    def _is_pending_navigation(self, name: str, generation: int) -> bool:
        return (
            not self.quit_requested
            and self.pending_page_name == name
            and self._navigation_generation == generation
        )

    def ensure_pending_page_loaded(self, name: str, generation: int) -> QWidget | None:
        if not self._is_pending_navigation(name, generation):
            return None
        page = self.ensure_page_loaded(name)
        if page is None or not self._is_pending_navigation(name, generation):
            return None
        if not self.page_ready_for_navigation(page):
            if not self.prepare_page_for_navigation(name, page):
                return None
        return self.finish_pending_navigation(name, generation)

    def ensure_active_page_loaded(self, name: str) -> QWidget | None:
        if self.active_page_name() != name:
            return None
        page = self.ensure_page_loaded(name)
        if page is not None:
            self.switch_to_page(name)
        return page

    def page_ready_for_navigation(self, page: QWidget) -> bool:
        ready = getattr(page, "is_navigation_ready", None)
        if callable(ready):
            return bool(ready())
        return True

    def prepare_page_for_navigation(self, name: str, page: QWidget) -> bool:
        prepare = getattr(page, "prepare_for_navigation", None)
        if not callable(prepare):
            return True
        generation = self._navigation_generation
        return bool(prepare(lambda: self.finish_pending_navigation(name, generation)))

    def finish_pending_navigation(self, name: str, generation: int) -> QWidget | None:
        if not self._is_pending_navigation(name, generation) or name in self.page_factories:
            return None
        page = self.page_widgets.get(name)
        if page is None or not self.page_ready_for_navigation(page):
            return None
        self.pending_page_name = ""
        self.switch_to_page(name)
        return page

    def refresh_nav_selection(self, active_group: str) -> None:
        for button, group in self.nav_buttons:
            button.set_variant(
                "navigation_active" if group == active_group and active_group else "navigation"
            )

    def ensure_page_loaded(self, name: str) -> QWidget | None:
        factory = self.page_factories.get(name)
        if factory is None:
            return self.page_widgets.get(name)
        old_page = self.page_widgets.get(name)
        index = self.page_indexes.get(name, self.stack.count())
        page = factory()
        if page is None:
            return None
        if unity_enabled():
            page.setProperty("atlasUnityPage", True)
        self.page_factories.pop(name, None)
        self.stack.insertWidget(index, page)
        if old_page is not None and self.stack.currentWidget() is old_page:
            self.stack.setCurrentWidget(page)
        self.page_widgets[name] = page
        self.pages = [(page_name, page if page_name == name else widget) for page_name, widget in self.pages]
        if old_page is not None:
            self.stack.removeWidget(old_page)
            old_page.deleteLater()
        self.page_indexes = {page_name: self.stack.indexOf(widget) for page_name, widget in self.page_widgets.items()}
        return page

    def create_world_scan_page(self) -> QWidget:
        from app.ui.world_scan_panel import WorldScanPanel

        panel = WorldScanPanel(self.set_status)
        panel.cartographyLoadFinished.connect(self._on_world_scan_load_finished)
        state = self._world_scan_return_state
        if isinstance(state, dict):
            panel.restore_navigation_state(state)
            self._world_scan_return_state = None
        return panel

    def create_organizer_page(self) -> QWidget:
        organizer_type = _resolve_organizer_page()
        return organizer_type(
            self.set_status,
            self.reload_runtime,
            self.stop_runtime,
            self.launch_auto_group,
            self.launch_travel,
            self.launch_zaap,
            sessions_changed_callback=self.refresh_global_characters,
            active_session_callback=self.on_organizer_active_window,
            next_character_callback=self.launch_next_character,
            previous_character_callback=self.launch_previous_character,
            mirror_arm_callback=self.toggle_mirror,
        )

    def create_craft_page(self) -> QWidget:
        preload = self.preload_results.get("craft")
        ready = (
            isinstance(preload, dict)
            and isinstance(preload.get("items"), list)
            and not preload.get("errors")
            and not preload.get("_skipped_reason")
            and preload.get("_prepared") is not False
            and (
                bool(preload.get("items"))
                or (
                    preload.get("_lazy_items") is True
                    and preload.get("_prepared") is True
                )
            )
        )
        if ready:
            self.preload_results.pop("craft", None)
        else:
            self.start_preload("craft", user_requested=True)
        page = _resolve_craft_page()(
            self.set_status,
            preload=preload if ready else None,
            defer_runtime=not ready,
        )
        # Keep the historical CraftPage constructor contract for legacy
        # shell substitutes; the actual page exposes an optional retry hook.
        if hasattr(page, "retry_preload_callback"):
            page.retry_preload_callback = lambda: self.start_preload(
                "craft", user_requested=True
            )
        return page

    def create_equipment_page(self) -> QWidget:
        return _resolve_equipment_page()(self.set_status)

    def create_encyclopedia_page(self) -> QWidget | None:
        start_preload = getattr(self, "start_preload", None)
        if callable(start_preload):
            start_preload("quests", user_requested=True)
            if self.pending_guide_target or self.pending_encyclopedia_tab in {
                GUIDES_TAB,
                ACHIEVEMENTS_TAB,
            }:
                start_preload("encyclopedia", user_requested=True)
        encyclopedia_page_type = _resolve_encyclopedia_page()
        quest_provider_type = _resolve_quest_provider()
        preload = self.preload_results.get("quests")
        catalog = preload.get("catalog") if isinstance(preload, dict) else None
        owned_items = preload.get("owned_items") if isinstance(preload, dict) else None
        achievement_provider = preload.get("achievement_provider") if isinstance(preload, dict) else None
        guide_provider = preload.get("guide_provider") if isinstance(preload, dict) else None
        quest_graph = preload.get("quest_graph") if isinstance(preload, dict) else None
        guide_progress_by_guide = preload.get("guide_progress_by_guide") if isinstance(preload, dict) else None
        guide_progress_character_key = preload.get("guide_progress_character_key") if isinstance(preload, dict) else ""
        resolved_catalog = (
            catalog
            if catalog is not None
            and hasattr(catalog, "quests")
            and hasattr(catalog, "by_id")
            else None
        )
        quest_provider = (
            quest_provider_type(catalog=resolved_catalog)
            if resolved_catalog is not None
            else quest_provider_type()
        )
        resolved_achievement = (
            achievement_provider
            if achievement_provider is not None
            and bool(getattr(achievement_provider, "_loaded", False))
            else None
        )
        resolved_guide = (
            guide_provider
            if guide_provider is not None
            and bool(getattr(guide_provider, "_loaded", False))
            else None
        )
        resolved_graph = quest_graph
        page = encyclopedia_page_type(
            self.set_status,
            quest_provider=quest_provider,
            achievement_provider=resolved_achievement,
            guide_provider=resolved_guide,
            quest_graph=resolved_graph,
            guide_progress_by_guide=guide_progress_by_guide if isinstance(guide_progress_by_guide, dict) else None,
            guide_progress_character_key=str(guide_progress_character_key or ""),
            owned_items=owned_items if isinstance(owned_items, dict) else None,
            related_data_ready_callback=self.on_encyclopedia_related_data_ready,
            initial_tab=self.pending_encyclopedia_tab or (GUIDES_TAB if self.pending_guide_target else QUESTS_TAB),
        )
        page.set_character_key(self.current_character_key)
        return page

    def on_encyclopedia_related_data_ready(
        self,
        achievement_provider: Any,
        guide_provider: Any,
    ) -> None:
        # Home no longer owns the rich Encyclopedia runtime. Network validation
        # gets its own tiny SQLite-backed Quest context and cold compact
        # providers, so returning Home can release the UI/runtime graphs fully.
        bridge = getattr(self.home_page, "network_bridge", None)
        configure_compact = getattr(bridge, "configure_compact_context", None)
        if callable(configure_compact):
            try:
                configure_compact()
            except Exception:
                LOGGER.exception("Compact network Encyclopedia context unavailable.")
        release_context = getattr(self.home_page, "release_encyclopedia_context", None)
        if callable(release_context):
            release_context(preserve_display=True)

    def hydrate_preloaded_pages(self) -> None:
        quests = self.preload_results.get("quests")
        if isinstance(quests, dict):
            self.apply_home_preload_update(quests)

    def active_page_name(self) -> str:
        current = self.stack.currentWidget()
        for name, widget in self.page_widgets.items():
            if widget is current:
                return name
        return ""

    def rebuild_page_indexes(self) -> None:
        self.page_indexes = {
            page_name: self.stack.indexOf(widget)
            for page_name, widget in self.page_widgets.items()
        }

    def start_startup_preload_sequence(self) -> None:
        """Run the visible startup preload in deterministic module order."""

        popup = getattr(self, "preload_popup", None)
        if popup is not None:
            popup.begin(dict(self.preload_states))

        with self.preload_state_lock:
            states = dict(self.preload_states)

        if states.get("quests") == PRELOAD_IDLE:
            self.start_preload("quests")
            return
        if states.get("encyclopedia") == PRELOAD_IDLE:
            self.start_preload("encyclopedia")
            return
        if states.get("craft") == PRELOAD_IDLE:
            self.start_preload("craft")
            return
        self.refresh_preload_popup()

    def refresh_preload_popup(self) -> None:
        popup = getattr(self, "preload_popup", None)
        if popup is not None:
            popup.update_states(dict(self.preload_states))

    def _reveal_after_preload(self) -> None:
        """Show Home once the Quest base is terminal; finish other warmups in background."""
        if self._home_revealed or self.preload_states.get("quests") not in {
            PRELOAD_READY, PRELOAD_FAILED,
        }:
            return
        self._home_revealed = True
        self.show()
        record_startup_event("home_visible")
        app = QApplication.instance()
        if app is not None:
            app.setQuitOnLastWindowClosed(True)
        if self.topmost_enabled:
            self.apply_topmost_state(True)
        # Avoid competing with the disposable preload workers for CPU/RAM:
        # service startup is deferred until *all* warmups are terminal.
        self._start_post_preload_services()
        LOGGER.info("[main] Home shown; remaining preloads continue in background")

    def _start_post_preload_services(self) -> None:
        """Start secondary services exactly once, after all warmup workers exit."""
        if not self._home_revealed or not self.preload_finished:
            return
        if self._post_preload_services_started:
            return
        self._post_preload_services_started = True
        record_startup_event("preload_complete")
        self._schedule_owned_callback(POST_RENDER_RUNTIME_DELAY_MS, self.start_runtime)
        if os.environ.get("QT_QPA_PLATFORM", "").strip().casefold() != "offscreen":
            self._schedule_owned_callback(POST_RENDER_NETWORK_DELAY_MS, self.start_network_tracking)
            # Real Almanax data is optional; never compete with initial preload.
            self._schedule_owned_callback(1200, self._refresh_almanax_today)
        if EQUIPMENT_PRELOAD_DELAY_MS > 0:
            self._schedule_owned_callback(EQUIPMENT_PRELOAD_DELAY_MS, self.preload_equipment_page)

    def start_preload(
        self,
        target: str = "quests",
        *,
        user_requested: bool = False,
        prefer_quests: bool | None = None,
    ) -> None:
        if prefer_quests is not None:
            target = "quests" if prefer_quests else "craft"
        task = str(target or "").strip().casefold()
        result_key = task

        with self.preload_state_lock:
            loading_tasks = [
                key
                for key, state in self.preload_states.items()
                if state == PRELOAD_LOADING and key != task
            ]
        if loading_tasks:
            if user_requested:
                self.preload_user_tasks.add(task)
            self._schedule_preload_retry(
                task,
                user_requested=user_requested,
                delay_ms=180,
            )
            return

        if task == "encyclopedia":
            with self.preload_state_lock:
                quest_state = self.preload_states.get("quests", PRELOAD_IDLE)
            if quest_state in {PRELOAD_IDLE, PRELOAD_LOADING}:
                if quest_state == PRELOAD_IDLE:
                    self.start_preload("quests", user_requested=user_requested)
                self._schedule_preload_retry(
                    "encyclopedia",
                    user_requested=user_requested,
                    delay_ms=180,
                )
                return
            # Serialize heavyweight cache builders: Encyclopedia warmup starts
            # only after the Quest disk cache worker has exited.
            builder = lambda: build_quest_related_preload(None)
            result_key = "quests"
        else:
            builders: dict[str, Callable[[], dict[str, Any]]] = {
                "quests": lambda: build_quest_preload(include_related=False),
                "craft": build_craft_preload,
            }
            builder = builders.get(task)  # type: ignore[assignment]
            if builder is None:
                return

        with self.preload_state_lock:
            if self.preload_states.get(task) in {PRELOAD_LOADING, PRELOAD_READY}:
                if user_requested and self.preload_states.get(task) == PRELOAD_LOADING:
                    self.preload_user_tasks.add(task)
                return
            if not user_requested and self.preload_user_tasks:
                self._schedule_preload_retry(
                    task,
                    user_requested=False,
                    delay_ms=250,
                )
                return
            self.preload_states[task] = PRELOAD_LOADING
            if user_requested:
                self.preload_user_tasks.add(task)
            self.preload_started = True
            self.preload_finished = False
        self.refresh_preload_popup()

        def worker() -> None:
            # User starts keep normal priority but register their worker, so
            # leaving the page can demote it (see switch_to_page). With the
            # priority bridge the live foreground mark decides at registration,
            # so a page left before the worker starts no longer forces it.
            bridged = isinstance(self.preload_user_tasks, PreloadUserTaskSet)
            priority = (
                background_io_priority(foreground=not bridged)
                if user_requested
                else background_io_priority()
            )
            try:
                with priority:
                    payload = builder()
                self.preload_queue.put(
                    {result_key: payload, "_preload_task": task, "_complete": True}
                )
            except Exception as exc:
                LOGGER.exception("Préchargement asynchrone interrompu (%s).", task)
                self.preload_queue.put(
                    {
                        result_key: {"errors": [str(exc)]},
                        "_preload_task": task,
                        "_fatal_error": str(exc),
                        "_complete": True,
                    }
                )

        Thread(
            target=worker,
            name=f"DofusAtlasPreload-{task}",
            daemon=True,
        ).start()
        self.preload_poll_timer.start()

    def collect_preload_result(self) -> None:
        # The poll timer fires while long-running external warmup work is still
        # pending. Avoid allocating/catching Queue.Empty on every idle tick.
        if self.preload_queue.empty():
            return

        handled = False
        completed_tasks: list[str] = []
        fatal_error = ""
        errors: list[str] = []

        while True:
            try:
                result = self.preload_queue.get_nowait()
            except Empty:
                break
            handled = True
            task = str(result.pop("_preload_task", "") or "")
            result.pop("_complete", None)
            task_error = str(result.pop("_fatal_error", "") or "")
            payload_key = "quests" if task in {"quests", "encyclopedia"} else task
            task_payload = result.get(payload_key) if isinstance(result, dict) else None
            payload_errors = task_payload.get("errors") if isinstance(task_payload, dict) else None
            payload_error = (
                str(payload_errors[0])
                if isinstance(payload_errors, list) and payload_errors
                else ""
            )
            if task == "craft" and isinstance(task_payload, dict) and not payload_error:
                payload_error = str(task_payload.get("_skipped_reason") or "")
                if not payload_error and task_payload.get("_prepared") is not True:
                    payload_error = "catalogue Craft non validé"
            task_failed = bool(task_error or payload_error)
            if task == "craft" and payload_error and payload_error not in errors:
                errors.append(payload_error)
            fatal_error = task_error or fatal_error
            if task:
                completed_tasks.append(task)
                with self.preload_state_lock:
                    self.preload_user_tasks.discard(task)
                    self.preload_states[task] = (
                        PRELOAD_FAILED if task_failed else PRELOAD_READY
                    )
            self.merge_preload_result(result)
            self.refresh_preload_popup()
            quests = self.preload_results.get("quests")
            if isinstance(quests, dict):
                self.apply_home_preload_update(quests)
                self.apply_encyclopedia_preload_update(quests)
            craft = result.get("craft") if isinstance(result, dict) else {}
            result_quests = result.get("quests") if isinstance(result, dict) else {}
            if isinstance(craft, dict):
                errors.extend(craft.get("errors") or [])
                self.apply_craft_preload_update(craft)
            if isinstance(result_quests, dict):
                errors.extend(result_quests.get("errors") or [])

            if task == "quests":
                if self.preload_states.get("encyclopedia") == PRELOAD_IDLE:
                    user_waiting = (
                        self.pending_page_name == "Quetes"
                        or self.active_page_name() == "Quetes"
                    )
                    self._schedule_owned_callback(
                        0,
                        lambda priority=user_waiting: self.start_preload(
                            "encyclopedia",
                            user_requested=priority,
                        ),
                    )
            elif task == "encyclopedia":
                if self.preload_states.get("craft") == PRELOAD_IDLE:
                    user_waiting = (
                        self.pending_page_name == "Craft"
                        or self.active_page_name() == "Craft"
                    )
                    self._schedule_owned_callback(
                        0,
                        lambda priority=user_waiting: self.start_preload(
                            "craft",
                            user_requested=priority,
                        ),
                    )

        if not handled:
            return

        with self.preload_state_lock:
            loading = any(
                state == PRELOAD_LOADING for state in self.preload_states.values()
            )
            self.preload_started = loading
            self.preload_finished = all(
                state in {PRELOAD_READY, PRELOAD_FAILED}
                for state in self.preload_states.values()
            )
        self.refresh_preload_popup()
        if not self._home_revealed and self.preload_states.get("quests") in {
            PRELOAD_READY, PRELOAD_FAILED,
        }:
            self.preload_popup.handoff()
        if self.preload_finished:
            self._start_post_preload_services()
        if not loading:
            self.preload_poll_timer.stop()
        if fatal_error:
            self.set_status(f"Préchargement interrompu : {fatal_error}")
        elif errors:
            self.set_status("Prechargement partiel, certains modules resteront charges a la demande.")
        else:
            merged_craft = self.preload_results.get("craft")
            craft_count = len(merged_craft.get("items", [])) if isinstance(merged_craft, dict) else 0
            merged_quests = self.preload_results.get("quests")
            quest_catalog = merged_quests.get("catalog") if isinstance(merged_quests, dict) else None
            quest_rows = getattr(quest_catalog, "quests", ()) if quest_catalog is not None else ()
            quest_count = len(quest_rows or ())
            if quest_count == 0 and isinstance(merged_quests, dict):
                quest_count = max(0, int(merged_quests.get("catalog_count") or 0))
            page = self.page_widgets.get("Quetes")
            if (
                quest_count == 0
                and "Quetes" not in self.page_factories
                and isinstance(page, _resolve_encyclopedia_page())
                and page.quest_page is not None
            ):
                quest_count = len(page.quest_page.catalog.quests)
            if craft_count or quest_count:
                self.set_status(
                    f"Prechargement pret ({craft_count} crafts, {quest_count} quetes)."
                )
            else:
                self.set_status(
                    f"Prechargement pret ({', '.join(completed_tasks) or 'données'})."
                )
        if not fatal_error:
            self.hydrate_active_preloaded_page()

    def merge_preload_result(self, result: dict[str, Any]) -> None:
        for key, value in result.items():
            current = self.preload_results.get(key)
            if isinstance(current, dict) and isinstance(value, dict):
                current.update(value)
            else:
                self.preload_results[key] = value

    def apply_craft_preload_update(self, craft: dict[str, Any]) -> None:
        page = self.page_widgets.get("Craft")
        if "Craft" in self.page_factories or not isinstance(
            page, _resolve_craft_page()
        ):
            return
        if page.hydrate_runtime(craft):
            self.preload_results.pop("craft", None)
            return
        errors = craft.get("errors") if isinstance(craft, dict) else None
        message = (
            str(errors[0]) if isinstance(errors, list) and errors
            else str(craft.get("_skipped_reason") or "catalogue Craft indisponible")
        )
        page.show_runtime_error(message)

    def apply_home_preload_update(self, quests: dict[str, Any]) -> None:
        # Disk-only preload payloads deliberately carry no live Encyclopedia
        # objects. Do not call into Home for an all-None update: that path would
        # import the complete provider/catalogue runtime into Atlas merely to
        # discover that there is no context to apply.
        if not any(
            quests.get(key) is not None
            for key in ("catalog", "guide_provider", "achievement_provider")
        ):
            return
        self.home_page.apply_encyclopedia_context(
            catalog=quests.get("catalog"),
            guide_provider=quests.get("guide_provider"),
            achievement_provider=quests.get("achievement_provider"),
        )

    def apply_encyclopedia_preload_update(self, quests: dict[str, Any]) -> None:
        page = self.page_widgets.get("Quetes")
        if "Quetes" in self.page_factories or not isinstance(
            page, _resolve_encyclopedia_page()
        ):
            return
        apply_update = getattr(page, "apply_preloaded_related_data", None)
        if callable(apply_update):
            apply_update(
                achievement_provider=quests.get("achievement_provider"),
                guide_provider=quests.get("guide_provider"),
                quest_graph=quests.get("quest_graph"),
                guide_progress_by_guide=quests.get("guide_progress_by_guide"),
                guide_progress_character_key=str(quests.get("guide_progress_character_key") or ""),
            )

    def hydrate_active_preloaded_page(self) -> None:
        pending_name = self.pending_page_name
        if pending_name in self.page_factories:
            generation = self._navigation_generation
            self._schedule_owned_callback(
                0,
                lambda: self.ensure_pending_page_loaded(pending_name, generation),
            )
            return
        active_name = self.active_page_name()
        if active_name in self.page_factories:
            self.ensure_page_loaded(active_name)

    def preload_equipment_page(self) -> None:
        if "Equipement" in self.page_factories:
            self.ensure_page_loaded("Equipement")
            return
        page = self.page_widgets.get("Equipement")
        if page is None or self.page_ready_for_navigation(page):
            return
        self.prepare_page_for_navigation("Equipement", page)

    def setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        icon = self.shell_icon
        if icon.isNull():
            icon = self.windowIcon()
        self.tray_icon = QSystemTrayIcon(icon, self)
        self.tray_icon.setToolTip(APP_NAME)
        menu = QMenu()
        show_action = menu.addAction("Afficher")
        hide_action = menu.addAction("Masquer")
        quit_action = menu.addAction("Fermer")
        show_action.triggered.connect(self.restore_from_tray)
        hide_action.triggered.connect(self.hide_to_tray)
        quit_action.triggered.connect(self.quit_from_tray)
        self.tray_icon.setContextMenu(menu)
        self.tray_icon.activated.connect(self.on_tray_activated)
        self.tray_icon.show()

    def on_tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.restore_from_tray()

    def hide_to_tray(self) -> None:
        if self.tray_icon is None:
            self.showMinimized()
            self.set_status("Dofus Atlas reduit dans la barre des taches.")
            return
        self.hide()
        self.tray_icon.showMessage(APP_NAME, "Dofus Atlas reste actif ici.", QSystemTrayIcon.Information, 1200)
        self.set_status("Dofus Atlas reduit dans la zone de notification.")

    def restore_from_tray(self, *, native_foreground: bool = False) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()
        if native_foreground and QApplication.platformName() == "windows":
            from app.core.logger import get_runtime_logger
            from app.windows.focus import activate_window

            activate_window(
                int(self.winId()), 0, 1, 0, get_runtime_logger(),
                "Restaurer Dofus Atlas", own_window=True,
            )
        # Restoring a hidden window does not switch the current Atlas page:
        # replay its deferred network refresh once the Qt widget is visible.
        pending = getattr(self, "_pending_network_progress_character", "")
        if pending and pending == self.current_character_key:
            self._schedule_owned_callback(
                0, lambda key=pending: self.on_network_progress_changed(key),
            )

    def quit_from_tray(self) -> None:
        self.quit_requested = True
        self.close()

    def apply_style(self) -> None:
        style = atlas_stylesheet()
        app = QApplication.instance()
        if app is not None:
            if app.styleSheet() != style:
                app.setStyleSheet(style)
            return
        self.setStyleSheet(style)

    def set_status(self, text: str) -> None:
        message = str(text or "").strip()
        if not message:
            return
        self.last_status_text = message
        LOGGER.info("[status] %s", message)
        important_tokens = (
            "erreur",
            "impossible",
            "indisponible",
            "partiel",
            "interrompu",
            "bloqu",
            "droits insuffisants",
            "aucune session",
        )
        if self.tray_icon is not None and any(token in message.casefold() for token in important_tokens):
            self.tray_icon.showMessage(APP_NAME, message, QSystemTrayIcon.Warning, 5000)

    def set_topmost(self, enabled: bool) -> None:
        self.topmost_enabled = bool(enabled)
        profiles = read_json(PROFILE_FILE, default_profiles())
        if not isinstance(profiles, dict):
            profiles = default_profiles()
        profiles[KEY_TOPMOST] = self.topmost_enabled
        write_json(PROFILE_FILE, profiles)
        self.apply_topmost_state(enabled)
        self.update_topmost_button()

    def apply_topmost_state(self, enabled: bool) -> None:
        if os.name == "nt":
            hwnd = int(self.winId())
            if hwnd:
                hwnd_topmost = -1
                hwnd_notopmost = -2
                swp_nosize = 0x0001
                swp_nomove = 0x0002
                swp_noactivate = 0x0010
                insert_after = hwnd_topmost if enabled else hwnd_notopmost
                ctypes.windll.user32.SetWindowPos(
                    ctypes.c_void_p(hwnd),
                    ctypes.c_void_p(insert_after),
                    0,
                    0,
                    0,
                    0,
                    0,
                    swp_nosize | swp_nomove | swp_noactivate,
                )
                return
        self.setWindowFlag(Qt.WindowStaysOnTopHint, enabled)
        self.show()

    def update_topmost_button(self) -> None:
        if hasattr(self, "settings_topmost_check"):
            with QSignalBlocker(self.settings_topmost_check):
                self.settings_topmost_check.setChecked(self.topmost_enabled)

    def update_runtime_badge(self, connected: bool) -> None:
        # UI-side callbacks (including Mirror toggle) must never override
        # the latched red emergency indicator while hooks remain installed.
        runtime = getattr(self, "runtime", None)
        lock = getattr(runtime, "macro_lock", None) if runtime is not None else None
        connected = bool(connected) and getattr(lock, "emergency_latched", False) is not True
        organizer = self.page_widgets.get("Organizer") if hasattr(self, "page_widgets") else None
        if hasattr(organizer, "set_runtime_active"):
            organizer.set_runtime_active(bool(connected))
        if hasattr(organizer, "set_mirror_arm_active"):
            runtime = getattr(self, "runtime", None)
            organizer.set_mirror_arm_active(
                getattr(runtime, "mirror_armed", False) is True
            )

    def _ensure_runtime(self) -> AtlasRuntime:
        if self.runtime is None:
            from app.core.runtime_state import AtlasRuntime

            self.runtime = AtlasRuntime(self.set_status, self.update_runtime_badge)
        return self.runtime

    def start_runtime(self) -> None:
        if self.quit_requested or self._background_services_stopped:
            return
        with self.preload_state_lock:
            user_load_in_progress = bool(self.preload_user_tasks)
        if user_load_in_progress:
            self._schedule_owned_callback(250, self.start_runtime)
            return
        if not self._runtime_client_mapping_signature():
            # No Dofus client can consume macros yet. Keep the hook/runtime
            # graph cold; refresh_global_characters() starts it as soon as a
            # client mapping appears.
            return
        self._ensure_runtime().start()

    def stop_runtime(self, temporary: bool = False) -> None:
        runtime = self.runtime
        if runtime is not None:
            # Profile/speed changes cancel the current worker but are not
            # user-triggered emergency shutdowns.
            runtime.emergency_stop(
                "reconfiguration Organizer" if temporary else "bouton stop",
                latch=not temporary,
            )

    def refresh_runtime_sessions(self) -> None:
        organizer = self.page_widgets.get("Organizer") if hasattr(self, "page_widgets") else None
        if not hasattr(organizer, "refresh_sessions_and_export"):
            return
        try:
            organizer.refresh_sessions_and_export(render=True)
            self.refresh_global_characters()
        except Exception:
            LOGGER.exception("Refresh sessions avant runtime impossible.")

    def reload_runtime(self, force_restart: bool = False) -> None:
        if self.quit_requested or self._background_services_stopped:
            return
        self.refresh_runtime_sessions()
        if self.quit_requested or self._background_services_stopped:
            return
        runtime = self._ensure_runtime()
        if force_restart and not runtime.macro_lock.resume_after_stop():
            self.update_runtime_badge(False)
            self.set_status("Relancer impossible : attendre l'arrêt de la macro en cours.")
            return
        if not getattr(runtime, "_running", False):
            runtime.start()
        else:
            runtime.reload_hotkeys(force_restart)

    def launch_travel(self, text: str) -> None:
        self.reload_runtime()
        self._ensure_runtime().launch_travel(text)

    def launch_zaap(self, text: str, click_position=None, click_ratios=None) -> bool:
        if self.quit_requested or self._background_services_stopped:
            return False
        # Refreshing sessions invalidates the running worker's generation.
        # Refuse a second launch BEFORE any reload, not after MacroLock fails.
        runtime = self.runtime
        if runtime is not None and runtime.macro_lock.active_label:
            return False
        self.reload_runtime()
        if self.quit_requested or self._background_services_stopped:
            return False
        return bool(self._ensure_runtime().launch_zaap(
            text, click_position=click_position, click_ratios=click_ratios,
        ))

    def launch_next_character(self) -> None:
        """Direct Organizer action: reuse the live character-switching worker."""
        if self.quit_requested or self._background_services_stopped:
            return
        runtime = self._ensure_runtime()
        if self.quit_requested or self._background_services_stopped:
            return
        if getattr(runtime, "mirror_armed", False) is True:
            self.set_status("Arrêter Miroir avant de changer de personnage.")
            return
        if runtime.macro_lock.active_label:
            self.set_status("Personnage suivant indisponible : macro déjà en cours.")
            return
        if not runtime.switch_character.activate_next():
            self.set_status("Personnage suivant : aucune autre fenêtre DOFUS activable.")

    def launch_previous_character(self) -> None:
        """Use the same protected Organizer worker as Personnage suivant."""
        if self.quit_requested or self._background_services_stopped:
            return
        runtime = self._ensure_runtime()
        if self.quit_requested or self._background_services_stopped:
            return
        if getattr(runtime, "mirror_armed", False) is True:
            self.set_status("Arrêter Miroir avant de changer de personnage.")
            return
        if runtime.macro_lock.active_label:
            self.set_status("Personnage précédent indisponible : macro déjà en cours.")
            return
        if not runtime.switch_character.activate_previous():
            self.set_status("Personnage précédent : aucune autre fenêtre DOFUS activable.")

    def toggle_mirror(self) -> bool:
        """User gesture: the tab alone never authorizes Mirror delivery."""
        if self.quit_requested or self._background_services_stopped:
            return False
        runtime = self.runtime
        if runtime is None:
            self.set_status("Miroir indisponible : runtime pas encore démarré.")
            return False
        armed = runtime.toggle_mirror()
        self.update_runtime_badge(bool(
            runtime._running and runtime._admin_ok
            and getattr(runtime.macro_lock, "emergency_latched", False) is not True
        ))
        return armed is True

    def launch_auto_group(self, invite_entries: list[dict[str, object]]) -> bool:
        if self.quit_requested or self._background_services_stopped:
            return False
        runtime = self.runtime
        if runtime is not None and runtime.macro_lock.active_label:
            return False
        self.reload_runtime()
        if self.quit_requested or self._background_services_stopped:
            return False
        return bool(self._ensure_runtime().launch_auto_group(invite_entries))

    def _shutdown_background_services(self) -> None:
        if self._background_services_stopped:
            return
        self._background_services_stopped = True
        self.quit_requested = True

        organizer = self.page_widgets.get("Organizer") if hasattr(self, "page_widgets") else None
        stop_watcher = getattr(organizer, "stop_session_event_watcher", None)
        if callable(stop_watcher):
            try:
                stop_watcher()
            except RuntimeError:
                LOGGER.debug("Organizer watcher already unavailable during shutdown.", exc_info=True)

        bridge = getattr(getattr(self, "home_page", None), "network_bridge", None)
        stop_bridge = getattr(bridge, "stop", None)
        if callable(stop_bridge):
            try:
                stop_bridge()
            except RuntimeError:
                LOGGER.debug("Network bridge already unavailable during shutdown.", exc_info=True)

        if self.runtime is not None:
            self.runtime.stop()

    def ask_close_action(self) -> str:
        if self.close_prompt_visible:
            return "cancel"
        self.close_prompt_visible = True
        try:
            return CloseActionDialog(self).selected_action()
        finally:
            self.close_prompt_visible = False

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self.quit_requested:
            action = self.ask_close_action()
            if action == "minimize":
                event.ignore()
                self.hide_to_tray()
                return
            if action != "quit":
                event.ignore()
                return
            self.quit_requested = True
        self._shutdown_background_services()
        event.accept()


def main() -> int:
    record_startup_event("app_main_begin")
    guard = SingleInstanceGuard()
    if not guard.acquire():
        LOGGER.warning("[main] another Dofus Atlas instance is already running")
        return 0
    try:
        configure_logging()
        sys.excepthook = log_uncaught_exception
        LOGGER.info("[main] start argv=%s cwd=%s", sys.argv, Path.cwd())
        enable_dpi_awareness()
        configure_windows_app_id()
        app = QApplication(sys.argv)
        record_startup_event("qt_application_created")
        register_unity_fonts()
        # The only visible window during preload is a transient QDialog;
        # hiding it must never quit Qt before revealing AtlasWindow.
        app.setQuitOnLastWindowClosed(False)
        app.setApplicationName(APP_NAME)
        app.setWindowIcon(atlas_application_icon())
        splash = None
        splash_started_at = None
        if LOGO_PATH.exists() and os.environ.get("DOFUS_ATLAS_LAUNCHER_HANDOFF") != "1":
            pixmap = splash_logo_pixmap()
            splash = QSplashScreen(pixmap, Qt.Window | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus)
            splash.setAttribute(Qt.WA_TranslucentBackground, True)
            splash.setStyleSheet("background: transparent;")
            splash.setMask(pixmap.mask())
            splash.show()
            splash.raise_()
            splash.repaint()
            app.processEvents()
            splash_started_at = monotonic()
            LOGGER.info("[main] splash shown size=%sx%s", pixmap.width(), pixmap.height())
        if splash is not None:
            splash.showMessage(
                "Ouverture de l'interface...",
                Qt.AlignBottom | Qt.AlignCenter,
                QColor(unity_painted_ui_color("splash.status")),
            )
            app.processEvents()
        app.setStyleSheet(atlas_stylesheet())
        initial_preload: dict[str, Any] = {}
        LOGGER.info("[preload] main window stays hidden until functional preload finishes")
        LOGGER.info("[main] creating AtlasWindow")
        record_startup_event("atlas_window_create_begin")
        window = AtlasWindow(initial_preload=initial_preload)
        record_startup_event("atlas_window_created")
        LOGGER.info("[main] AtlasWindow created visible=%s title=%r", window.isVisible(), window.windowTitle())
        # Show only the standalone loading dialog. The normal Qt event loop
        # continues to process workers and progress without displaying Home.
        window.preload_popup.begin(dict(window.preload_states))
        record_startup_event("preload_dialog_active")
        from app.distribution.health import announce_ready
        # The responsive preload dialog proves Qt is alive to the launcher.
        # Waiting for all cache builders here would exceed its health timeout.
        QTimer.singleShot(0, announce_ready)
        QTimer.singleShot(0, lambda: record_startup_event("qt_event_loop"))
        if splash is not None and splash_started_at is not None:
            keep_splash_visible(app, splash_started_at)
            splash.close()
        result = app.exec()
        LOGGER.info("[main] app.exec finished result=%s", result)
        return result
    finally:
        guard.release()


if __name__ == "__main__":
    raise SystemExit(main())
