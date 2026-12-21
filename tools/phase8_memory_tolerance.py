from __future__ import annotations

"""Fail-closed 5% measurement margin for the Phase 8 memory benchmark.

Targets remain the optimization objective; observations strictly above +5%
remain failures. This function never certifies an application or waives checks.
"""

from math import isfinite
from collections.abc import Mapping

MARGIN = 0.05


def hard_limit(target_mb: float) -> float:
    target = float(target_mb)
    if not isfinite(target) or target <= 0:
        raise ValueError("Memory target must be finite and positive")
    return target * (1.0 + MARGIN)


def classify(measured_mb: float, target_mb: float, *, allow_negative: bool = False) -> str:
    """PASS within target, WARNING within +5%, FAIL beyond or invalid."""
    try:
        measured = require_memory_observation(measured_mb, label="measured_mb",
                                              allow_negative=allow_negative)
    except ValueError:
        return "FAIL"
    limit = hard_limit(target_mb)
    if measured > limit:
        return "FAIL"
    if measured > target_mb:
        return "WARNING"
    return "PASS"


def require_memory_observation(raw: object, *, label: str, positive: bool = False,
                               allow_negative: bool = False) -> float:
    """Only actual finite numeric measurements count as memory evidence.

    Absolute RSS cannot be negative. A retained RSS *difference* can be
    negative when returning Home releases more RAM than was added by Craft.
    """
    if type(raw) not in (int, float):
        raise ValueError(f"Invalid or missing memory observation: {label}")
    measured = float(raw)
    if not isfinite(measured) or (measured < 0 and not allow_negative) or (positive and measured <= 0):
        raise ValueError(f"Non-finite or impossible memory observation: {label}")
    return measured


def require_peak_tree_rss(metrics: Mapping[str, object], *, preload_mb: float) -> float:
    """Reject absent, invalid or contradictory peak RSS evidence.

    A missing peak cannot be coerced to 0 MB: it would silently satisfy the
    220 MB budget despite the measurement never being collected.
    """
    if not isinstance(metrics, Mapping) or "peak_tree_rss_mb" not in metrics:
        raise ValueError("Missing peak process-tree RSS evidence")
    peak = require_memory_observation(metrics["peak_tree_rss_mb"],
                                      label="peak_tree_rss_mb", positive=True)
    preload = require_memory_observation(preload_mb, label="preload RSS reference", positive=True)
    if peak < preload:
        raise ValueError("Peak process-tree RSS is below the observed preload RSS")

    # Every independent observation is a lower bound, never an additive peak.
    def check_bound(raw: object, label: str, *, positive: bool = False) -> None:
        observed = require_memory_observation(raw, label=label, positive=positive)
        if peak < observed:
            raise ValueError(f"Peak process-tree RSS is below the observed {label}")

    for key in ("peak_process_rss_mb", "sampler_tree_peak_rss_mb",
                "checkpoint_tree_peak_rss_mb"):
        if key in metrics:
            check_bound(metrics[key], key)

    for name in ("peak_process_sample", "peak_tree_sample", "checkpoint_tree_peak_sample"):
        if name not in metrics:
            continue
        sample = metrics[name]
        if not isinstance(sample, Mapping):
            raise ValueError(f"Invalid memory sample: {name}")
        for key in ("tree_rss_mb", "process_rss_mb", "process_peak_rss_mb"):
            if key not in sample or (key == "process_peak_rss_mb" and sample[key] is None):
                continue
            check_bound(sample[key], f"{name}.{key}")

    stages = metrics.get("stages", [])
    if not isinstance(stages, list):
        raise ValueError("Invalid memory stages evidence")
    for index, stage in enumerate(stages):
        if not isinstance(stage, Mapping):
            raise ValueError(f"Invalid memory stage: {index}")
        for key in ("tree_rss_mb", "process_rss_mb", "process_peak_rss_mb"):
            raw = stage.get(key)
            # Parent high-water can be unavailable on non-Windows diagnostics.
            if key == "process_peak_rss_mb" and raw is None:
                continue
            if key == "process_rss_mb" and key not in stage:
                continue
            check_bound(raw, f"stages[{index}].{key}", positive=True)
    return peak
