"""Which test modules and specialist jobs a PR certificate runs.

A PR declares domains; each domain has a broad list of test modules. Doctor's
impact engine then removes only the modules it proves unable to reach the
change. The mandatory floor (critical groups of the base policy, CI registry,
changed tests) is never reduced, and any doubt keeps the broad list. The test
registry (#589) then adds tests of other domains measured running a changed file.
"""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from tools.test_audit import registry

from .impact_tests import IMPACTED, NOT_REACHED

REGISTRY_SECONDS = 60.0  # Measured cost the registry may add to one PR.

# Selected separately, run together by contracts.yml: contract -> name of its check.
CONTRACTS = {
    "ai-context-ci": "AI Context / Targeted Validation",
    "encyclopedia-provider-import": "Python provider import side-effect contracts",
    "graphify-targeted-ci": "Graphify / Focused Code Contracts",
    "json-focused-data-contract": "JSON / Parity and Lookup Comparison",
    "signature-report": "Signature / Informational",
    "on-demand-tools": "Atlas Tools / Targeted Contracts",
    "on-demand-tools-windows": "Atlas Tools / Windows Optional Tools",
}

# Code each specialist job runs against the product. A job leaves the plan only
# when none of it can reach the change; tests keep this in step with the YAML.
JOB_ENTRYPOINTS: dict[str, tuple[str, ...]] = {
    "doctor-ui": (
        "tools/atlas_doctor_lib/doctor_ui_qt.py", "tests/test_doctor_ui_qt.py",
        "tests/test_guide_imported_manual_runtime_service.py",
        "tests/test_guide_imported_manual_runtime_ui.py",
        "tests/test_guide_source_objectives_ui.py",
        "tests/test_guide_source_reader_ui.py",
        "tests/test_guide_source_team_ui.py",
        "tests/test_guide_manual_selected_validation.py",
    ),
    "encyclopedia-provider-import": ("tests/test_encyclopedia_provider_lazy_boundary.py",),
    "json-focused-data-contract": (
        "tests/test_atlas_json_benchmark.py", "tests/test_atlas_json_inventory.py",
        "tests/test_atlas_json_shards.py", "tests/test_guide_prerequisite_lookup.py",
        "tests/test_quest_source_boundaries.py", "tools/atlas_json_benchmark.py",
        "tools/atlas_json_inventory.py", "tools/atlas_json_shards.py",
    ),
}


def domain_test_modules(root: Path, domain: str) -> list[str]:
    """Existing exact test modules only; never infer a PASS from an absent file."""
    tests = root / "tests"
    if domain == "ci":
        from .ci_tooling_scope import TESTS
        prefixes = [f"test_{name}.py" for name in TESTS]
        prefixes += ["test_ci_domain_certification.py"]
        missing = [p for p in prefixes if not (tests / p).is_file()]
        if missing:
            raise ValueError("Missing mandatory CI test modules: " + ", ".join(missing))
        return ["tests." + p[:-3] for p in prefixes]
    if domain == "craft":
        patterns = ("test_craft*.py", "test_phase8_memory*.py",
                    "test_memory*.py", "test_phase8_preload*.py")
    elif domain == "quests":
        patterns = ("test_quest*.py", "test_encyclopedia_provider*.py",
                    "test_encyclopedia_on_demand*.py")
    elif domain == "guides":
        patterns = ("test_guide*.py", "test_progress*.py",
                    "test_achievement*.py")
    elif domain == "ui":
        patterns = ("test_doctor_ui_qt.py", "test_pyside*.py",
                    "test_qt*.py", "test_quest_visuals*.py")
    elif domain == "startup":
        patterns = ("test_startup*.py", "test_main_startup*.py",
                    "test_launcher*.py", "test_lazy*.py")
    elif domain == "identity":
        patterns = ("test_character*.py", "test_identity*.py",
                    "test_progress_interprocess*.py")
    elif domain == "data":
        patterns = ("test_local_data*.py", "test_data*.py",
                    "test_json*.py", "test_quest_catalog*.py")
    elif domain == "organizer":
        # All existing Organizer/native hook tests plus changed tests below.
        patterns = ("test_organizer*.py", "test_runtime_lazy_macros.py",
                    "test_runtime_hook_lifecycle.py", "test_direction_macro.py",
                    "test_zaap_shortcut_import_boundary.py")
    else:
        raise ValueError("Unrecognized certification domain: " + domain)
    found = {p for pattern in patterns for p in tests.glob(pattern) if p.is_file()}
    if not found:
        raise ValueError("No real tests discovered for mandatory " + domain)
    return ["tests." + p.stem for p in sorted(found)]


def changed_test_paths(changed_paths: list[str]) -> set[str]:
    """Require changed tests and the direct audit contracts for an audit edit."""
    paths = {path for path in changed_paths if path.startswith("tests/test_") and path.endswith(".py")}
    if "tools/tool_audit.py" in changed_paths:
        paths.update({"tests/test_tool_audit.py", "tests/test_tool_catalog.py"})
    return paths


def _doubt(impact: Mapping[str, Any], candidate_sha: str) -> list[str]:
    """Why this impact report cannot remove anything; empty when it can."""
    if impact.get("status") != "CONFIRMED":
        return [str(reason) for reason in impact.get("reasons") or ()] or ["NO_IMPACT_REPORT"]
    if impact.get("candidate_sha") != candidate_sha:
        return ["IMPACT_REPORT_OF_ANOTHER_SHA"]
    if not isinstance(impact.get("tests"), Mapping):
        return ["INCOMPLETE_IMPACT_REPORT"]
    return []


def select_test_modules(*, mandatory: set[str], domain: set[str],
                        impact: Mapping[str, Any] | None,
                        candidate_sha: str) -> dict[str, Any]:
    """Mandatory modules, plus the domain modules not proven out of reach."""
    impact = impact or {}
    if reasons := _doubt(impact, candidate_sha):
        return {"mode": "BROAD", "modules": sorted(mandatory | domain), "left_out": [],
                "impacted_outside_domains": [], "reasons": reasons}
    verdicts = {name: row["verdict"] for name, row in impact["tests"].items()}
    left_out = {name for name in domain - mandatory if verdicts.get(name) == NOT_REACHED}
    impacted = {name for name, verdict in verdicts.items() if verdict == IMPACTED}
    return {
        "mode": "IMPACT", "modules": sorted((mandatory | domain) - left_out),
        "left_out": sorted(left_out),
        # Informative: the FULL suite at merge runs them.
        "impacted_outside_domains": sorted(impacted - mandatory - domain),
        "reasons": ["Domain tests proven unable to reach the change are left out"],
    }


def registry_candidates(root: Path, changed_paths: list[str], selected: set[str]) -> dict[str, Any]:
    """Unselected test modules measured running a changed file, with their cost.

    The registry can only add: absent or unreadable, it changes nothing and says so.
    """
    try:
        loaded = registry.load(root / "docs" / "audits" / "tests" / "registry")
        if not loaded["test_files"]:
            raise ValueError("empty or absent")
        costs = {name: float(cost) for name, cost in registry.tests_executing(loaded, changed_paths).items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        return {"status": "UNAVAILABLE", "reason": f"{type(error).__name__}: {error}"[:300], "costs": {}}
    return {"status": "READ", "reason": "", "costs": {
        name: cost for name, cost in costs.items() if name not in selected
        and (root / (name.replace(".", "/") + ".py")).is_file()}}


def registry_additions(candidates: Mapping[str, Any], impact: Mapping[str, Any] | None, *,
                       candidate_sha: str, budget: float = REGISTRY_SECONDS) -> dict[str, Any]:
    """Cheapest candidates first within the budget; the others stay listed."""
    impact = impact or {}
    verdicts = {} if _doubt(impact, candidate_sha) else impact["tests"]
    unreached = {name for name in candidates["costs"]
                 if verdicts.get(name, {}).get("verdict") == NOT_REACHED}
    added: dict[str, float] = {}
    over_budget: dict[str, float] = {}
    for name, cost in sorted(candidates["costs"].items(), key=lambda row: (row[1], row[0])):
        if name not in unreached:
            (added if sum(added.values()) + cost <= budget else over_budget)[name] = cost
    return {"status": candidates["status"], "reason": candidates["reason"], "budget_seconds": budget,
            "added": added, "over_budget": over_budget, "unreached": sorted(unreached)}


def unreached_jobs(impact: Mapping[str, Any] | None, *, candidate_sha: str) -> frozenset[str]:
    """Specialist jobs whose every entrypoint is proven out of reach."""
    impact = impact or {}
    if _doubt(impact, candidate_sha):
        return frozenset()
    verdicts = impact.get("entrypoints") or {}
    return frozenset(job for job, paths in JOB_ENTRYPOINTS.items()
                     if all(verdicts.get(path) == NOT_REACHED for path in paths))
