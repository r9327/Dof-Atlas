from __future__ import annotations

import copy
import ctypes
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path
from statistics import median
from typing import Any


SCHEMA_VERSION = 1
HOT_ROUND_TRIPS = 5
ENVIRONMENT_KEYS = ("platform", "python", "pyside", "qt_qpa_platform")
_IDLE_CAPACITY_METRIC = "idle_parent_cpu_machine_capacity_percent"


def milliseconds(started: float) -> float:
    return round((time.perf_counter() - started) * 1000.0, 2)


def git_head(root: Path) -> str:
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=root,
            capture_output=True,
            check=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return completed.stdout.strip() or "unknown"


def current_rss_mb() -> float | None:
    """Return this process resident set without adding a runtime dependency."""

    if os.name == "nt":
        from ctypes import wintypes

        class ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        get_current_process = kernel32.GetCurrentProcess
        get_current_process.argtypes = []
        get_current_process.restype = wintypes.HANDLE
        get_process_memory_info = psapi.GetProcessMemoryInfo
        get_process_memory_info.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(ProcessMemoryCounters),
            wintypes.DWORD,
        ]
        get_process_memory_info.restype = wintypes.BOOL
        if not get_process_memory_info(
            get_current_process(),
            ctypes.byref(counters),
            counters.cb,
        ):
            return None
        return round(counters.WorkingSetSize / (1024.0 * 1024.0), 2)

    statm = Path("/proc/self/statm")
    if statm.is_file():
        try:
            resident_pages = int(statm.read_text(encoding="ascii").split()[1])
            return round(
                resident_pages * os.sysconf("SC_PAGE_SIZE") / (1024.0 * 1024.0),
                2,
            )
        except (OSError, ValueError, IndexError):
            return None
    return None


def _pump_events(app: Any, seconds: float) -> None:
    deadline = time.perf_counter() + max(0.0, seconds)
    while time.perf_counter() < deadline:
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()


def _wait_until(app: Any, predicate: Any, timeout: float, description: str) -> None:
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        app.processEvents()
        if predicate():
            app.processEvents()
            return
        time.sleep(0.005)
    raise RuntimeError(f"Timeout while waiting for {description} ({timeout:.1f}s).")


def _wait_until_with_ui_block(
    app: Any,
    predicate: Any,
    timeout: float,
    description: str,
) -> float:
    deadline = time.perf_counter() + timeout
    max_block_seconds = 0.0
    while time.perf_counter() < deadline:
        event_started = time.perf_counter()
        app.processEvents()
        max_block_seconds = max(max_block_seconds, time.perf_counter() - event_started)
        if predicate():
            event_started = time.perf_counter()
            app.processEvents()
            max_block_seconds = max(max_block_seconds, time.perf_counter() - event_started)
            return round(max_block_seconds * 1000.0, 2)
        time.sleep(0.005)
    raise RuntimeError(f"Timeout while waiting for {description} ({timeout:.1f}s).")


def _valid_logical_cpu_count(count: object) -> bool:
    return type(count) is int and count > 0


def _measure_idle_cpu(
    app: Any, seconds: float = 1.0, *, logical_cpu_count: int | None,
) -> dict[str, float | None]:
    """Measure parent CPU once, with both time and a nominal machine denominator."""
    wall_started = time.perf_counter()
    cpu_started = time.process_time()
    _pump_events(app, seconds)
    wall_elapsed = time.perf_counter() - wall_started
    cpu_elapsed = time.process_time() - cpu_started
    one_core = (
        100.0 * cpu_elapsed / wall_elapsed
        if 0 < wall_elapsed < float("inf") and 0 <= cpu_elapsed < float("inf")
        else None
    )
    return {
        "idle_cpu_sample_seconds": seconds,
        "idle_cpu_observed_seconds": round(wall_elapsed, 6)
        if 0 <= wall_elapsed < float("inf") else None,
        "idle_cpu_process_seconds": round(cpu_elapsed, 6)
        if 0 <= cpu_elapsed < float("inf") else None,
        "idle_cpu_percent_one_core": round(one_core, 2) if one_core is not None else None,
        _IDLE_CAPACITY_METRIC: (
            round(one_core / logical_cpu_count, 4)
            if one_core is not None and _valid_logical_cpu_count(logical_cpu_count)
            else None
        ),
    }


def _current_encyclopedia_page(window: Any) -> Any | None:
    from app.modules.encyclopedia.views import EncyclopediaPage

    page = window.page_widgets.get("Quetes")
    return page if isinstance(page, EncyclopediaPage) else None


def _tab_is_visible(window: Any, label: str) -> bool:
    page = _current_encyclopedia_page(window)
    if page is None or window.pending_encyclopedia_tab:
        return False
    index = page.tabs.currentIndex()
    return index >= 0 and page.tabs.tabText(index) == label


def _runtime_is_ready(window: Any, label: str) -> bool:
    from app.modules.encyclopedia.constants import (
        ACHIEVEMENTS_TAB,
        GUIDES_TAB,
        QUESTS_TAB,
    )

    page = _current_encyclopedia_page(window)
    if page is None or not _tab_is_visible(window, label):
        return False
    if label == QUESTS_TAB:
        return page.quest_page is not None
    if label == ACHIEVEMENTS_TAB:
        view = page.get_achievements_view()
        return bool(getattr(page, "_achievement_ready", False)) and bool(
            view is not None and getattr(view, "_runtime_ready", False)
        )
    if label == GUIDES_TAB:
        return bool(getattr(page, "_guide_runtime_ready", False)) and bool(
            page.guides_view is not None
            and getattr(page.guides_view, "_runtime_ready", False)
        )
    return True


def _open_runtime(
    app: Any,
    window: Any,
    label: str,
    *,
    timeout: float = 60.0,
) -> tuple[float, float]:
    started = time.perf_counter()
    window.open_encyclopedia_tab(label)
    max_ui_block_ms = _wait_until_with_ui_block(
        app,
        lambda: _runtime_is_ready(window, label),
        timeout,
        f"{label} canonical runtime",
    )
    return milliseconds(started), max_ui_block_ms


def _achievement_catalogue_observation(window: Any) -> dict[str, Any]:
    """Inspect an existing provider only, without loading a catalogue or cache."""
    page = _current_encyclopedia_page(window)
    service = getattr(page, "service", None)
    peek = getattr(service, "peek_achievement_provider", None)
    provider = peek() if callable(peek) else None
    return {
        "loaded": bool(getattr(provider, "_loaded", False)),
        "load_source": str(getattr(provider, "last_catalogue_load_source", "UNKNOWN")),
    }


def _first_achievement_detail(app: Any, window: Any) -> tuple[float, int, float]:
    page = _current_encyclopedia_page(window)
    if page is None:
        raise RuntimeError("Encyclopedia page did not load before Success detail measurement.")
    view = page.get_achievements_view()
    if view is None or not bool(getattr(view, "_runtime_ready", False)):
        raise RuntimeError("Canonical Success view is not hydrated.")
    # The paginated view exposes selectable references without retaining the
    # complete Achievement payloads in view.achievements.
    achievements = getattr(view, "filtered", ()) or ()
    if not achievements:
        raise RuntimeError("Canonical Success view contains no selectable achievement.")
    achievement_id = int(getattr(achievements[0], "id", 0) or 0)
    if achievement_id <= 0:
        raise RuntimeError("Canonical Success view returned an invalid achievement id.")
    started = time.perf_counter()
    call_started = time.perf_counter()
    selected = bool(view.select_achievement(achievement_id))
    call_block_ms = round((time.perf_counter() - call_started) * 1000.0, 2)
    if not selected:
        raise RuntimeError(f"Unable to select Success {achievement_id} from canonical view.")

    def detail_is_displayed() -> bool:
        if getattr(view, "current_achievement_id", None) != achievement_id:
            return False
        if bool(getattr(view, "_detail_open", False)):
            return True
        if (
            getattr(view, "_detail_requested", None) is None
            and not bool(getattr(view, "_detail_worker_running", False))
        ):
            raise RuntimeError(f"Success {achievement_id} detail failed to render.")
        return False

    # A cold Success detail is loaded on a Qt worker. The old 10-ms event
    # pump measured only the click and routinely missed the real load time.
    wait_block_ms = _wait_until_with_ui_block(
        app, detail_is_displayed, 30.0, f"Success {achievement_id} detail"
    )
    return milliseconds(started), achievement_id, max(call_block_ms, wait_block_ms)


def _first_guide_detail(app: Any, window: Any) -> tuple[float, str, float]:
    page = _current_encyclopedia_page(window)
    if page is None:
        raise RuntimeError("Encyclopedia page did not load before Guide detail measurement.")
    view = page.guides_view
    if view is None or not bool(getattr(view, "_runtime_ready", False)):
        raise RuntimeError("Canonical Guide view is not hydrated.")
    guides = list(getattr(view, "guides", ()) or ())
    if not guides:
        raise RuntimeError("Canonical Guide view contains no selectable guide.")
    guide_id = str(getattr(guides[0], "id", "") or "")
    if not guide_id:
        raise RuntimeError("Canonical Guide view returned an invalid guide id.")
    started = time.perf_counter()
    call_started = time.perf_counter()
    selected = bool(view.select_guide(guide_id))
    call_block_ms = round((time.perf_counter() - call_started) * 1000.0, 2)
    if not selected:
        raise RuntimeError(f"Unable to select Guide {guide_id} from canonical view.")
    _pump_events(app, 0.01)
    return milliseconds(started), guide_id, call_block_ms


def _open_hot_tab(
    app: Any,
    window: Any,
    label: str,
    *,
    timeout: float = 10.0,
) -> float:
    started = time.perf_counter()
    window.open_encyclopedia_tab(label)
    _wait_until(app, lambda: _tab_is_visible(window, label), timeout, f"hot {label} tab")
    return milliseconds(started)


def _summarize(samples: list[float]) -> dict[str, float]:
    if not samples:
        return {"avg_ms": 0.0, "max_ms": 0.0}
    return {
        "avg_ms": round(sum(samples) / len(samples), 2),
        "max_ms": round(max(samples), 2),
    }


def measure_sample(root: Path) -> dict[str, Any]:
    """Measure the real Atlas Encyclopedia path in one fresh process."""

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --no-sandbox")
    os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")

    from PySide6 import __version__ as pyside_version
    from PySide6.QtWidgets import QApplication

    from app.modules.encyclopedia.constants import (
        ACHIEVEMENTS_TAB,
        GUIDES_TAB,
        QUESTS_TAB,
    )
    from main import AtlasWindow

    app = QApplication.instance() or QApplication([])
    startup_started = time.perf_counter()
    window = AtlasWindow()
    try:
        constructor_ms = milliseconds(startup_started)
        window.show()
        app.processEvents()
        first_window_ms = milliseconds(startup_started)
        _pump_events(app, 0.25)
        startup_stable_ms = milliseconds(startup_started)
        startup_stable_rss_mb = current_rss_mb()

        quests_open_ms, quests_ui_block_ms = _open_runtime(
            app, window, QUESTS_TAB, timeout=30.0
        )
        _pump_events(app, 0.05)
        rss_after_quests_mb = current_rss_mb()

        achievement_catalogue_before = _achievement_catalogue_observation(window)
        achievements_open_ms, achievements_ui_block_ms = _open_runtime(
            app, window, ACHIEVEMENTS_TAB
        )
        _pump_events(app, 0.05)
        rss_after_achievements_mb = current_rss_mb()
        achievement_catalogue_after = _achievement_catalogue_observation(window)
        achievement_detail_ms, achievement_id, achievement_detail_block_ms = (
            _first_achievement_detail(app, window)
        )
        _pump_events(app, 0.05)
        rss_after_first_achievement_detail_mb = current_rss_mb()

        guide_open_ms, guide_ui_block_ms = _open_runtime(app, window, GUIDES_TAB)
        _pump_events(app, 0.05)
        rss_after_guide_mb = current_rss_mb()
        guide_detail_ms, guide_id, guide_detail_block_ms = _first_guide_detail(
            app, window
        )
        _pump_events(app, 0.05)
        rss_after_first_guide_detail_mb = current_rss_mb()
        rss_after_all_views_mb = current_rss_mb()

        quests_hot_return_ms = _open_hot_tab(app, window, QUESTS_TAB)
        achievements_hot_return_ms = _open_hot_tab(app, window, ACHIEVEMENTS_TAB)
        guide_hot_return_ms = _open_hot_tab(app, window, GUIDES_TAB)

        round_trips: dict[str, list[float]] = {
            "quests": [],
            "achievements": [],
            "guide": [],
        }
        for _ in range(HOT_ROUND_TRIPS):
            round_trips["quests"].append(_open_hot_tab(app, window, QUESTS_TAB))
            round_trips["achievements"].append(
                _open_hot_tab(app, window, ACHIEVEMENTS_TAB)
            )
            round_trips["guide"].append(_open_hot_tab(app, window, GUIDES_TAB))

        _pump_events(app, 0.1)
        rss_after_round_trips_mb = current_rss_mb()
        logical_cpu_count = os.cpu_count()
        idle_cpu = _measure_idle_cpu(app, 1.0, logical_cpu_count=logical_cpu_count)

        metrics = {
            "startup_constructor_ms": constructor_ms,
            "first_window_paint_ms": first_window_ms,
            "startup_stabilized_ms": startup_stable_ms,
            "startup_stabilized_rss_mb": startup_stable_rss_mb,
            "startup_preload_state": "DEFERRED_ON_DEMAND",
            "quests_open_ms": quests_open_ms,
            "quests_open_max_ui_block_ms": quests_ui_block_ms,
            "achievements_open_ms": achievements_open_ms,
            "achievements_open_max_ui_block_ms": achievements_ui_block_ms,
            "guide_open_ms": guide_open_ms,
            "guide_open_max_ui_block_ms": guide_ui_block_ms,
            "first_achievement_detail_ms": achievement_detail_ms,
            "first_achievement_detail_max_ui_block_ms": achievement_detail_block_ms,
            "first_achievement_id": achievement_id,
            "first_guide_detail_ms": guide_detail_ms,
            "first_guide_detail_max_ui_block_ms": guide_detail_block_ms,
            "first_guide_id": guide_id,
            "quests_hot_return_ms": quests_hot_return_ms,
            "achievements_hot_return_ms": achievements_hot_return_ms,
            "guide_hot_return_ms": guide_hot_return_ms,
            "hot_round_trip_cycles": HOT_ROUND_TRIPS,
            "hot_round_trip_quests": _summarize(round_trips["quests"]),
            "hot_round_trip_achievements": _summarize(round_trips["achievements"]),
            "hot_round_trip_guide": _summarize(round_trips["guide"]),
            "rss_after_quests_mb": rss_after_quests_mb,
            "rss_after_achievements_mb": rss_after_achievements_mb,
            "rss_after_guide_mb": rss_after_guide_mb,
            "rss_after_first_achievement_detail_mb": rss_after_first_achievement_detail_mb,
            "rss_after_first_guide_detail_mb": rss_after_first_guide_detail_mb,
            "rss_after_all_views_mb": rss_after_all_views_mb,
            "rss_after_round_trips_mb": rss_after_round_trips_mb,
            **idle_cpu,
        }
        return {
            "schema_version": SCHEMA_VERSION,
            "kind": "atlas_doctor_runtime_sample",
            "environment": {
                "platform": platform.platform(),
                "python": sys.version.split()[0],
                "pyside": pyside_version,
                "qt_qpa_platform": os.environ.get("QT_QPA_PLATFORM", ""),
                "git_head": git_head(root),
                "logical_cpu_count": logical_cpu_count,
            },
            "metrics": metrics,
            "success_catalogue": {
                "before_open": achievement_catalogue_before,
                "after_open": achievement_catalogue_after,
            },
        }
    finally:
        shutdown = getattr(window, "_shutdown_background_services", None)
        if callable(shutdown):
            shutdown()
        window.hide()
        window.deleteLater()
        app.processEvents()


def _median_tree(values: list[Any]) -> Any:
    present = [value for value in values if value is not None]
    if not present:
        return None
    if all(isinstance(value, dict) for value in present):
        keys: set[str] = set()
        for value in present:
            keys.update(str(key) for key in value)
        return {
            key: _median_tree([value.get(key) for value in present])
            for key in sorted(keys)
        }
    if all(
        isinstance(value, (int, float)) and not isinstance(value, bool)
        for value in present
    ):
        return round(float(median(float(value) for value in present)), 3)
    first = present[0]
    return copy.deepcopy(first)


_SUCCESS_DISTRIBUTION_METRICS = (
    "achievements_open_ms",
    "achievements_open_max_ui_block_ms",
    "first_achievement_detail_ms",
    "first_achievement_detail_max_ui_block_ms",
    "rss_after_achievements_mb",
    "rss_after_first_achievement_detail_mb",
)


def _cost_distributions(
    samples: list[dict[str, Any]],
    *,
    metrics: tuple[str, ...] | None = None,
) -> dict[str, dict[str, Any]]:
    """Describe observed costs; a small or incomplete sample is not a stable tail."""

    observations: dict[str, list[float]] = {}
    for sample in samples:
        for metric, value in _flatten_numeric(sample.get("metrics") or {}).items():
            if (
                _is_cost_metric(metric)
                and (metrics is None or metric in metrics)
                and 0 <= value < float("inf")
            ):
                observations.setdefault(metric, []).append(value)

    def rank(ordered: list[float], pct: int) -> float:
        # ceil(n * pct / 100) - 1, without Python's round-to-even.
        return round(ordered[(len(ordered) * pct + 99) // 100 - 1], 3)

    def quality(count: int, minimum: int) -> str:
        if count != len(samples):
            return "INCOMPLETE"
        return "DESCRIPTIVE_ONLY" if count < minimum else "SAMPLED"

    output: dict[str, dict[str, Any]] = {}
    for metric, values in sorted(observations.items()):
        values.sort()
        count = len(values)
        if metric.endswith("_mb"):
            unit = "MB"  # Legacy field name; measured RSS uses MiB.
        elif metric.endswith("_percent_one_core"):
            unit = "% one core"
        elif metric == _IDLE_CAPACITY_METRIC:
            unit = "% machine capacity (parent)"
        elif metric.endswith("_percent"):
            unit = "%"
        else:
            unit = "ms"
        output[metric] = {
            "unit": unit,
            "sample_count": count,
            "planned_samples": len(samples),
            "min": round(values[0], 3),
            "p50": rank(values, 50),
            "p95": rank(values, 95),
            "p99": rank(values, 99),
            "max": round(values[-1], 3),
            "p95_quality": quality(count, 20),
            "p99_quality": quality(count, 100),
        }
    return output


def _success_catalogue_strata(samples: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Keep distinct loading paths separate; older evidence stays UNKNOWN."""
    groups: dict[str, list[dict[str, Any]]] = {}
    known_sources = {"COMPACT_CACHE", "DISPOSABLE_WORKER", "IN_PROCESS_CUSTOM", "IN_PROCESS_FROZEN"}
    for sample in samples:
        observation = sample.get("success_catalogue") or {}
        before = observation.get("before_open") or {}
        after = observation.get("after_open") or {}
        if before.get("loaded") is True:
            label = "ALREADY_LOADED"
        elif before.get("loaded") is False and after.get("loaded") is True and after.get("load_source") in known_sources:
            label = after["load_source"]
        else:
            label = "UNKNOWN"
        groups.setdefault(label, []).append(sample)
    return {
        label: {
            "sample_count": len(rows),
            "distributions": _cost_distributions(rows, metrics=_SUCCESS_DISTRIBUTION_METRICS),
        }
        for label, rows in sorted(groups.items())
    }


def aggregate_samples(samples: list[dict[str, Any]]) -> dict[str, Any]:
    if not samples:
        raise ValueError("At least one runtime sample is required.")
    environment = dict(samples[0].get("environment") or {})
    # A p95 across different code revisions or Qt environments is not
    # evidence for any exact-SHA certification.
    for index, sample in enumerate(samples, 1):
        observed = sample.get("environment") or {}
        cpu_count = observed.get("logical_cpu_count")
        if (
            (cpu_count is not None and not _valid_logical_cpu_count(cpu_count))
            or cpu_count != environment.get("logical_cpu_count")
        ):
            raise ValueError(f"Runtime sample {index} has mixed or invalid logical_cpu_count.")
        if (
            not _valid_logical_cpu_count(cpu_count)
            and (sample.get("metrics") or {}).get(_IDLE_CAPACITY_METRIC) is not None
        ):
            raise ValueError(f"Runtime sample {index} has CPU capacity evidence without a denominator.")
        for key in (*ENVIRONMENT_KEYS, "git_head"):
            value = observed.get(key)
            if not isinstance(value, str) or value.strip().lower() in {"", "unknown"}:
                raise ValueError(f"Runtime sample {index} has missing or invalid {key}.")
            if value != environment.get(key):
                raise ValueError(
                    f"Runtime sample {index} differs on {key}; "
                    "refusing mixed-SHA/environment benchmark."
                )
    medians = _median_tree([sample.get("metrics") or {} for sample in samples])
    environment["sample_count"] = len(samples)
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": "atlas_doctor_runtime_benchmark",
        "environment": environment,
        "sample_count": len(samples),
        "samples": samples,
        "distributions": _cost_distributions(samples),
        "success_catalogue_strata": _success_catalogue_strata(samples),
        "medians": medians,
        # Doctor compare/report historically reads benchmark.after. Keep that
        # compatibility key while making medians the explicit canonical aggregate.
        "after": copy.deepcopy(medians),
    }


def _flatten_numeric(payload: Any, prefix: str = "") -> dict[str, float]:
    result: dict[str, float] = {}
    if isinstance(payload, dict):
        for key, value in payload.items():
            child = f"{prefix}.{key}" if prefix else str(key)
            result.update(_flatten_numeric(value, child))
    elif isinstance(payload, (int, float)) and not isinstance(payload, bool):
        result[prefix] = float(payload)
    return result


def _is_cost_metric(metric: str) -> bool:
    leaf = metric.rsplit(".", 1)[-1]
    return (
        leaf.endswith("_ms")
        or leaf.endswith("_mb")
        or leaf.endswith("_percent")
        or leaf.endswith("_percent_one_core")
    )


def _baseline_medians(benchmark: dict[str, Any] | None) -> dict[str, Any]:
    if not benchmark:
        return {}
    medians = benchmark.get("medians")
    if isinstance(medians, dict):
        return medians
    legacy = benchmark.get("after")
    return legacy if isinstance(legacy, dict) else {}


def compare_to_baseline(
    current: dict[str, Any],
    baseline: dict[str, Any] | None,
) -> dict[str, Any]:
    if not baseline:
        return {"status": "UNAVAILABLE", "reason": "No previous runtime benchmark."}

    current_environment = current.get("environment") or {}
    baseline_environment = baseline.get("environment") or {}
    missing_environment = [
        key for key in (*ENVIRONMENT_KEYS, "git_head")
        if any(not isinstance(env.get(key), str)
               or env[key].strip().lower() in {"", "unknown"}
               for env in (current_environment, baseline_environment))
    ]
    if missing_environment:
        return {
            "status": "UNAVAILABLE",
            "reason": "Runtime environment or revision identity is missing.",
            "missing_environment": missing_environment,
        }
    mismatches = [
        key
        for key in ENVIRONMENT_KEYS
        if current_environment.get(key) != baseline_environment.get(key)
    ]
    current_count = current_environment.get("logical_cpu_count")
    baseline_count = baseline_environment.get("logical_cpu_count")
    if any(count is not None and not _valid_logical_cpu_count(count)
           for count in (current_count, baseline_count)):
        mismatches.append("logical_cpu_count")
    elif current_count is not None and baseline_count is not None and current_count != baseline_count:
        mismatches.append("logical_cpu_count")
    # Legacy evidence has no denominator. Keep common old costs comparable,
    # but never estimate capacity-normalized CPU from it.
    capacity_comparable = (
        _valid_logical_cpu_count(current_count) and current_count == baseline_count
    )
    if mismatches:
        return {
            "status": "UNAVAILABLE",
            "reason": "Runtime environments differ; performance delta is not comparable.",
            "environment_mismatches": mismatches,
            "baseline_git_head": baseline_environment.get("git_head"),
        }

    current_values = _flatten_numeric(_baseline_medians(current))
    baseline_values = _flatten_numeric(_baseline_medians(baseline))
    rows: list[dict[str, Any]] = []
    for metric in sorted(current_values.keys() & baseline_values.keys()):
        if not _is_cost_metric(metric) or (
            metric == _IDLE_CAPACITY_METRIC and not capacity_comparable
        ):
            continue
        before = baseline_values[metric]
        after = current_values[metric]
        if not (0 <= before < float("inf") and 0 <= after < float("inf")):
            continue
        delta = after - before
        percent = None if before == 0 else round((delta / before) * 100.0, 2)
        rows.append(
            {
                "metric": metric,
                "baseline": round(before, 3),
                "current": round(after, 3),
                "delta": round(delta, 3),
                "delta_percent": percent,
            }
        )
    if not rows:
        return {
            "status": "UNAVAILABLE",
            "reason": "No common valid runtime cost metrics.",
            "baseline_git_head": baseline_environment.get("git_head"),
            "metrics": [],
        }
    regressions = [
        row
        for row in rows
        if row["delta_percent"] is not None
        and row["delta_percent"] >= 15.0
        and row["current"] - row["baseline"] > 1.0
    ]
    improvements = [
        row
        for row in rows
        if row["delta_percent"] is not None
        and row["delta_percent"] <= -15.0
        and row["baseline"] - row["current"] > 1.0
    ]
    return {
        "status": "WARN" if regressions else "PASS",
        "baseline_git_head": baseline_environment.get("git_head"),
        "metrics": rows,
        "regressions_15pct": regressions,
        "improvements_15pct": improvements,
    }


def attach_baseline_comparison(
    benchmark: dict[str, Any],
    baseline: dict[str, Any] | None,
) -> dict[str, Any]:
    result = copy.deepcopy(benchmark)
    if baseline:
        result["baseline"] = {
            "environment": copy.deepcopy(baseline.get("environment") or {}),
            "medians": copy.deepcopy(_baseline_medians(baseline)),
        }
    result["comparison"] = compare_to_baseline(result, baseline)
    return result


def write_sample(root: Path, output: Path) -> dict[str, Any]:
    """Internal subprocess worker used only by the canonical Doctor perf command."""

    payload = measure_sample(root.resolve())
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return payload
