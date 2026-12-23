"""What the base of a PR obliges its certificate to run, read from the base commit.

The PR may edit the registry and the policy: both stay an exact lower bound.
"""
from __future__ import annotations

import ast
from collections.abc import Callable, Iterable, Mapping
import json


def baseline_obligations(git: Callable[..., str], *, base_sha: str, domains: Iterable[str],
                         groups: Mapping[str, Iterable[str]]) -> tuple[set[str], tuple[str, ...]]:
    """Critical modules of the base policy, and the CI contracts of its registry."""
    # Baseline policy and baseline CI contract registry must remain an exact
    # lower bound even when the PR changes its own candidate routing code.
    baseline_ci_registry = git("show", f"{base_sha}:tools/atlas_doctor_lib/ci_tooling_scope.py")
    parsed = ast.parse(baseline_ci_registry)
    previous_tests = None
    for node in parsed.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "TESTS" for target in node.targets
        ):
            previous_tests = ast.literal_eval(node.value)
    if (not isinstance(previous_tests, tuple) or not previous_tests
            or any(not isinstance(item, str) for item in previous_tests)):
        raise ValueError("Cannot independently authenticate original CI test registry")
    from tools.atlas_doctor_lib.ci_tooling_scope import TESTS as candidate_ci_tests
    if not set(previous_tests) <= set(candidate_ci_tests):
        raise ValueError("Candidate removed mandatory baseline CI contracts")
    prior = json.loads(git("show", f"{base_sha}:tools/atlas_integrity_policy.json"))
    if prior.get("schema_version") != 1:
        raise ValueError("Unrecognized baseline policy")
    base_ci = prior.get("groups", {}).get("CI_INTEGRITY", {}).get("modules")
    if not isinstance(base_ci, list) or not base_ci:
        raise ValueError("Missing original CI certification obligations")
    module_names: set[str] = set()
    for domain in domains:
        if domain == "metadata":
            continue
        if domain not in groups:
            raise ValueError("Unrecognized domain has no baseline obligations")
        for group_name in groups[domain]:
            group = prior.get("groups", {}).get(group_name)
            if (not isinstance(group, dict) or group.get("runner") != "unittest_modules"
                    or not group.get("critical") or not isinstance(group.get("modules"), list)
                    or not group["modules"] or any(
                        not isinstance(n, str) or not n.startswith("tests.test_")
                        for n in group["modules"])):
                raise ValueError("Baseline critical domain group missing: " + group_name)
            module_names.update(group["modules"])
    if "ci" in domains:
        module_names.update(base_ci)
    return module_names, previous_tests
