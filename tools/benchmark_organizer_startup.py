"""Measure isolated Organizer startup, idle CPU and process RAM on Windows.

Each sample uses the existing offscreen smoke test with a fresh temporary
user root. It does not start hooks, scan real clients or measure game latency.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]


def percentiles(values: list[float]) -> dict[str, float]:
    if not values:
        raise ValueError("No benchmark samples")
    ordered = sorted(values)
    return {
        f"p{p}": round(ordered[math.ceil(len(ordered) * p / 100) - 1], 3)
        for p in (50, 95, 99)
    }


def measure(command: list[str], iterations: int) -> dict:
    samples = []
    with tempfile.TemporaryDirectory(prefix="organizer-startup-bench-") as directory:
        for i in range(iterations):
            metrics = Path(directory) / f"sample-{i}.json"
            env = dict(os.environ, QT_QPA_PLATFORM="offscreen",
                       ORGANIZER_SMOKE_METRICS_FILE=str(metrics))
            started = perf_counter()
            subprocess.run(command + ["--smoke-test"], cwd=ROOT, env=env,
                           check=True, timeout=30)
            wall_ms = (perf_counter() - started) * 1000
            sample = json.loads(metrics.read_text(encoding="utf-8"))
            sample["process_wall_ms_including_idle_and_exit"] = round(wall_ms, 3)
            samples.append(sample)
    return {
        "sample_count": len(samples),
        "percentiles": {key: percentiles([sample[key] for sample in samples])
                        for key in samples[0]},
        "samples": samples,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-sha", required=True)
    parser.add_argument("--iterations", type=int, default=10)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if not 1 <= args.iterations <= 30:
        parser.error("--iterations must be in 1..30")
    if sys.platform != "win32":
        parser.error("Windows only")
    actual_sha = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, timeout=15,
    ).strip()
    if actual_sha != args.expected_sha:
        parser.error("SHA mismatch")
    report = {
        "candidate_sha": actual_sha,
        "kind": "offscreen_startup_without_dofus",
        "real_dofus_clients": "NOT_RUN",
        "percentile_method": "nearest_rank; p99 is max with ten samples",
        "source": measure([sys.executable, str(ROOT / "launch.py")], args.iterations),
        "portable": measure([str(ROOT / "dist/Organizer/Organizer.exe")], args.iterations),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value["percentiles"] for key, value in report.items()
                      if key in ("source", "portable")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
