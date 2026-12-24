from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Iterable

from tools.atlas_meta_integrity import classify_root_of_trust_changes


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_POLICY = Path("tools/atlas_integrity_policy.json")
RISK_ORDER = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}

TOOL_SPEC = {
    "schema_version": 1,
    "id": "atlas-integrity",
    "role": "repository_validation_orchestrator",
    "capabilities": ["validation"],
    "modes": ["fast", "critical", "full", "deep"],
    "cost_hint": "variable",
    "side_effects": "artifact_output",
    "artifact_roots": ["artifacts/"],
    "structured_output": True,
    "canonical": True,
    "recommended_tests": [
        "tests.test_atlas_integrity",
        "tests.test_meta_integrity",
        "tests.test_doctor_verification_contract",
    ],
    "target_scopes": [],
}

CRITICAL_PATTERNS = (
    ".github/workflows/**",
    "DEVELOPMENT_GUARDRAILS.md",
    "tests/critical_regression_inventory.json",
    "tests/test_*guardrails.py",
    "tests/test_architecture_debt_baseline.py",
    "tests/test_meta_integrity.py",
    "tools/atlas_integrity.py",
    "tools/atlas_integrity_policy.json",
    "tools/atlas_meta_integrity.py",
    "tools/atlas_critical_coverage.py",
    "tools/atlas_critical_coverage.json",
    "tools/run_guide_ultime_ci.ps1",
)

HIGH_PATTERNS = (
    "app/core/character_identity.py",
    "app/core/json_store.py",
    "app/**/*identity*.py",
    "app/**/*progress*.py",
    "app/**/*provider*.py",
    "app/**/*repository*.py",
    "app/**/*runtime*.py",
    "app/**/*startup*.py",
    "app/**/*lazy*.py",
    "app/**/*async*.py",
    "app/**/*thread*.py",
    "app/**/*lifecycle*.py",
    "app/**/*hook*.py",
    "local_dofus_data/**",
    "data/**/*.db",
    "data/**/*.json",
    "main.py",
    "DOFUS.bat",
    "scripts/windows/bootstrap_dofus_atlas.ps1",
    "requirements-pyside.txt",
)

MEDIUM_PATTERNS = (
    "app/**",
    "tools/guide_catalog/**",
    "tests/test_*.py",
)


class IntegrityConfigError(RuntimeError):
    pass


def normalize_paths(paths: Iterable[str]) -> list[str]:
    normalized: set[str] = set()
    for raw in paths:
        path = str(raw).strip().replace("\\", "/")
        while path.startswith("./"):
            path = path[2:]
        if path:
            normalized.add(path)
    return sorted(normalized)


def _matches(path: str, patterns: Iterable[str]) -> bool:
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)


def affected_groups(paths: Iterable[str]) -> list[str]:
    groups: set[str] = set()
    for path in normalize_paths(paths):
        lowered = path.lower()
        if path.startswith("tests/test_") and path.endswith(".py"):
            groups.add("DIFF_TARGETS")
        if "identity" in lowered or path == "app/core/character_identity.py":
            groups.add("IDENTITY")
        if any(token in lowered for token in ("progress", "persistence", "repository", "json_store")):
            groups.add("PERSISTENCE")
        if any(token in lowered for token in ("startup", "launcher", "preflight")) or path in {
            "main.py",
            "DOFUS.bat",
            "scripts/windows/bootstrap_dofus_atlas.ps1",
            "requirements-pyside.txt",
        }:
            groups.add("STARTUP")
        if "lazy" in lowered or "on_demand" in lowered:
            groups.add("LAZY_LOADING")
        if any(token in lowered for token in ("async", "thread", "lifecycle", "hook", "timer", "future")):
            groups.add("ASYNC_LIFECYCLE")
        if path.startswith("app/") and any(
            token in lowered
            for token in ("/views/", "/pages/", "home", "guide", "quest", "achievement")
        ):
            groups.add("GOLDEN_FLOWS")
        if path.startswith(".github/workflows/"):
            groups.add("CI_INTEGRITY")
        if path.startswith("data/") or path.startswith("local_dofus_data/"):
            groups.add("DATA_INTEGRITY")
    return sorted(groups)


def classify_risk(paths: Iterable[str]) -> dict[str, Any]:
    changed = normalize_paths(paths)
    root_of_trust = classify_root_of_trust_changes(changed)
    reasons: list[str] = []
    risk = "LOW"

    if root_of_trust["modified"]:
        risk = "CRITICAL"
        reasons.append("root_of_trust")
    for path in changed:
        candidate = "LOW"
        if _matches(path, CRITICAL_PATTERNS):
            candidate = "CRITICAL"
        elif _matches(path, HIGH_PATTERNS):
            candidate = "HIGH"
        elif _matches(path, MEDIUM_PATTERNS):
            candidate = "MEDIUM"
        if RISK_ORDER[candidate] > RISK_ORDER[risk]:
            risk = candidate
        if candidate != "LOW":
            reasons.append(f"{candidate}:{path}")

    return {
        "risk": risk,
        "reasons": sorted(set(reasons)),
        "affected_groups": affected_groups(changed),
        "root_of_trust": root_of_trust,
    }


def _run_git(root: Path, arguments: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *arguments],
        cwd=root,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )


def repository_head(root: Path) -> str:
    completed = _run_git(root, ["rev-parse", "HEAD"])
    return completed.stdout.strip() if completed.returncode == 0 else "unknown"


def optional_json(root: Path, relative: str) -> dict[str, Any]:
    try:
        payload = json.loads((root / relative).read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def resolve_base_ref(root: Path, requested: str | None) -> str:
    base_ref = requested
    if base_ref is None:
        upstream = _run_git(root, ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}"])
        if upstream.returncode != 0 or not upstream.stdout.strip():
            raise IntegrityConfigError("no upstream is configured; pass --base-ref explicitly")
        base_ref = upstream.stdout.strip()
    resolved = _run_git(root, ["rev-parse", "--verify", f"{base_ref}^{{commit}}"])
    if resolved.returncode != 0:
        raise IntegrityConfigError(f"base ref cannot be resolved: {base_ref}")
    return base_ref


def changed_files(root: Path, base_ref: str) -> list[str]:
    commands = (
        ["diff", "--name-only", f"{base_ref}...HEAD"],
        ["diff", "--name-only"],
        ["diff", "--cached", "--name-only"],
        ["ls-files", "--others", "--exclude-standard"],
    )
    paths: set[str] = set()
    for arguments in commands:
        completed = _run_git(root, arguments)
        if completed.returncode != 0:
            raise IntegrityConfigError(
                f"git {' '.join(arguments)} failed: {completed.stderr.strip() or completed.stdout.strip()}"
            )
        paths.update(line for line in completed.stdout.splitlines() if line.strip())
    return normalize_paths(paths)


def build_diff_report(paths: Iterable[str], classification: dict[str, Any]) -> dict[str, Any]:
    changed = normalize_paths(paths)
    root_modified = classification["root_of_trust"]["modified"]
    return {
        "app": [path for path in changed if path.startswith("app/")],
        "tests": [path for path in changed if path.startswith("tests/")],
        "tools": [path for path in changed if path.startswith("tools/")],
        "ci": [path for path in changed if path.startswith(".github/workflows/")],
        "data": [
            path
            for path in changed
            if path.startswith("data/") or path.startswith("local_dofus_data/")
        ],
        "root_of_trust": root_modified,
        "identity_persistence": [
            path
            for path in changed
            if any(token in path.lower() for token in ("identity", "progress", "persistence", "repository"))
        ],
        "risk": classification["risk"],
    }


class CommandExecutor:
    def run(self, command: list[str], cwd: Path) -> dict[str, Any]:
        started = time.perf_counter()
        try:
            completed = subprocess.run(
                command,
                cwd=cwd,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                check=False,
            )
        except OSError as exc:
            raise IntegrityConfigError(f"cannot execute {command[0]}: {exc}") from exc
        return {
            "command": command,
            "exit_code": completed.returncode,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
            "duration_seconds": round(time.perf_counter() - started, 3),
        }


def _persist_full_failure_evidence(root: Path, output: str, *, failed: bool) -> None:
    """Keep complete FULL failures for exact-SHA diagnostics, never as pass proof."""
    log_path = root / "artifacts/phase_certification/05_full_unittest.log"
    if not failed:
        log_path.unlink(missing_ok=True)
        return
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(output, encoding="utf-8")


def load_policy(root: Path, policy_path: Path = DEFAULT_POLICY) -> dict[str, Any]:
    path = policy_path if policy_path.is_absolute() else root / policy_path
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise IntegrityConfigError(f"integrity policy unavailable: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise IntegrityConfigError("integrity policy schema_version must be 1")
    groups = payload.get("groups")
    modes = payload.get("modes")
    risk_requirements = payload.get("risk_requirements")
    if not isinstance(groups, dict) or not isinstance(modes, dict) or not isinstance(risk_requirements, dict):
        raise IntegrityConfigError("integrity policy groups, modes and risk_requirements must be objects")
    expected_modes = {"FAST", "CRITICAL", "FULL", "DEEP"}
    if set(modes) != expected_modes:
        raise IntegrityConfigError("integrity policy must define FAST, CRITICAL and FULL modes")
    if set(risk_requirements) != set(RISK_ORDER):
        raise IntegrityConfigError("integrity policy must define LOW, MEDIUM, HIGH and CRITICAL risks")
    for owner, names in {**modes, **{f"risk:{key}": value for key, value in risk_requirements.items()}}.items():
        if not isinstance(names, list) or any(name not in groups for name in names):
            raise IntegrityConfigError(f"integrity policy references an unknown group in {owner}")
    return payload


def _changed_test_modules(root: Path, paths: Iterable[str]) -> list[str]:
    modules = []
    for path in normalize_paths(paths):
        if (
            path.startswith("tests/test_")
            and path.endswith(".py")
            and (root / path).is_file()
        ):
            modules.append(path[:-3].replace("/", "."))
    return sorted(set(modules))


def _critical_inventory_test_ids(root: Path) -> list[str]:
    """Execute the inventory's exact protections, not entire test modules.

    The full suite still checks every test; META_INTEGRITY separately checks
    the inventory's protected methods for real assertions and skip markers.
    Missing, invalid or duplicate owner metadata must never silently pass.
    """
    path = root / "tests/critical_regression_inventory.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        protections = payload["protections"]
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise IntegrityConfigError(f"critical inventory unavailable: {exc}") from exc
    if not isinstance(protections, list):
        raise IntegrityConfigError("critical inventory protections must be a list")

    expected: list[str] = []
    for protection in protections:
        if not isinstance(protection, dict):
            raise IntegrityConfigError("critical inventory contains invalid protection")
        owner = protection.get("owner")
        if not isinstance(owner, dict):
            raise IntegrityConfigError("critical inventory protection has no owner")
        if owner.get("kind") != "python_test":
            continue
        relative, symbol = owner.get("path"), owner.get("symbol")
        if not isinstance(relative, str) or re.fullmatch(r"tests/test_[A-Za-z0-9_]+\.py", relative) is None:
            raise IntegrityConfigError(f"critical inventory invalid test path: {relative!r}")
        if not isinstance(symbol, str) or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*\.test_[A-Za-z0-9_]+", symbol) is None:
            raise IntegrityConfigError(f"critical inventory invalid test symbol: {symbol!r}")
        expected.append(relative[:-3].replace("/", ".") + "." + symbol)
    if not expected or len(expected) != len(set(expected)):
        raise IntegrityConfigError("critical inventory requires unique executable test IDs")
    return sorted(expected)


def _critical_inventory_modules(root: Path) -> list[str]:
    """Compatibility/introspection helper: module owners, not execution scope."""
    return sorted({".".join(test_id.split(".")[:2]) for test_id in _critical_inventory_test_ids(root)})


def _critical_execution_issues(output: str, expected: list[str]) -> list[str]:
    """Require exact successful critical IDs, tolerating noisy unittest output.

    unittest descriptions and captured application logging may occur between
    a test ID and its terminal 'ok'. An exit-code-zero suite does not prove
    that each registered protection ran: skips and missing IDs still block.
    """
    issues: list[str] = []
    if _test_count(output) != len(expected):
        issues.append(f"critical test count differs from inventory: expected {len(expected)}")
    records: list[tuple[int, int, str]] = []
    for identifier in expected:
        method = identifier.rsplit(".", 1)[1]
        marker = f"{method} ({identifier})"
        matches = list(re.finditer(re.escape(marker) + r"(?=\s|$)", output))
        if len(matches) != 1:
            issues.append(f"missing successful critical protection: {identifier}")
        else:
            records.append((matches[0].start(), matches[0].end(), identifier))

    records.sort()
    for index, (_, end, identifier) in enumerate(records):
        next_start = records[index + 1][0] if index + 1 < len(records) else len(output)
        portion = output[end:next_start]
        # The final record is followed by unittest's summary; never interpret
        # the global "OK" as the outcome of the final individual test.
        portion = re.split(r"(?m)^-{10,}\s*$|^Ran\s+\d+\s+tests?", portion, maxsplit=1)[0]
        if (
            re.search(r"\b(?:skipped|expected failure|unexpected success)\b", portion, re.I)
            or re.search(r"\.\.\.\s+(?:FAIL|ERROR)\b", portion)
            or not re.search(r"(?:\.\.\.\s*)?\bok\s*$", portion.strip())
        ):
            issues.append(f"missing successful critical protection: {identifier}")
    return issues




def _command_for_group(
    name: str,
    config: dict[str, Any],
    *,
    root: Path,
    base_ref: str,
    changed: list[str],
) -> list[str] | None:
    runner = config.get("runner")
    python = sys.executable
    if runner == "meta_integrity":
        return [
            python,
            "-X",
            "faulthandler",
            "-m",
            "tools.atlas_meta_integrity",
            "--root",
            str(root),
            "--base-ref",
            base_ref,
            "--json",
        ]
    if runner == "compileall":
        paths = config.get("paths")
        if not isinstance(paths, list) or not paths:
            raise IntegrityConfigError(f"{name}: compileall paths are missing")
        return [python, "-m", "compileall", "-q", *paths]
    if runner == "generated_files":
        return [python, "-m", "tools.check_generated_files", "--root", str(root), "--tracked"]
    if runner == "unittest_modules":
        modules = config.get("modules")
        if not isinstance(modules, list) or not modules:
            raise IntegrityConfigError(f"{name}: unittest modules are missing")
        return [python, "-X", "faulthandler", "-m", "unittest", "-v", *modules]
    if runner == "fault_injection":
        return [python, "-X", "faulthandler", "-m", "tools.atlas_fault_injection", "--json"]
    if runner == "critical_coverage":
        return [python, "-X", "faulthandler", "-m", "tools.atlas_critical_coverage", "--json"]
    if runner == "targeted_mutation":
        return [python, "-m", "tools.atlas_mutation", "--json"]
    if runner == "random_order":
        return [python, "-X", "faulthandler", "-m", "tools.random_order_tests", "--seed", "9327", "--quiet"]
    if runner == "lifecycle_soak":
        modules = config.get("modules")
        cycles = config.get("cycles")
        if not isinstance(modules, list) or not modules:
            raise IntegrityConfigError(f"{name}: lifecycle modules are missing")
        if not isinstance(cycles, int) or cycles < 2:
            raise IntegrityConfigError(f"{name}: lifecycle cycles must be at least two")
        return [
            python,
            "-X",
            "faulthandler",
            "-m",
            "tools.atlas_lifecycle_soak",
            "--cycles",
            str(cycles),
            "--modules",
            *modules,
            "--json",
        ]
    if runner == "timing_performance":
        return [python, "-X", "faulthandler", "-m", "app.modules.encyclopedia.tools.benchmark_guides_performance"]
    if runner == "critical_inventory":
        return [
            python,
            "-X",
            "faulthandler",
            "-m",
            "unittest",
            "-v",
            *_critical_inventory_test_ids(root),
        ]
    if runner == "changed_tests":
        modules = _changed_test_modules(root, changed)
        if not modules:
            return None
        return [python, "-X", "faulthandler", "-m", "unittest", "-v", *modules]
    if runner == "full_unittest_discovery":
        return [
            python,
            "-X",
            "faulthandler",
            "-m",
            "tools.atlas_full_suite_proof",
            "discover",
            "-v",
            "-s",
            "tests",
            "-p",
            "test_*.py",
        ]
    if runner == "guide_ci":
        return [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            "tools/run_guide_ultime_ci.ps1",
        ]
    raise IntegrityConfigError(f"{name}: unsupported runner {runner!r}")


def _test_count(output: str) -> int | None:
    matches = re.findall(r"Ran\s+(\d+)\s+tests?", output)
    return int(matches[-1]) if matches else None


def _guide_details(root: Path, config: dict[str, Any]) -> tuple[list[str], int | None]:
    summary_path = root / "artifacts/ci_guide_ultime_logs/ci_summary.json"
    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return [], None
    mapping = config.get("blocker_ids", {})
    blockers: list[str] = []
    for check in summary.get("checks", []):
        if not isinstance(check, dict) or check.get("exit_code") == 0:
            continue
        name = check.get("name")
        blockers.append(mapping.get(name, f"GUIDE_CHECK_FAILED:{name}"))
    return sorted(set(blockers)), summary.get("total_checks")


def _required_groups(policy: dict[str, Any], mode: str, classification: dict[str, Any]) -> list[str]:
    requested = set(policy["modes"][mode])
    # For internal Phase PRs, an independently required exact-SHA FULL gate
    # owns the expensive risk-expanded suites. The early preflight keeps all
    # changed-test modules, identity, syntax, and critical CI protections.
    # Ordinary PRs retain the original risk-expanded FAST verification.
    phase_preflight = (
        mode == "FAST" and os.environ.get("ATLAS_PHASE_PR_PREFLIGHT") == "1"
    )
    if phase_preflight:
        # This exact-SHA Phase PR must also pass a mandatory FULL certification.
        # Avoid rerunning every modified test in the preflight: FULL_SUITE and
        # DIFF_TARGETS in the FULL gate retain exhaustive, blocking coverage.
        requested.discard("DIFF_TARGETS")
        if classification["risk"] == "CRITICAL":
            requested.update(("TEST_INTEGRITY", "CI_INTEGRITY"))
        if "CI_INTEGRITY" in classification["affected_groups"]:
            requested.add("CI_INTEGRITY")
    else:
        requested.update(policy["risk_requirements"][classification["risk"]])
        requested.update(classification["affected_groups"])
    if mode not in {"FULL", "DEEP"}:
        requested.discard("FULL_SUITE")
        requested.discard("DATA_INTEGRITY")
    return [name for name in policy["groups"] if name in requested]


def _full_suite_case_counts(output: str) -> dict[str, int]:
    """Recover reusable module proofs from a complete, successful unittest run.

    A verbose test result can span multiple lines because of the test's
    docstring or application logging. Only exact test identifiers followed by
    a terminal successful status count; skipped/expected-failure modules are
    never reused. Any unaccounted-for test disables all reuse.
    """
    reported = _test_count(output)
    if not reported:
        return {}
    test_header = re.compile(
        r"(?m)^test_[^\r\n]*?\(((?:tests\.)?test_[A-Za-z0-9_]+)\.[^)\r\n]+\)(?=\s|$)"
    )
    records = list(test_header.finditer(output))
    if len(records) != reported:
        return {}
    counts: dict[str, int] = {}
    unproven: set[str] = set()
    for index, record in enumerate(records):
        name = record.group(1)
        module = name if name.startswith("tests.") else "tests." + name
        next_start = records[index + 1].start() if index + 1 < len(records) else len(output)
        body = output[record.end():next_start]
        # Never mistake the global unittest OK summary for one test's result.
        body = re.split(r"(?m)^-{10,}\s*$|^Ran\s+\d+\s+tests?", body, maxsplit=1)[0]
        tail = body.strip()
        if not tail:
            return {}
        if re.search(r"(?:\.\.\.\s*ok|(?:^|\n)\s*ok)\s*$", tail):
            # A logging line might contain status words. Fail closed when an
            # earlier explicit unsuccessful unittest outcome is also present.
            if re.search(
                r"\.\.\.\s*(?:skipped|expected failure|unexpected success|FAIL|ERROR)\b",
                tail,
                flags=re.IGNORECASE,
            ):
                return {}
            counts[module] = counts.get(module, 0) + 1
        elif re.search(r"\b(?:skipped|expected failure|unexpected success)\b", tail):
            unproven.add(module)
        else:
            return {}
    return {module: count for module, count in counts.items() if module not in unproven}


def _group_test_modules(
    name: str,
    config: dict[str, Any],
    *,
    root: Path,
    changed: list[str],
) -> list[str]:
    runner = config.get("runner")
    if runner == "unittest_modules":
        return [str(value) for value in config.get("modules", [])]
    if runner == "changed_tests":
        return _changed_test_modules(root, changed)
    # Do not reuse arbitrary successful module tests as proof that exact
    # critical inventory methods ran: always execute those methods directly.
    if runner == "critical_inventory":
        return []
    return []




def verdict_from_groups(groups: dict[str, dict[str, Any]], required: Iterable[str]) -> tuple[str, list[str]]:
    blockers: list[str] = []
    for name in required:
        group = groups[name]
        if not group.get("blocking", True):
            continue
        blockers.extend(group.get("blockers", []))
        if group.get("status") == "NOT_RUN":
            blockers.append(f"{name}_NOT_RUN")
        elif group.get("status") != "PASS" and not group.get("blockers"):
            blockers.append(f"{name}_FAILED")
    unique = sorted(set(blockers))
    return ("PASS" if not unique else "BLOCKED"), unique


def exit_code_for_report(report: dict[str, Any]) -> int:
    if report.get("verdict") == "PASS":
        return 0
    if report.get("verdict") == "BLOCKED":
        return 1
    return 2


def _record_gate_progress(group: str, event: str, *, seconds: float | None = None) -> None:
    """Emit lightweight, append-only breadcrumbs for diagnosing a killed gate."""
    target = os.environ.get("ATLAS_INTEGRITY_PROGRESS_PATH", "").strip()
    if not target:
        return
    payload: dict[str, Any] = {"group": group, "event": event}
    if seconds is not None:
        payload["duration_seconds"] = round(seconds, 3)
    try:
        with Path(target).open("a", encoding="utf-8") as output:
            output.write(json.dumps(payload, ensure_ascii=True, separators=(",", ":")) + "\n")
    except OSError:
        # Diagnostic output must never replace or downgrade a validation verdict.
        pass


def execute_gate(
    *,
    root: Path,
    mode: str,
    base_ref: str,
    changed: list[str],
    policy: dict[str, Any],
    executor: Any | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    mode = mode.upper()
    if mode not in policy["modes"]:
        raise IntegrityConfigError(f"unsupported mode: {mode}")
    executor = executor or CommandExecutor()
    classification = classify_risk(changed)
    required = _required_groups(policy, mode, classification)
    groups = {
        name: {
            "status": "NOT_RUN",
            "required": name in required,
            "owner": config.get("owner"),
            "blocking": config.get("blocking", True),
            "commands": [],
            "tests": None,
            "blockers": [],
        }
        for name, config in policy["groups"].items()
    }
    commands: list[dict[str, Any]] = []
    blockers: list[str] = []
    critical_debt = 0
    guardrail_counts: dict[str, int | None] = {}
    protections_missing: list[str] = []

    # FULL_SUITE already executes every discovered module: prove each group
    # with the exact successful test IDs instead of rerunning it in isolation.
    # If proof is partial or ambiguous, execute the independent group normally.
    order = (
        ["FULL_SUITE", *(name for name in required if name != "FULL_SUITE")]
        if mode == "FULL" and "FULL_SUITE" in required else required
    )
    suite_cases: dict[str, int] = {}
    suite_proof = False
    proof_path = root / "artifacts/ci_app_logs/05_full_unittest_proof.json"
    for name in order:
        config = policy["groups"][name]
        _record_gate_progress(name, "STARTED")
        command = _command_for_group(name, config, root=root, base_ref=base_ref, changed=changed)
        if command is None:
            groups[name]["status"] = "PASS"
            groups[name]["tests"] = 0
            _record_gate_progress(name, "FINISHED", seconds=0.0)
            continue
        candidate_modules = (
            _group_test_modules(name, config, root=root, changed=changed)
            if suite_cases and name != "FULL_SUITE" else []
        )
        reused = bool(candidate_modules) and all(
            suite_cases.get(module, 0) > 0 for module in candidate_modules
        )
        if reused:
            result = {
                "command": command, "exit_code": 0, "stderr": "",
                "stdout": f"Ran {sum(suite_cases[m] for m in candidate_modules)} tests in FULL_SUITE",
                "duration_seconds": 0.0,
            }
        else:
            if name == "FULL_SUITE":
                # Never accept evidence from an earlier/partial FULL run.
                proof_path.unlink(missing_ok=True)
            if name == "DATA_INTEGRITY" and suite_proof:
                # The Guide CI independently verifies exact IDs in the same
                # per-test ledger. Only this subprocess sees the claim.
                previous = {
                    k: os.environ.get(k) for k in (
                        "ATLAS_GUIDE_REUSE_FULL", "ATLAS_FULL_SUITE_SUCCESS",
                        "ATLAS_FULL_SUITE_SHA", "ATLAS_GUIDE_DEPENDENCIES_READY",
                    )
                }
                os.environ.update({
                    "ATLAS_GUIDE_REUSE_FULL": "1",
                    "ATLAS_FULL_SUITE_SUCCESS": "success",
                    "ATLAS_FULL_SUITE_SHA": repository_head(root),
                    "ATLAS_GUIDE_DEPENDENCIES_READY": "1",
                })
                try:
                    result = executor.run(command, root)
                finally:
                    for key, value in previous.items():
                        if value is None:
                            os.environ.pop(key, None)
                        else:
                            os.environ[key] = value
            else:
                result = executor.run(command, root)
        if not isinstance(result, dict) or "exit_code" not in result:
            raise IntegrityConfigError(f"{name}: command executor returned an invalid result")
        output = f"{result.get('stdout', '')}\n{result.get('stderr', '')}"
        if name == "FULL_SUITE":
            _persist_full_failure_evidence(root, output, failed=int(result["exit_code"]) != 0)
        if name == "TEST_INTEGRITY" and int(result["exit_code"]) == 0:
            # unittest exits zero for skips. Treat skipped, missing, aliased or
            # otherwise unproven critical methods as a hard validation failure.
            evidence_issues = _critical_execution_issues(
                output, _critical_inventory_test_ids(root)
            )
            if evidence_issues:
                result = {
                    **result,
                    "exit_code": 1,
                    "stderr": str(result.get("stderr", ""))
                    + "\n" + "\n".join(evidence_issues),
                }
                output = f"{result.get('stdout', '')}\n{result.get('stderr', '')}"
        if name == "FULL_SUITE" and int(result["exit_code"]) == 0:
            # Prefer an exact suite-owned terminal event ledger. Verbose
            # unittest logs may contain nested runners or multiline output.
            # Keep legacy log parsing only for injected/older executors.
            if proof_path.is_file():
                try:
                    from tools.atlas_full_suite_proof import load_verified, module_proofs

                    ledger = load_verified(proof_path, sha=repository_head(root))
                    suite_cases = module_proofs(ledger)
                    suite_proof = True
                except (ValueError, OSError, KeyError, TypeError):
                    suite_cases = {}
            else:
                suite_cases = _full_suite_case_counts(output)
        command_report = {
            "group": name,
            "command": result.get("command", command),
            "exit_code": int(result["exit_code"]),
            "duration_seconds": float(result.get("duration_seconds", 0.0)),
            "tests": _test_count(output),
        }
        if reused:
            command_report["evidence_reused_from"] = "FULL_SUITE"
            command_report["evidence_kind"] = (
                "EXACT_TERMINAL_LEDGER" if suite_proof else "COMPLETE_UNITTEST_LOG"
            )
            command_report["evidence_test_cases"] = {
                module: suite_cases[module] for module in candidate_modules
            }
        if int(result["exit_code"]) != 0:
            command_report["output_tail"] = "\n".join(output.strip().splitlines()[-40:])
        commands.append(command_report)
        groups[name]["commands"].append(command_report)
        groups[name]["tests"] = command_report["tests"]
        if command_report["exit_code"] == 0:
            status = config.get("success_status", "PASS")
        else:
            status = "BLOCKED" if config.get("blocking", True) else "MEASURED_ONLY_FAILED"
        groups[name]["status"] = status
        _record_gate_progress(
            name,
            "FINISHED" if status in {"PASS", "MEASURED_ONLY"} else "FAILED",
            seconds=command_report["duration_seconds"],
        )

        group_blockers: list[str] = []
        if name == "META_INTEGRITY":
            try:
                meta = json.loads(result.get("stdout", ""))
            except (json.JSONDecodeError, TypeError) as exc:
                raise IntegrityConfigError(f"META_INTEGRITY returned invalid JSON: {exc}") from exc
            zero_counts = meta.get("zero_debt", {})
            if isinstance(zero_counts, dict):
                guardrail_counts = dict(zero_counts)
                critical_debt = sum(value for value in zero_counts.values() if isinstance(value, int))
            protections_missing = list(meta.get("protections_missing", []))
            groups[name]["details"] = {
                "protections_missing": meta.get("protections_missing", []),
                "root_of_trust": meta.get("root_of_trust", {}),
            }
        if name == "DATA_INTEGRITY":
            group_blockers, checks = _guide_details(root, config)
            groups[name]["tests"] = checks
        if name in {
            "FAULT_INJECTION",
            "CRITICAL_COVERAGE",
            "TARGETED_MUTATION",
            "MONOLITHIC_LIFECYCLE",
        }:
            try:
                groups[name]["details"] = json.loads(result.get("stdout", ""))
            except (json.JSONDecodeError, TypeError):
                groups[name]["details"] = {"parse_error": True}
            if name == "MONOLITHIC_LIFECYCLE":
                counts = groups[name]["details"].get("counts", {})
                if isinstance(counts, dict) and isinstance(counts.get("total_tests"), int):
                    groups[name]["tests"] = counts["total_tests"]
                    command_report["tests"] = counts["total_tests"]
        if status not in {"PASS", "MEASURED_ONLY"} and config.get("blocking", True) and not group_blockers:
            group_blockers.append(f"{name}_FAILED")
        groups[name]["blockers"] = group_blockers
        blockers.extend(group_blockers)

    verdict, blockers = verdict_from_groups(groups, required)
    report = {
        "schema_version": 1,
        "mode": mode,
        "head": repository_head(root),
        "risk": classification["risk"],
        "verdict": verdict,
        "base_ref": base_ref,
        "changed_files": changed,
        "groups": groups,
        "commands": commands,
        "blockers": sorted(set(blockers)),
        "duration_seconds": round(time.perf_counter() - started, 3),
        "root_of_trust_changed": bool(classification["root_of_trust"]["modified"]),
        "critical_debt": critical_debt,
        "budgets": {
            "classification": "BUDGETED",
            "status": groups["RESOURCE_BUDGETS"]["status"],
            "policy": optional_json(root, "tools/atlas_performance_budgets.json").get("metrics", {}),
        },
        "guardrails": guardrail_counts,
        "guardrail_bypass": len(protections_missing),
        "lifecycle": {
            "async": groups["ASYNC_LIFECYCLE"]["status"],
            "monolithic": groups["MONOLITHIC_LIFECYCLE"]["status"],
        },
        "coverage": groups["CRITICAL_COVERAGE"].get("details", {"verdict": "NOT_RUN"}),
        "mutation": groups["TARGETED_MUTATION"].get("details", {"verdict": "NOT_RUN"}),
        "github_protection": {
            "branch": "feature/guide-ultime-v5-ui",
            "branch_protection": "NOT_VERIFIED",
            "ruleset": "NOT_VERIFIED",
            "required_checks": "ADMIN_ACTION_REQUIRED",
            "pull_request_required": "ADMIN_ACTION_REQUIRED",
            "force_push": "NOT_VERIFIED",
            "deletion": "NOT_VERIFIED",
            "bypass": "NOT_VERIFIED",
            "codeowners": "PREPARED_LOCAL",
        },
        "counts": {
            "commands": len(commands),
            "tests": sum(command["tests"] or 0 for command in commands),
        },
        "risk_reasons": classification["reasons"],
        "diff_report": build_diff_report(changed, classification),
        "validations_required": required,
        "validation_profile": (
            "PHASE_PR_PREFLIGHT" if mode == "FAST"
            and os.environ.get("ATLAS_PHASE_PR_PREFLIGHT") == "1"
            else "STANDARD"
        ),
        "deferred_to_full": (
            ["DIFF_TARGETS", *[
                name for name in policy["groups"]
                if name not in required
                and name in {
                    *policy["risk_requirements"][classification["risk"]],
                    *classification["affected_groups"],
                }
                and name not in {"FULL_SUITE", "DATA_INTEGRITY", "DIFF_TARGETS"}
            ]]
            if mode == "FAST"
            and os.environ.get("ATLAS_PHASE_PR_PREFLIGHT") == "1"
            else []
        ),
        "evidence_reused_groups": [
            name for name in required
            if any("evidence_reused_from" in row for row in groups[name]["commands"])
        ],
        "validations_executed": [name for name in required if groups[name]["status"] != "NOT_RUN"],
        "validations_not_run": [name for name in policy["groups"] if groups[name]["status"] == "NOT_RUN"],
        "performance": {
            "resource_budgets": {
                "classification": "BUDGETED",
                "status": groups["RESOURCE_BUDGETS"]["status"],
            },
            "timing_rss_cpu": {
                "classification": "MEASURED_ONLY",
                "status": "MEASURED_ONLY",
            },
        },
    }
    return report


def _print_human(report: dict[str, Any]) -> None:
    print("ATLAS INTEGRITY")
    print()
    print(f"{'Mode':28} {report['mode']}")
    print(f"{'Risk':28} {report['risk']}")
    print(f"{'Base ref':28} {report['base_ref']}")
    print(f"{'Root of trust changed':28} {'YES' if report['root_of_trust_changed'] else 'NO'}")
    print()
    for name, group in report["groups"].items():
        if group["required"]:
            print(f"{name.replace('_', ' ').title():28} {group['status']}")
    performance = report.get("performance", {})
    if performance:
        print(f"{'Timing performance':28} {performance['timing_rss_cpu']['status']}")
    print()
    print(f"{'Critical debt':28} {report['critical_debt']}")
    print(f"{'Blockers':28} {len(report['blockers'])}")
    print()
    print(f"VERDICT: {report['verdict']}")
    if report["blockers"]:
        print()
        print("Reasons:")
        for blocker in report["blockers"]:
            print(f"- {blocker}")
    diff = report["diff_report"]
    print()
    print("DIFF REPORT")
    for key in ("app", "tests", "tools", "ci", "data", "root_of_trust", "identity_persistence"):
        value = diff[key]
        rendered = len(value) if isinstance(value, list) else ("YES" if value else "NO")
        print(f"{key.replace('_', ' ').title():28} {rendered}")
        if isinstance(value, list):
            for path in value:
                print(f"  - {path}")
    print(f"{'Validations required':28} {', '.join(report['validations_required'])}")
    print(f"{'Validations executed':28} {', '.join(report['validations_executed'])}")
    print(f"{'Validations not executed':28} {', '.join(report['validations_not_run'])}")
    print()
    print("COMMANDS")
    for command in report["commands"]:
        tests = "" if command["tests"] is None else f", tests={command['tests']}"
        print(
            f"- {command['group']}: exit={command['exit_code']}, "
            f"duration={command['duration_seconds']:.3f}s{tests}"
        )
        if command.get("output_tail"):
            print("  failure output:")
            for line in str(command["output_tail"]).splitlines():
                print(f"    {line}")


def _error_report(mode: str, base_ref: str | None, message: str, duration: float) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "mode": mode.upper(),
        "risk": "UNKNOWN",
        "verdict": "ERROR",
        "base_ref": base_ref,
        "changed_files": [],
        "groups": {},
        "commands": [],
        "blockers": [],
        "duration_seconds": round(duration, 3),
        "root_of_trust_changed": False,
        "critical_debt": None,
        "error": message,
    }


def main(argv: list[str] | None = None) -> int:
    started = time.perf_counter()
    parser = argparse.ArgumentParser(description="Run the Dofus Atlas local Zero-Trust integrity gate.")
    parser.add_argument("mode", choices=("fast", "critical", "full", "deep"))
    parser.add_argument("--base-ref")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--json", action="store_true", help="Write only the machine-readable report.")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        policy = load_policy(root, args.policy)
        base_ref = resolve_base_ref(root, args.base_ref)
        changed = changed_files(root, base_ref)
        report = execute_gate(
            root=root,
            mode=args.mode,
            base_ref=base_ref,
            changed=changed,
            policy=policy,
        )
    except Exception as exc:
        message = str(exc)
        report = _error_report(args.mode, args.base_ref, message, time.perf_counter() - started)
        if not isinstance(exc, IntegrityConfigError):
            report["traceback"] = traceback.format_exc()
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            print("ATLAS INTEGRITY")
            print()
            print("VERDICT: ERROR")
            print(f"Reason: {message}")
        return 2
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        _print_human(report)
    return exit_code_for_report(report)


if __name__ == "__main__":
    raise SystemExit(main())
