"""Doctor-first GitHub CI selection, without Qt, installs, tests or dispatch APIs.

The existing Phase adaptive gate owns application certification eligibility.
Known CI-only changes run tooling contracts without certifying the application.
This module composes those decisions with UI impact and specialist contracts.
A selected job must actually finish successfully; this plan grants no PASS.
"""
from __future__ import annotations

import json
from fnmatch import fnmatchcase
from functools import partial
from pathlib import Path
import subprocess
import sys

from scripts.windows.package_release import _publishable
from tools.atlas_integrity import classify_risk
from tools.ci_scope_gate import changed_paths
from tools.phase_adaptive_gate import critical_changed
from tools.atlas_doctor_lib.doctor_ui_ci import classify_ui
from tools.atlas_doctor_lib.ci_tooling_scope import eligible as tooling_eligible, QT_DETECTOR_PATHS
from tools.atlas_doctor_lib.high_smart_scope import eligible as high_smart_eligible
from tools.atlas_doctor_lib.ci_test_selection import CONTRACTS, JOB_ENTRYPOINTS, unreached_jobs
from tools.atlas_doctor_lib.ci_proof_reuse import load_proof, reusable_jobs
from tools.atlas_doctor_lib.impact_tests import tests_views

REGISTRY = Path(__file__).with_name('ci_routes.json')


# What a PR must really touch before it pays for the benchmark campaign (#590).
# The campaign checks the packaging contracts; the EXE waits for the App sync. The number of changed files is not a reason.
# fnmatch `*` crosses directories. test_doctor_ci_orchestrator keeps this
# inventory in step with the startup and distribution scopes of `.ai/scopes`.
HEAVY_CI_TRIGGERS: dict[str, tuple[str, ...]] = {
    'packaging': (
        'app/distribution/*', 'scripts/windows/*', 'DOFUS.bat',
        '.github/workflows/atlas-windows-distribution.yml',
    ),
    'startup': (
        'main.py', 'launch.py', 'sitecustomize.py',
        'app/constants.py', 'app/startup*.py', 'app/preload.py',
        'app/craft_preload.py', 'app/local_data_cache.py',
        'app/quest_index_prebuilt.py', 'app/background_work.py',
        'app/dev_runtime.py', 'app/session_manager*.py',
        'app/logging_setup.py', 'app/validation_log.py', 'app/core/logger.py',
        'app/pages/__init__.py', 'app/services/__init__.py',
        'app/ui/preload_popup.py', 'app/ui/splash_image.py',
        'app/windows_embed.py',
    ),
    'dependencies': ('requirements-pyside.txt',),
    'shipped_data': ('data/*',),
}
NOT_SHIPPED = frozenset({'data/AGENTS.md'})

# Benchmarks a PR runs only for the impacts above or for a change of the
# benchmark itself. A push to main keeps the wider path and domain selection.
PR_BENCHMARKS = frozenset({
    'doctor-runtime-perf', 'phase8-memory-benchmark', 'phase8-preload-benchmark',
})
BENCHMARK_OWN_CODE = ('tools/', '.github/')


def json_content_only(path: str) -> bool:
    """A data/ JSON that a release repacks without rebuilding the app (#623).

    Same paths as `repackage_data_only`: neither packaging nor startup code moves,
    so the benchmark campaign has nothing to measure.
    """
    file = Path(path)
    return (path.startswith('data/') and file.suffix.lower() == '.json'
            and '..' not in file.parts and _publishable(Path('_internal') / file))


def heavy_ci_impact(paths: list[str], *, event: str, deleted=(),
                    docs_only: bool = False, tooling_only: bool = False) -> dict:
    """Select the EXE build and benchmark campaign from what the PR touches.

    Deletions count: removing a startup module or a shipped file is an impact.
    Releases and manual dispatches keep their own unconditional entry points.
    """
    changed = sorted(p for p in set(paths) | set(deleted)
                     if p not in NOT_SHIPPED and not json_content_only(p))
    triggers = {
        name: hits for name, patterns in HEAVY_CI_TRIGGERS.items()
        if (hits := [p for p in changed
                     if any(fnmatchcase(p, pattern) for pattern in patterns)])
    }
    selected = (event == 'pull_request' and not docs_only and not tooling_only
                and bool(triggers))
    return {
        'selected': selected, 'triggers': triggers,
        'reason': ('IMPACT: ' + ', '.join(triggers) if selected else
                   'NO_PACKAGING_STARTUP_DEPENDENCY_OR_SHIPPED_DATA_IMPACT'),
    }


def _job_itself_changed(name: str, paths: list[str], ui_plan: dict) -> bool:
    """The job must run to prove its own change, whatever the product impact."""
    return (f'.github/workflows/{name}.yml' in paths
            or ('.github/workflows/contracts.yml' in paths and name in CONTRACTS)
            or (name == 'doctor-ui' and 'validator-smoke' in ui_plan.get('selected_scenarios', ())))


def job_impact(root: Path, base: str, *, event: str, domain_plan: dict, workflows: dict,
               proof: dict | None = None) -> tuple[dict | None, dict | None]:
    """Ask the engine only about selected jobs, on a known, removal-free PR.

    Second report: what changed since the proven commit, if it proved such a job.
    """
    jobs = [name for name in JOB_ENTRYPOINTS if workflows.get(name, {}).get('selected')]
    if event != 'pull_request' or domain_plan['status'] != 'READY_TO_EXECUTE' or not jobs:
        return None, None
    refs = [base]
    if (proof and proof.get('status') == 'FOUND' and not proof['identical_tree']
            and set(jobs) & set(proof['jobs'])):
        refs.append(proof['proven_sha'])
    views = tests_views(root, base_refs=refs, tests=False,
                        entrypoints=[path for name in jobs for path in JOB_ENTRYPOINTS[name]])
    return views[0], views[1] if len(views) > 1 else None


def select_workflows(paths: list[str], *, event: str, phase_route: dict,
                     ui_plan: dict, deleted=(), tooling_scope=None, domain_plan=None,
                     unreached: frozenset[str] = frozenset(),
                     reused: frozenset[str] = frozenset()) -> dict:
    if event not in {'pull_request', 'push', 'workflow_dispatch'}:
        raise ValueError('Unsupported Doctor CI event')
    registry = json.loads(REGISTRY.read_text(encoding='utf-8'))
    docs_only = bool(paths) and not deleted and all(
        (p.startswith('docs/') and p.endswith('.md')) or p in {'README.md', '.ai/context_index.json'} for p in paths
    )
    docs_only = docs_only and not critical_changed(paths)
    tooling_only = (tooling_eligible(paths, deleted=deleted) if tooling_scope is None else tooling_scope)
    tooling_only = (tooling_only and phase_route.get('route') in {'FULL', 'SCOPED'}
                    and ui_plan.get('status') != 'REVIEW_REQUIRED' and event != 'workflow_dispatch')
    if any(path in QT_DETECTOR_PATHS for path in paths):
        # A detector can be tooling-only only when both the real Windows
        # Success oracle AND its existing validator are scheduled. No scoped
        # certification is permitted if the UI planner cannot prove this.
        required = {'validator-smoke', 'achievement-detail'}
        tooling_only = (tooling_only and ui_plan.get('status') == 'UI_REQUIRED'
                        and required <= set(ui_plan.get('selected_scenarios', ())))
    risk = classify_risk(paths)["risk"]
    # The independently reviewed HIGH canary is the sole exception to the
    # risk-level FULL trigger, and only after canonical Phase verifies SCOPED.
    # The Phase router already checks test closure; this cannot select SCOPED.
    high_smart = (event == 'pull_request' and risk == "HIGH"
                  and high_smart_eligible(Path(__file__).resolve().parents[2], paths, deleted=deleted)
                  and phase_route.get('route') == 'SCOPED')
    full = event == 'workflow_dispatch' or (not docs_only and not tooling_only and (
        bool(deleted) or bool(critical_changed(paths))
        or (risk in {"HIGH", "CRITICAL"} and not high_smart)
        or phase_route.get('route') != 'SCOPED'
        or ui_plan.get('status') == 'REVIEW_REQUIRED'))
    phase = (not docs_only and not tooling_only) or event == 'workflow_dispatch'
    # FULL is the canonical suite, not an instruction to replay every unrelated
    # specialist. Unknown scope, removals and policy changes retain the broad fallback.
    # An independently covered Qt detector change still requires the canonical
    # FULL when mixed with product code. It does not, on its own, justify
    # running every unrelated provider, JSON and packaging specialist.
    # Unmapped UI impact, unknown policy or non-detector trust changes retain
    # the exhaustive fallback. Never reduce the FULL requirement itself.
    critical = critical_changed(paths)
    covered_qt_detector = (
        bool(critical) and set(critical) <= QT_DETECTOR_PATHS
        and ui_plan.get('status') == 'UI_REQUIRED'
        and {'validator-smoke', 'achievement-detail', 'guides-success', 'guides-lanyel'}
            <= set(ui_plan.get('selected_scenarios', ()))
    )
    specialist_fallback = full and (event == 'workflow_dispatch'
        or (bool(critical) and not covered_qt_detector) or bool(deleted)
        or phase_route.get('route') not in {'SCOPED', 'FULL'}
        or ui_plan.get('status') == 'REVIEW_REQUIRED')
    # Domain planning cannot be a free-standing PR assertion: fail closed if
    # the supplied route disagrees with the closed-world path classification.
    modular_ready = (event == 'pull_request'
        and isinstance(domain_plan, dict)
        and domain_plan.get('status') == 'READY_TO_EXECUTE'
        and not deleted
        and not domain_plan.get('unknown_paths')
        and not domain_plan.get('deleted_paths')
        and bool(domain_plan.get('domains'))
        and set(domain_plan.get('changed_paths', ())) == set(paths))
    if modular_ready:
        from tools.ci_domain_certification import owners_for
        for path in paths:
            owners = owners_for(path)
            if not owners.issubset(set(domain_plan['domains'])):
                modular_ready = False
                break
    if modular_ready:
        # The domain runner checks all closed-world consumers and baseline CI
        # tests. Replaying unrelated providers/package jobs is not equivalent
        # to stronger certification, just duplicated runner work.
        specialist_fallback = False
    benchmark = heavy_ci_impact(
        paths, event=event, deleted=deleted, docs_only=docs_only,
        tooling_only=tooling_only)
    # A planning decision is not evidence of an executed or passed benchmark.
    benchmark['selected'] = bool(benchmark['selected'] and phase)
    # Exceptions to impact-only benchmarks. A scope Doctor cannot establish keeps
    # the broad fallback, benchmarks included. The bounded HIGH canary merges on
    # host RAM/preload evidence instead of a FULL (ci_smart_host_proof).
    # An uncertain UI impact runs every UI scenario; it says nothing about RAM.
    unknown_scope = specialist_fallback and (
        phase_route.get('route') not in {'SCOPED', 'FULL'}
        or not isinstance(domain_plan, dict) or bool(domain_plan.get('unknown_paths')))
    impact_only = (event == 'pull_request' and not benchmark['selected']
                   and not high_smart and not unknown_scope)
    decisions = {}
    for name, patterns in registry.items():
        hits = [p for p in paths if any(fnmatchcase(p, pat) for pat in patterns)]
        benchmark_without_impact = impact_only and name in PR_BENCHMARKS
        if benchmark_without_impact:
            hits = [p for p in hits if p.startswith(BENCHMARK_OWN_CODE)]
        fallback = specialist_fallback and not benchmark_without_impact
        selected = (bool(hits) and not docs_only) or fallback
        reasons = ['Changed paths: ' + ', '.join(hits)] if hits else []
        if fallback:
            reasons.append('FULL_REQUIRED: preserve independent specialist validation')
        if name in {'ai-context-ci', 'signature-report'}:
            selected, reasons = True, ['Repository metadata checked on every candidate']
        elif name == 'app-ci':
            selected = event == 'push' and (bool(hits) or full)
            reasons = ['Main fast application checks; Phase owns the only automatic FULL']
        elif name == 'doctor-certification':
            user_domains = {'quests', 'guides', 'ui', 'startup', 'identity', 'data'}
            selected = event == 'pull_request' and phase and (
                not modular_ready or bool(user_domains & set(domain_plan['domains'])))
            reasons = ['Independent user journeys for selected application consumers']
            if modular_ready and not selected:
                reasons = ['CI contracts executed in exact-SHA domain runner; no user journey owner']
        elif name == 'doctor-ui':
            selected = bool(ui_plan.get('selected_scenarios')) or ui_plan.get('status') == 'REVIEW_REQUIRED'
            reasons = ['Canonical UI impact: ' + ui_plan.get('status', 'UNKNOWN')]
            if ui_plan.get('uncertainty'):
                reasons += ui_plan['uncertainty']
        elif name == 'atlas-windows-distribution':
            # A PR plan may validate packaging but cannot publish a release.
            selected = event == 'pull_request' and (bool(hits) or specialist_fallback)
            reasons = ['PR packaging impact; publication retains independent host attestation']
        if modular_ready:
            owners = set(domain_plan['domains'])
            # Independent domain obligations remain mandatory even when no
            # matching path pattern exists in the legacy specialist registry.
            required_by_domain = {
                'phase8-memory-benchmark': {'craft'},
                'phase8-preload-benchmark': {'startup'},
                'doctor-runtime-perf': {'startup'},
                'encyclopedia-provider-import': {'quests'},
                'json-focused-data-contract': {'data', 'guides'},
            }
            if owners & required_by_domain.get(name, set()) and not benchmark_without_impact:
                selected = True
                reasons.append('Independent required domain benchmark/contract')
            if name == 'doctor-ui' and 'ui' in owners:
                selected = True
                reasons.append('Required UI domain is impacted')
            if (selected and name in unreached | reused and not high_smart
                    and not _job_itself_changed(name, paths, ui_plan)):
                selected = False
                reasons = ['PROVEN_UNREACHED: no code run by this job can reach the change'
                           if name in unreached else
                           'PROVEN_REUSED: green on an earlier commit of this PR, unreached since']
        # On an impacting PR, the single Doctor Complete job ALREADY executes these
        # exact specialist workflows and archives their results. Scheduling
        # a second sibling job with the same GitHub concurrency group cancels
        # one of them and breaks certification even if both were healthy.
        # Do not waive anything: the complete suite is explicitly required by
        # pre-full-gate, safe-validation and the Doctor final verdict.
        complete_suite_owners = {
            'atlas-windows-distribution', 'doctor-ui', 'graphify-map',
            'phase8-memory-benchmark', 'phase8-preload-benchmark',
        }
        if benchmark['selected'] and name in complete_suite_owners:
            selected = False
            reasons = ['COVERED_BY_REQUIRED_DOCTOR_COMPLETE_SAME_SHA: '
                       'canonical specialist runs once inside Doctor benchmark-first']
        decisions[name] = {'selected': selected, 'reasons': reasons or ['No changed consumer']}
    return {
        'phase': phase, 'full': full, 'docs_only': docs_only, 'tooling_only': tooling_only,
        'specialist_fallback': specialist_fallback,
        'benchmark_first': benchmark['selected'],
        'benchmark_selection': benchmark,
        'workflows': decisions,
        'outputs': {'phase': phase, 'full': full, 'tooling_only': tooling_only,
                    'benchmark_first': benchmark['selected'], **{
            name.replace('-', '_'): row['selected'] for name, row in decisions.items()
        }},
    }


def _git(root: Path, *args: str) -> str:
    return subprocess.check_output(['git', *args], cwd=root, text=True,
                                   encoding='utf-8', timeout=40).strip()


def plan_ci(root: Path, *, base_ref: str, candidate_sha: str, event: str,
            output: Path, proof: dict | None = None) -> dict:
    if _git(root, 'rev-parse', 'HEAD') != candidate_sha:
        raise ValueError('Doctor candidate differs from checked-out HEAD')
    if _git(root, 'status', '--porcelain', '--untracked-files=no'):
        raise ValueError('Doctor requires an unmodified candidate')
    base = _git(root, 'rev-parse', '--verify', base_ref + '^{commit}')
    # An absent base/initial push must block rather than turn into an empty diff.
    _git(root, 'merge-base', base, candidate_sha)
    paths, deleted = changed_paths(root, base)
    route_file = output.with_name('phase_route.json')
    route_file.unlink(missing_ok=True)
    command = [sys.executable, '-m', 'tools.phase_adaptive_gate', 'decide',
               '--base-ref', base, '--expected-sha', candidate_sha,
               '--output', str(route_file)]
    if event == 'workflow_dispatch':
        command.append('--force-full')
    try:
        finished = subprocess.run(command, cwd=root, capture_output=True,
                                  text=True, timeout=200, check=False)
        route = json.loads(route_file.read_text(encoding='utf-8')) if finished.returncode == 0 else {}
        if route.get('candidate_sha') != candidate_sha or route.get('base_sha') != base:
            route = {}
    except (OSError, ValueError, subprocess.SubprocessError):
        route = {}  # Missing/unreadable canonical decision mandates a real FULL.
    ui = classify_ui(root, paths, candidate_sha=candidate_sha, base_sha=base, deleted=deleted)
    from tools.ci_domain_certification import plan_domains, scope_owners_at
    # Legacy Doctor changed_paths lists live paths only while deleted carries
    # removed paths separately. The independent domain router receives the
    # *complete* exact diff so removals stay blocking rather than raising
    # before Doctor can record its fail-closed plan.
    every_path = sorted(set(paths) | set(deleted))
    # Same `.ai` scope ownership as the certification runner: a file it knows is
    # not "unknown" here. Unreadable ownership keeps the broad fallback.
    try:
        scope_owners = tuple(scope_owners_at(sha, every_path) for sha in (base, candidate_sha))
    except (OSError, ValueError, subprocess.SubprocessError):
        scope_owners = ()
    domain_plan = plan_domains(base_sha=base, candidate_sha=candidate_sha,
                               paths=every_path, deleted=deleted, scope_owners=scope_owners)
    select = partial(
        select_workflows, paths, event=event, phase_route=route, ui_plan=ui, deleted=deleted,
        tooling_scope=tooling_eligible(paths, deleted=deleted, root=root, base_sha=base),
        domain_plan=domain_plan)
    result = select()
    impact, since = job_impact(root, base, event=event, domain_plan=domain_plan,
                               workflows=result['workflows'], proof=proof)
    unreached = unreached_jobs(impact, candidate_sha=candidate_sha)
    reused = reusable_jobs(proof, since=since, scenarios=ui.get('selected_scenarios', ()),
                           candidate_sha=candidate_sha) if impact else frozenset()
    if unreached | reused:
        result = select(unreached=unreached, reused=reused)
    execution_mode = ('PR_DOMAIN_MODULES' if event == 'pull_request' and result['phase']
                      else 'RELEASE_FULL' if event in {'push', 'workflow_dispatch'}
                      else 'FOCUSED_CONTRACTS')
    return {
        'schema_version': 1, 'status': 'PLANNED', 'candidate_sha': candidate_sha,
        'base_sha': base, 'event': event, 'risk': classify_risk(paths)['risk'],
        'changed_paths': paths, 'deleted_paths': deleted,
        'phase_route': route, 'ui_plan': ui, 'execution_mode': execution_mode,
        'domain_plan': domain_plan, **result,
        'test_impact': {key: impact[key] for key in ('status', 'reasons', 'entrypoints')}
                       if impact else {'status': 'NOT_REQUIRED', 'reasons': [], 'entrypoints': {}},
        'proof_reuse': {key: (proof or {}).get(key) for key in
                        ('status', 'reason', 'proven_sha', 'run_url')} | {'jobs': sorted(reused)},
        'tests_executed': False, 'phase_certified': False, 'merge_authorized': False,
    }


def command_ci(root: Path, args) -> dict:
    # Written next to the plan by tools.ci_pr_proof, bound to the candidate SHA.
    proof = load_proof(args.output.with_name('previous_proof.json'))
    report = plan_ci(root, base_ref=args.base_ref, candidate_sha=args.expected_sha,
                     event=args.event, output=args.output, proof=proof)
    report['required_jobs'] = ['certify'] if report['phase'] else ['focused-validation']
    chosen = [name for name, row in report['workflows'].items() if row['selected']]
    # One call runs every selected contract; its own verdict requires each of them.
    report['contracts'] = [name for name in chosen if name in CONTRACTS]
    report['required_jobs'] += [name.replace('-', '_') for name in chosen if name not in CONTRACTS]
    if report['contracts']:
        report['required_jobs'].append('contracts')
    if args.event == 'pull_request':
        report['required_jobs'].append('pr-fast-validation')
        if report['benchmark_first']:
            report['required_jobs'].append('doctor-benchmark-first')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    if args.github_output:
        with args.github_output.open('a', encoding='utf-8') as stream:
            for key in ('required_jobs', 'contracts'):
                stream.write(key + '=' + json.dumps(report[key]) + '\n')
            for key, selected in report['outputs'].items():
                stream.write(f'{key}={str(selected).lower()}\n')
    if not args.json:
        print(f"Doctor CI: {report['risk']} — FULL={report['full']}")
    return report
