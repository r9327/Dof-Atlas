from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import textwrap
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts.windows import repackage_data_only
from tools.atlas_doctor_lib.ci_test_selection import CONTRACTS
from tools.atlas_doctor_lib.ci_orchestrator import (
    heavy_ci_impact, json_content_only, plan_ci, select_workflows)
from tools.atlas_doctor_lib.ci_tooling_scope import TESTS

ROOT = Path(__file__).resolve().parents[1]
SCOPED = {'route': 'SCOPED'}
UI_NONE = {'status': 'NOT_APPLICABLE', 'selected_scenarios': []}


class DoctorCiOrchestratorTests(unittest.TestCase):
    def select(self, paths, *, route=SCOPED, event='pull_request', ui=UI_NONE, deleted=()):
        return select_workflows(paths, event=event, phase_route=route, ui_plan=ui, deleted=deleted)

    def test_exe_and_benchmarks_follow_what_the_pr_touches_not_its_size(self):
        # L24 (#523): 12 files, 4 of them progression services. Used to rebuild the EXE.
        progression = [
            '.ai/context_index.json', '.ai/scopes/encyclopedia_guide.yaml',
            '.ai/scopes/persistence_identity.yaml', '.ai/scopes/project_docs.yaml',
            'app/core/progress_coordinator.py',
            'app/modules/encyclopedia/services/guide_progress_service.py',
            'app/modules/encyclopedia/services/quest_progress_service.py',
            'app/modules/encyclopedia/services/serialized_achievement_progress_service.py',
            'docs/plans/atlas-v4-20-progression.md',
            'tests/test_guide_continuous_navigation.py',
            'tests/test_progress_single_commit_owner.py', 'tests/test_project_guardrails.py',
        ]
        many = ['app/modules/encyclopedia/providers/p%d.py' % i for i in range(40)]
        for paths in (progression, many):
            plan = self.select(paths, route={'route': 'FULL'})
            self.assertFalse(plan['benchmark_first'])
            for name in ('phase8-memory-benchmark', 'phase8-preload-benchmark',
                         'doctor-runtime-perf', 'atlas-windows-distribution'):
                self.assertFalse(plan['workflows'][name]['selected'], name)
            # Behaviour validation is not a benchmark: it stays mandatory.
            self.assertTrue(plan['full'])
            self.assertTrue(plan['phase'])
            self.assertTrue(plan['workflows']['doctor-certification']['selected'])
            self.assertTrue(plan['workflows']['graphify-map']['selected'])

    def test_one_impacting_file_is_enough_for_the_exe_and_benchmarks(self):
        for category, path in (
            ('packaging', 'app/distribution/install.py'),
            ('packaging', 'scripts/windows/quest_assets_lock.json'),
            ('packaging', 'DOFUS.bat'),
            ('startup', 'main.py'), ('startup', 'app/startup_cache_warmup.py'),
            ('startup', 'app/startup_new_module.py'),
            ('dependencies', 'requirements-pyside.txt'),
            ('shipped_data', 'data/dofus_atlas_world.db'),
            ('shipped_data', 'data/images/items/capes/1.png'),
        ):
            for change in ({'paths': [path]}, {'paths': ['app/a.py'], 'deleted': [path]}):
                with self.subTest(path=path, change=change):
                    plan = self.select(route={'route': 'FULL'}, **change)
                    self.assertTrue(plan['benchmark_first'])
                    self.assertEqual(plan['benchmark_selection']['triggers'], {category: [path]})
                    self.assertEqual(plan['benchmark_selection']['reason'], 'IMPACT: ' + category)

    def test_json_content_does_not_pay_for_the_benchmark_campaign(self):
        guide = 'data/routes/guide_ultime_manual/manifest_v1.json'
        quest = 'data/encyclopedia/quests/quests.json'
        for paths, deleted in (([guide], ()), ([guide, quest], ()), ([guide], (quest,))):
            with self.subTest(paths=paths, deleted=deleted):
                self.assertFalse(heavy_ci_impact(paths, event='pull_request', deleted=deleted)['selected'])
        plan = self.select([guide, quest], route={'route': 'FULL'})
        self.assertFalse(plan['benchmark_first'])
        for name in ('phase8-memory-benchmark', 'phase8-preload-benchmark',
                     'doctor-runtime-perf', 'atlas-windows-distribution'):
            self.assertFalse(plan['workflows'][name]['selected'], name)
        # The content itself is still validated.
        self.assertTrue(plan['phase'] and plan['full'])
        self.assertTrue(plan['workflows']['json-focused-data-contract']['selected'])
        # Any other shipped file keeps the campaign, and is the only stated reason.
        for shipped in ('data/images/items/capes/1.png', 'data/dofus_atlas_world.db', 'main.py'):
            with self.subTest(shipped=shipped):
                mixed = heavy_ci_impact([guide, shipped], event='pull_request')
                self.assertTrue(mixed['selected'])
                self.assertEqual([shipped], sum(mixed['triggers'].values(), []))

    def test_json_exception_is_exactly_what_a_release_repacks(self):
        def repacked(path: str) -> bool:
            # Past the path check, the empty fixture fails on something else.
            with tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                manifest = root / 'manifest.json'
                manifest.write_text('{}', encoding='utf-8')
                with patch.object(repackage_data_only, 'parse_manifest', return_value=SimpleNamespace(
                        schema_version=1, source_sha='a' * 40, archive_parts=None)):
                    try:
                        repackage_data_only.repackage_data_only(
                            root / 'missing.zip', manifest, root, [path], root / 'out', 'b' * 40, '1')
                    except FileNotFoundError:
                        return True
                    except ValueError as error:
                        self.assertIn('Not an independently publishable JSON path', str(error))
                        return False
            self.fail('the missing previous release was accepted')

        tracked = subprocess.run(['git', 'ls-files', 'data/*.json'], cwd=ROOT, capture_output=True,
                                 text=True, encoding='utf-8', check=True).stdout.splitlines()
        self.assertGreater(len(tracked), 100)
        edge = ['data/A.JSON', 'data/local/zaaps.json', 'data/local/other.json', 'data/quest_progress.json',
                'data/tools/x.json', 'data/assets/themes/dofus_unity/x.json', 'data/../main.json',
                'data/x.json.py', 'data/x.webp', 'data/x.db', 'data/AGENTS.md', 'config/x.json', 'mydata/x.json']
        verdicts = {path: repacked(path) for path in tracked + edge}
        self.assertEqual({path: json_content_only(path) for path in verdicts}, verdicts)
        self.assertEqual({True, False}, set(verdicts.values()))

    def test_heavy_triggers_cover_startup_and_distribution_scopes(self):
        for scope in ('startup_lifecycle', 'distribution_launcher'):
            listed = re.findall(r'^  - (\S+)$', (ROOT / f'.ai/scopes/{scope}.yaml').read_text(
                encoding='utf-8').split('shared_dependencies:')[0], re.M)
            shipped = [p for p in listed if not p.startswith('tests/')]
            self.assertTrue(shipped)
            for path in shipped:
                with self.subTest(scope=scope, path=path):
                    self.assertTrue(heavy_ci_impact([path], event='pull_request')['selected'])

    def test_main_push_and_benchmark_changes_keep_their_benchmarks(self):
        pushed = self.select(['app/core/json_store.py'], event='push')
        self.assertTrue(pushed['full'])
        self.assertFalse(pushed['benchmark_first'])
        self.assertTrue(pushed['workflows']['phase8-memory-benchmark']['selected'])
        self.assertTrue(pushed['workflows']['phase8-preload-benchmark']['selected'])
        for path, name in (
            ('tools/benchmark_phase8_memory.py', 'phase8-memory-benchmark'),
            ('tools/benchmark_phase8_preload.py', 'phase8-preload-benchmark'),
            ('tools/atlas_doctor_lib/perf.py', 'doctor-runtime-perf'),
        ):
            with self.subTest(path=path):
                self.assertTrue(self.select([path], route={'route': 'FULL'})['workflows'][name]['selected'])

    def test_known_removal_keeps_specialists_but_unknown_scope_also_keeps_benchmarks(self):
        from tools.ci_domain_certification import plan_domains
        kept, removed = 'app/services/quest_character_cache.py', 'app/pages/quest_character_cache.py'
        for owners, benchmarks in (
            (({kept: 'encyclopedia_quests', removed: 'encyclopedia_quests'},), False),
            ((), True),
        ):
            domain = plan_domains(base_sha='a' * 40, candidate_sha='b' * 40, scope_owners=owners,
                                  paths=[removed, kept], deleted=[removed])
            plan = select_workflows([kept], event='pull_request', phase_route={'route': 'FULL'},
                                    ui_plan=UI_NONE, deleted=[removed], domain_plan=domain)
            with self.subTest(owners=owners):
                self.assertTrue(plan['full'])
                self.assertTrue(plan['specialist_fallback'])
                self.assertTrue(plan['workflows']['json-focused-data-contract']['selected'])
                self.assertFalse(plan['benchmark_first'])
                for name in ('phase8-memory-benchmark', 'phase8-preload-benchmark', 'doctor-runtime-perf'):
                    self.assertEqual(plan['workflows'][name]['selected'], benchmarks, name)

    def test_planner_reads_the_same_scope_ownership_as_the_certification_runner(self):
        from unittest.mock import patch
        head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
        path = 'tests/test_data_store_query_plans.py'  # Owned only through .ai/scopes.
        with (tempfile.TemporaryDirectory() as folder,
              patch('tools.atlas_doctor_lib.ci_orchestrator._git', side_effect=lambda _r, *a: {
                  'status': ''}.get(a[0], head)),
              patch('tools.atlas_doctor_lib.ci_orchestrator.changed_paths', return_value=([path], []))):
            report = plan_ci(ROOT, base_ref=head, candidate_sha=head, event='pull_request',
                             output=Path(folder) / 'plan.json')
        self.assertEqual(report['domain_plan']['unknown_paths'], [])
        self.assertEqual(report['domain_plan']['scope_routed_paths'], [path])

    def test_every_pull_request_workflow_cancels_superseded_runs(self):
        checked = []
        for path in sorted((ROOT / '.github/workflows').glob('*.yml')):
            header = path.read_text(encoding='utf-8').split('\njobs:', 1)[0]
            if not re.search(r'^  pull_request:', header, re.M):
                continue
            filters = re.findall(r"^ +- ['\"]?([^'\"\s]*[/.][^'\"\s]*)['\"]?$", header, re.M)
            if filters == [f'.github/workflows/{path.name}']:
                continue  # Runs only while that workflow itself is being edited.
            checked.append(path.stem)
            with self.subTest(workflow=path.name):
                block = re.search(r'^concurrency:\n(?:  .*\n)+', header + '\n', re.M)
                self.assertIsNotNone(block)
                self.assertRegex(block[0], r'group: .*(pull_request\.number|github\.ref)')
                self.assertIn('cancel-in-progress: true', block[0])
        # The exact list, so that no workflow can escape this check unnoticed.
        self.assertEqual(checked, [
            'atlas-exhaustive-benchmark', 'atlas-short-full-app', 'delivery-guard',
            'doctor-full-scope-graphify', 'focused-qt', 'guides-final-phase8-memory', 'phase-certification',
            'scoped-pr-ci', 'static-debt',
        ])

    def test_ci_tooling_tests_never_import_the_qt_test_package(self):
        # `Doctor / Focused CI Evidence` runs them without PySide6; `tests/__init__.py` needs it.
        for name in TESTS:
            source = (ROOT / f'tests/test_{name}.py').read_text(encoding='utf-8')
            found = [alias.name for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Import)
                     for alias in node.names]
            found += [node.module or '' for node in ast.walk(ast.parse(source)) if isinstance(node, ast.ImportFrom)]
            self.assertFalse({item.partition('.')[0] for item in found} & {'tests', 'PySide6'}, name)

    def test_a_superseded_certification_is_stopped_and_never_counts(self):
        central = (ROOT / '.github/workflows/phase-certification.yml').read_text(encoding='utf-8')
        certify = central.split('\n  certify:\n', 1)[1].split('    steps:', 1)[0]
        condition = ' '.join(certify.split('    if: >-\n', 1)[1].split('    name:', 1)[0].split())
        # GitHub never stops a running job whose own condition holds after a cancellation.
        self.assertTrue(condition.startswith('!cancelled() && '), condition)
        self.assertNotIn('always()', condition)
        for name in ('doctor-verdict', 'safe-validation', 'certification-policy'):
            job = central.split(f'\n  {name}:\n', 1)[1].split('    steps:', 1)[0]
            self.assertIn('    if: always() && ', job, name)
            self.assertIn('certify', job.split('needs: [', 1)[1].split(']', 1)[0], name)

    def test_campaign_deduplicates_canonical_specialists(self):
        paths = [
            'app/preload.py',
            '.github/workflows/atlas-doctor-complete-benchmark.yml',
            '.github/workflows/phase8-preload-benchmark.yml',
            'tools/atlas_doctor_lib/ci_orchestrator.py',
            'tests/test_doctor_ci_orchestrator.py',
        ]
        plan = self.select(paths, route={'route': 'FULL'}, ui={
            'status': 'UI_REQUIRED', 'selected_scenarios': ['guides-success']})
        self.assertTrue(plan['benchmark_first'])
        for name in ('phase8-memory-benchmark', 'phase8-preload-benchmark',
                     'doctor-ui', 'atlas-windows-distribution', 'graphify-map'):
            with self.subTest(specialist=name):
                self.assertFalse(plan['workflows'][name]['selected'])
                self.assertIn('COVERED_BY_REQUIRED_DOCTOR_COMPLETE_SAME_SHA',
                              plan['workflows'][name]['reasons'][0])
                self.assertFalse(plan['outputs'][name.replace('-', '_')])
        self.assertTrue(plan['workflows']['ai-context-ci']['selected'])
        self.assertTrue(plan['workflows']['signature-report']['selected'])

    def test_small_changes_and_policy_docs_do_not_run_exhaustive_campaign(self):
        self.assertFalse(self.select(['app/ui/theme.py'])['benchmark_first'])
        self.assertFalse(self.select(['docs/usage.md', 'PHASE_CERTIFICATION.md'])['benchmark_first'])
        self.assertFalse(self.select(
            ['tools/atlas_doctor_lib/ci_orchestrator.py', '.github/workflows/phase-certification.yml'],
            route={'route': 'FULL'})['benchmark_first'])
        self.assertFalse(heavy_ci_impact(['main.py'], event='push')['selected'])
        self.assertFalse(heavy_ci_impact(['data/AGENTS.md'], event='pull_request')['selected'])

    def test_deletions_are_counted_and_benchmark_not_faked_by_risk(self):
        d = ['app/startup_preflight.py']
        self.assertTrue(heavy_ci_impact([], deleted=d, event='pull_request')['selected'])
        self.assertFalse(heavy_ci_impact([], deleted=d, event='pull_request',
                                         tooling_only=True)['selected'])
        self.assertFalse(self.select(['app/core/json_store.py'], route={'route':'FULL'})['benchmark_first'])

    def test_benchmark_first_workflow_is_explicitly_sequenced_and_not_double_triggered(self):
        phase = (ROOT / '.github/workflows/phase-certification.yml').read_text(encoding='utf-8')
        suite = (ROOT / '.github/workflows/atlas-doctor-complete-benchmark.yml').read_text(encoding='utf-8')
        self.assertIn('  doctor-benchmark-first:', phase)
        self.assertIn('needs: [doctor-plan, doctor-benchmark-first, pr-fast-validation', phase)
        self.assertIn("report['required_jobs'].append('doctor-benchmark-first')",
                      (ROOT / 'tools/atlas_doctor_lib/ci_orchestrator.py').read_text(encoding='utf-8'))
        self.assertIn('  workflow_call:', suite)
        self.assertNotIn('  pull_request:', suite)
        self.assertIn('doctor-benchmark-first, focused-validation', phase)

    def test_docs_only_retains_metadata_and_required_pr_check_without_heavy_jobs(self):
        p = self.select(['docs/usage.md', '.ai/context_index.json'], route={})
        self.assertFalse(p['full'])
        self.assertFalse(p['phase'])
        self.assertEqual({k for k, v in p['workflows'].items() if v['selected']},
                         {'ai-context-ci', 'signature-report'})

    def test_mixed_docs_and_code_does_not_hide_code_impact(self):
        p = self.select(['docs/usage.md', 'app/preload.py'])
        self.assertTrue(p['phase'])
        self.assertTrue(p['benchmark_first'])
        for name in ('phase8-preload-benchmark', 'phase8-memory-benchmark'):
            self.assertIn('COVERED_BY_REQUIRED_DOCTOR_COMPLETE_SAME_SHA',
                          p['workflows'][name]['reasons'][0])

    def test_high_smart_canary_keeps_phase_and_specialists_but_not_full(self):
        from tools.atlas_doctor_lib.high_smart_scope import HIGH_SOURCE
        selection = self.select([HIGH_SOURCE], route={'route': 'SCOPED'})
        self.assertTrue(selection['phase'])
        self.assertFalse(selection['full'])
        self.assertFalse(selection['tooling_only'])
        self.assertFalse(selection['specialist_fallback'])
        # SMART can only optimize PR feedback, never a main/release push.
        self.assertTrue(self.select([HIGH_SOURCE], event='push')['full'])
        self.assertTrue(self.select([HIGH_SOURCE], event='workflow_dispatch')['full'])
        self.assertTrue(selection['workflows']['phase8_memory_benchmark']['selected'] if
                        'phase8_memory_benchmark' in selection['workflows']
                        else selection['workflows']['phase8-memory-benchmark']['selected'])
        for kwargs in ({'route': {'route': 'FULL'}},
                       {'deleted': [HIGH_SOURCE]},
                       {'ui': {'status': 'REVIEW_REQUIRED'}}):
            with self.subTest(kwargs=kwargs):
                self.assertTrue(self.select([HIGH_SOURCE], **kwargs)['full'])
        self.assertTrue(self.select([HIGH_SOURCE, 'app/core/json_store.py'])['full'])

    def test_agent_policy_docs_use_existing_ci_domain(self):
        from tools.ci_domain_certification import plan_domains
        paths = ["AGENTS.md", "AI_ENTRYPOINT.md", "PHASE_CERTIFICATION.md"]
        domain = plan_domains(base_sha="a" * 40, candidate_sha="b" * 40,
                              paths=paths)
        self.assertEqual(domain["domains"], ["ci"])
        selection = select_workflows(
            paths, event="pull_request", phase_route={"route": "FULL"},
            ui_plan=UI_NONE, tooling_scope=False, domain_plan=domain)
        self.assertTrue(selection["full"])
        self.assertFalse(selection["specialist_fallback"])
        self.assertFalse(selection["workflows"]["doctor-certification"]["selected"])
        self.assertFalse(selection["workflows"]["json-focused-data-contract"]["selected"])
        # A policy/agent-docs-only PR must not pay for unrelated Windows,
        # Qt, RAM, preload, packaging or application specialists.
        self.assertTrue(selection["phase"])
        self.assertEqual(
            {name for name, job in selection["workflows"].items() if job["selected"]},
            {"ai-context-ci", "signature-report"},
        )
        # The "full" risk marker is not evidence of an executed FULL.
        self.assertTrue(selection["full"])

    def test_exact_domain_ci_only_skips_unrelated_user_journeys(self):
        from tools.ci_domain_certification import plan_domains
        paths = ['tools/atlas_doctor_lib/ci_orchestrator.py',
                 '.github/workflows/phase-certification.yml']
        domain = plan_domains(base_sha='a' * 40, candidate_sha='b' * 40,
                              paths=paths)
        selection = select_workflows(
            paths, event='pull_request', phase_route={'route': 'FULL'},
            ui_plan=UI_NONE, tooling_scope=False, domain_plan=domain)
        self.assertTrue(selection['phase'])
        self.assertTrue(selection['full'])  # risk label, not PR execution
        self.assertFalse(selection['specialist_fallback'])
        self.assertFalse(selection['workflows']['doctor-certification']['selected'])
        self.assertFalse(selection['workflows']['encyclopedia-provider-import']['selected'])
        self.assertFalse(selection['workflows']['json-focused-data-contract']['selected'])
        self.assertTrue(selection['workflows']['ai-context-ci']['selected'])

    def test_modular_domain_requires_independent_benchmark_even_without_path_hit(self):
        from tools.ci_domain_certification import plan_domains
        cases = [
            (['tools/benchmark_phase8_memory.py'], 'phase8-memory-benchmark'),
            (['app/modules/encyclopedia/providers/provider.py'], 'encyclopedia-provider-import'),
            (['data/large_file_contracts.json'], 'json-focused-data-contract'),
            (['main.py'], 'phase8-preload-benchmark'),
        ]
        for paths, required in cases:
            domain = plan_domains(base_sha='a' * 40, candidate_sha='b' * 40, paths=paths)
            r = select_workflows(paths, event='pull_request', phase_route={'route': 'FULL'},
                                 ui_plan=UI_NONE, tooling_scope=False, domain_plan=domain)
            with self.subTest(paths=paths):
                job = r['workflows'][required]
                self.assertTrue(job['selected'] or (
                    r['outputs']['benchmark_first'] and
                    'COVERED_BY_REQUIRED_DOCTOR_COMPLETE_SAME_SHA' in job['reasons'][0]))

    def test_unknown_or_untrusted_domain_cannot_disable_specialists(self):
        paths = ['tools/atlas_doctor_lib/ci_orchestrator.py']
        forged = {'status': 'READY_TO_EXECUTE', 'changed_paths': paths,
                  'domains': ['craft'], 'deleted_paths': [], 'unknown_paths': []}
        selection = select_workflows(
            paths, event='pull_request', phase_route={'route': 'FULL'},
            ui_plan=UI_NONE, tooling_scope=False, domain_plan=forged)
        self.assertTrue(selection['specialist_fallback'])
        self.assertTrue(selection['workflows']['doctor-certification']['selected'])
        self.assertTrue(selection['workflows']['json-focused-data-contract']['selected'])

    def test_unknown_or_deleted_changes_fall_back_to_real_full(self):
        for kwargs in ({'route': {}}, {'route': {'route': 'INVALID'}}, {'deleted': ['app/old.py']},
                       {'ui': {'status': 'REVIEW_REQUIRED'}}):
            with self.subTest(kwargs=kwargs):
                p = self.select(['app/new.py'], **kwargs)
                self.assertTrue(p['full'])
                self.assertTrue(p['phase'])
                self.assertTrue(p['workflows']['phase8-memory-benchmark']['selected'])

    def test_explicit_manual_certification_cannot_be_downscoped_by_docs(self):
        self.assertTrue(self.select(['docs/a.md'], event='workflow_dispatch')['full'])
        self.assertTrue(self.select(['docs/a.md'], event='workflow_dispatch')['phase'])

    def test_policy_document_is_not_an_ordinary_doc(self):
        p = self.select(['PHASE_CERTIFICATION.md'], route={})
        self.assertTrue(p['full'])
        self.assertFalse(p['docs_only'])

    def test_ui_scenarios_use_the_canonical_selection(self):
        p = self.select(['app/ui/theme.py'], ui={
            'status': 'UI_REQUIRED', 'selected_scenarios': ['guides-success']})
        self.assertTrue(p['workflows']['doctor-ui']['selected'])
        self.assertFalse(p['workflows']['app-ci']['selected'])
        self.assertTrue(self.select(['app/ui/theme.py'], event='push')['workflows']['app-ci']['selected'])

    def test_uncertain_ui_impact_runs_all_registered_scenarios_and_full(self):
        from tools.atlas_doctor_lib.doctor_ui_ci import exhaustive_review_plan, SCENARIOS
        original = {'status': 'REVIEW_REQUIRED', 'selected_scenarios': [],
                    'uncertainty': ['UNMAPPED_DEPENDENCY'], 'candidate_sha': 'a' * 40}
        campaign = exhaustive_review_plan(original)
        self.assertEqual(original['status'], 'REVIEW_REQUIRED')
        self.assertEqual(campaign['selected_scenarios'], sorted(SCENARIOS))
        self.assertEqual(campaign['uncertainty'], original['uncertainty'])
        self.assertEqual(campaign['status'], 'UI_REQUIRED')
        selection = self.select(['tools/unknown.py'], ui=original)
        self.assertTrue(selection['full'])
        self.assertTrue(selection['workflows']['doctor-ui']['selected'])

    def test_exhaustive_ui_fallback_never_accepts_dirty_or_wrong_sha(self):
        from unittest.mock import patch
        from tools.atlas_doctor_lib.doctor_ui_ci import plan_ui
        head, base = 'a' * 40, 'b' * 40
        for actual, dirty, expected in [(head, '', 'UI_REQUIRED'), (head, ' M app/a.py', 'REVIEW_REQUIRED'), (base, '', 'REVIEW_REQUIRED')]:
            with patch('tools.atlas_doctor_lib.doctor_ui_ci.git_value', side_effect=[actual, dirty, base]), patch('tools.atlas_doctor_lib.doctor_ui_ci.changed_paths', return_value=(['new.bin'], [])):
                report = plan_ui(ROOT, base, head, exhaustive_on_review=True)
            self.assertEqual(report['status'], expected)
            self.assertEqual(bool(report.get('exhaustive_on_review')), expected == 'UI_REQUIRED')

    def test_main_plan_never_starts_release_publishing_or_pr_only_doctor(self):
        p = self.select(['app/distribution/install.py'], route={}, event='push')
        self.assertFalse(p['workflows']['atlas-windows-distribution']['selected'])
        self.assertFalse(p['workflows']['doctor-certification']['selected'])
        self.assertTrue(p['workflows']['app-ci']['selected'])

    def test_known_high_risk_full_does_not_replay_unrelated_specialists(self):
        p = self.select(['app/core/json_store.py'], route={'route': 'FULL'},
                        ui={'status': 'UI_REQUIRED', 'selected_scenarios': ['guides-success']})
        self.assertTrue(p['full'])
        self.assertTrue(p['phase'])
        self.assertFalse(p['specialist_fallback'])
        self.assertFalse(p['workflows']['phase8-memory-benchmark']['selected'])
        self.assertFalse(p['workflows']['phase8-preload-benchmark']['selected'])
        self.assertFalse(p['workflows']['json-focused-data-contract']['selected'])
        self.assertFalse(p['workflows']['atlas-windows-distribution']['selected'])
        self.assertFalse(p['workflows']['doctor-runtime-perf']['selected'])

    def test_mixed_guide_and_verified_qt_detector_keeps_full_but_not_all_specialists(self):
        paths = [
            'app/modules/encyclopedia/views/shared_manual_guide_view.py',
            'tools/atlas_doctor_lib/doctor_ui_qt.py',
            'tests/test_guide_manual_selected_validation.py',
        ]
        covered_ui = {'status': 'UI_REQUIRED', 'selected_scenarios': [
            'validator-smoke', 'achievement-detail', 'guides-success',
            'guides-lanyel', 'guide-quests',
        ]}
        routed = self.select(paths, route={'route': 'FULL'}, ui=covered_ui)
        self.assertTrue(routed['phase'])
        self.assertTrue(routed['full'])  # Never waive the mandatory FULL.
        self.assertFalse(routed['specialist_fallback'])
        self.assertTrue(routed['workflows']['doctor-ui']['selected'])
        self.assertFalse(routed['workflows']['phase8-memory-benchmark']['selected'])
        self.assertFalse(routed['workflows']['phase8-preload-benchmark']['selected'])
        self.assertFalse(routed['workflows']['atlas-windows-distribution']['selected'])
        self.assertFalse(routed['workflows']['json-focused-data-contract']['selected'])
        self.assertFalse(routed['workflows']['encyclopedia-provider-import']['selected'])

        # An incomplete UI campaign, unknown policy or other trust owner
        # must still dispatch the exhaustive specialist safety fallback.
        for kwargs in (
            {'ui': {'status': 'REVIEW_REQUIRED', 'selected_scenarios': ['validator-smoke']}},
            {'ui': {'status': 'UI_REQUIRED', 'selected_scenarios': ['validator-smoke']}},
            {'route': {}},
        ):
            with self.subTest(kwargs=kwargs):
                self.assertTrue(self.select(paths, route=kwargs.get('route', {'route': 'FULL'}),
                                            ui=kwargs.get('ui', covered_ui))['specialist_fallback'])
        unknown_trust = self.select(
            [paths[0], 'tools/atlas_doctor_lib/runtime_observation.py'],
            route={'route': 'FULL'}, ui=covered_ui,
        )
        self.assertTrue(unknown_trust['full'])
        self.assertTrue(unknown_trust['specialist_fallback'])

    def test_known_workflow_uses_focused_ci_contracts_without_application_full(self):
        p = self.select(['.github/workflows/phase-certification.yml'])
        self.assertFalse(p['full'])
        self.assertFalse(p['phase'])
        self.assertTrue(p['tooling_only'])
        self.assertFalse(p['specialist_fallback'])
        self.assertFalse(p['workflows']['json-focused-data-contract']['selected'])

    def test_small_router_change_is_focused_but_runtime_mixture_or_unknown_is_not(self):
        for path in ('tools/atlas_doctor_lib/ci_orchestrator.py',
                     'tools/atlas_doctor_lib/ci_routes.json', 'tests/test_doctor_ui_ci.py'):
            with self.subTest(path=path):
                p = self.select([path], route={'route': 'FULL'})
                self.assertFalse(p['full'])
                self.assertTrue(p['tooling_only'])
        for extra in ('app/core/json_store.py', 'tools/new_router.py',
                      'tools/atlas_integrity.py', '.github/rulesets/main.json',
                      'requirements-pyside.txt', '.github/workflows/unknown.yml'):
            with self.subTest(extra=extra):
                self.assertTrue(self.select(['tools/atlas_doctor_lib/ci_orchestrator.py', extra],
                                            route={'route': 'FULL'})['full'])
        self.assertTrue(self.select(['tools/atlas_doctor_lib/ci_orchestrator.py'], route={})['full'])
        self.assertTrue(self.select(['tools/atlas_doctor_lib/ci_orchestrator.py'],
                                    deleted=['tools/old.py'])['full'])
        self.assertTrue(self.select(['tools/atlas_doctor_lib/ci_orchestrator.py'],
                                    event='workflow_dispatch')['full'])

    def test_focused_ci_runs_and_stores_real_36_capability_witnesses(self):
        workflow = (ROOT / '.github/workflows/phase-certification.yml').read_text(encoding='utf-8')
        focused = workflow.split('  focused-validation:', 1)[1].split('  certify:', 1)[0]
        self.assertIn('run_capability_witnesses(Path.cwd(), timeout=240)', focused)
        self.assertIn('validate_capability_evidence(Path.cwd(), witness)', focused)
        self.assertIn("witness['status'] != 'PASS'", focused)
        self.assertIn("checked['status'] != 'PASS'", focused)
        self.assertIn('artifacts/doctor_ci/capability_evidence.json', focused)
        self.assertIn("if p['tooling_only']:", focused)
        self.assertIn('if-no-files-found: error', focused)
        self.assertIn('if: always()', focused)
        self.assertIn("witness['raw_stderr_chars']", focused)
        self.assertIn("Doctor stderr tail:", focused)

    def test_focused_ci_exports_public_real_agent_json_round_trip(self):
        workflow = (ROOT / '.github/workflows/phase-certification.yml').read_text(encoding='utf-8')
        focused = workflow.split('  focused-validation:', 1)[1].split('  certify:', 1)[0]
        self.assertIn("run_agent_action(Path.cwd(), action='plan'", focused)
        self.assertIn("json.loads(output_path.read_text(encoding='utf-8'))", focused)
        self.assertIn("parsed.get('exact_sha') != git_state(Path.cwd())['head']", focused)
        self.assertIn("a.get('symbol') == 'run_capability_witnesses'", focused)
        self.assertIn("parsed.get('source_evidence', {}).get('independent_ci_attested') is not False", focused)
        self.assertIn("parsed.get('certification', {}).get('full_certified') is not False", focused)
        self.assertIn('artifacts/doctor_ci/agent_plan.json', focused)
        self.assertIn('watch_ui_regressions(', focused)
        self.assertIn('baseline_sessions=[], candidate_sessions=[]', focused)
        self.assertIn("watch['status'] != 'NOT_COVERED'", focused)
        self.assertIn('artifacts/doctor_ci/ui_regression_watch.json', focused)

    def test_doctor_only_behavior_evidence_is_focused_not_app_release_certification(self):
        paths = [
            'tools/atlas_doctor.py',
            'tools/atlas_doctor_lib/capability_matrix.py',
            'tools/atlas_doctor_lib/capability_evidence.py',
            'tools/atlas_doctor_lib/agent_protocol.py',
            'tests/test_atlas_doctor_capabilities.py',
            'tests/test_atlas_doctor_capability_evidence.py',
            'tests/test_atlas_doctor_agent_protocol.py',
            '.ai/context_index.json',
            'docs/audit-remediation/2026-10-17/07-doctor-capability-ci-evidence.md',
        ]
        result = self.select(paths, route={'route': 'FULL'})
        self.assertTrue(result['tooling_only'])
        self.assertFalse(result['full'])
        self.assertFalse(result['phase'])
        self.assertFalse(result['workflows']['doctor-ui']['selected'])
        self.assertTrue(result['workflows']['graphify-targeted-ci']['selected'])
        for mixed in ['app/modules/encyclopedia/views/guides_view.py',
                      'tools/atlas_doctor_lib/runtime_observation.py',
                      'tests/test_guide_ultime_v5_ui.py']:
            with self.subTest(mixed=mixed):
                result = self.select([*paths, mixed], route={'route': 'FULL'})
                self.assertTrue(result['full'])
                self.assertTrue(result['phase'])
        self.assertTrue(self.select(paths, route={'route': 'INVALID'})['full'])
        self.assertTrue(self.select(paths, deleted=['tools/old_capability.py'])['full'])
        self.assertTrue(self.select(paths, event='workflow_dispatch')['full'])
    def test_real_ui_detector_is_focused_only_with_success_and_smoke_evidence(self):
        from tools.atlas_doctor_lib.ci_tooling_scope import eligible, QT_DETECTOR_PATHS

        paths = [
            'tools/atlas_doctor_lib/doctor_ui.py',
            'tools/atlas_doctor_lib/doctor_ui_qt.py',
            'tools/atlas_doctor_lib/ui_raster_oracle.py',
            'tools/atlas_doctor_lib/ui_contrast_oracle.py',
            'tools/atlas_doctor_lib/doctor_ui_ci.py',
            'tests/test_doctor_ui.py',
            'tests/test_doctor_ui_ci.py',
            'tests/test_doctor_ui_qt.py',
            'tools/atlas_doctor_lib/ci_tooling_scope.py',
            'tools/atlas_doctor_lib/ci_orchestrator.py',
            'tests/test_doctor_ci_orchestrator.py',
            '.github/workflows/doctor-ui.yml',
            '.ai/context_index.json',
        ]
        self.assertEqual(len(QT_DETECTOR_PATHS), 5)
        self.assertTrue(eligible(paths, root=ROOT, base_sha='HEAD'))
        # Caller without a verified local source may not downscope.
        self.assertFalse(eligible(paths))
        ui = {'status': 'UI_REQUIRED',
              'selected_scenarios': ['validator-smoke', 'achievement-detail']}
        good = select_workflows(paths, event='pull_request',
                                phase_route={'route': 'FULL'}, ui_plan=ui,
                                tooling_scope=eligible(paths, root=ROOT, base_sha='HEAD'))
        self.assertTrue(good['tooling_only'])
        self.assertFalse(good['full'])
        self.assertFalse(good['phase'])
        self.assertFalse(good['specialist_fallback'])
        self.assertTrue(good['workflows']['doctor-ui']['selected'])
        self.assertFalse(good['workflows']['phase8-memory-benchmark']['selected'])
        self.assertFalse(good['workflows']['json-focused-data-contract']['selected'])
        for bad_ui in (
            {'status': 'UI_REQUIRED', 'selected_scenarios': ['validator-smoke']},
            {'status': 'UI_REQUIRED', 'selected_scenarios': ['achievement-detail']},
            {'status': 'REVIEW_REQUIRED', 'selected_scenarios': ['validator-smoke', 'achievement-detail']},
        ):
            with self.subTest(bad_ui=bad_ui):
                result = select_workflows(
                    paths, event='pull_request', phase_route={'route': 'FULL'},
                    ui_plan=bad_ui, tooling_scope=True,
                )
                self.assertTrue(result['full'])
                self.assertTrue(result['phase'])
        self.assertFalse(eligible(paths + ['app/modules/encyclopedia/views/achievements_view.py'],
                                  root=ROOT))

    def test_tooling_scope_rejects_unsafe_module_import_in_qt_detector(self):
        from tools.atlas_doctor_lib.ci_tooling_scope import eligible
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            target = root / 'tools/atlas_doctor_lib/doctor_ui_qt.py'
            target.parent.mkdir(parents=True)
            for content in (
                'from app.ui import theme\\n',
                'from PySide6.QtWidgets import QWidget\\n',
                '__import__("app.ui.theme")\\n',
            ):
                target.write_text(content.replace('\\n', '\n'), encoding='utf-8')
                self.assertFalse(eligible(['tools/atlas_doctor_lib/doctor_ui_qt.py'],
                                          root=root, base_sha='HEAD'))
            target.write_text(
                'def worker():\\n    from PySide6.QtWidgets import QWidget\\n'.replace('\\n', '\n'),
                encoding='utf-8',
            )
            self.assertTrue(eligible(['tools/atlas_doctor_lib/doctor_ui_qt.py'],
                                     root=root, base_sha='HEAD'))

    def test_integrity_policy_only_allows_additive_ci_test_wiring(self):
        from tools.atlas_doctor_lib.ci_tooling_scope import eligible
        from unittest.mock import patch
        paths = ['tools/atlas_integrity_policy.json']
        original = {'groups': {'CI_INTEGRITY': {'modules': ['tests.existing']}},
                    'certification': {'minimum_mode': 'FULL'}}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'tools').mkdir()
            policy = root / paths[0]
            def accepts(body):
                policy.write_text(json.dumps(body))
                with patch('tools.atlas_doctor_lib.ci_tooling_scope.subprocess.check_output',
                           return_value=json.dumps(original)):
                    return eligible(paths, root=root, base_sha='a' * 40)
            updated = json.loads(json.dumps(original))
            updated['groups']['CI_INTEGRITY']['modules'].append('tests.test_doctor_ci_orchestrator')
            self.assertTrue(accepts(updated))
            updated['certification']['minimum_mode'] = 'FAST'
            self.assertFalse(accepts(updated))
            updated = json.loads(json.dumps(original))
            updated['groups']['CI_INTEGRITY']['modules'] = ['tests.test_doctor_ci_orchestrator']
            self.assertFalse(accepts(updated))
            self.assertFalse(eligible(paths))

    def test_provider_contract_is_selected_for_provider_changes(self):
        p = self.select(['app/modules/encyclopedia/providers/quest_provider.py'])
        self.assertTrue(p['workflows']['encyclopedia-provider-import']['selected'])
        low = self.select(['tools/atlas_json_raw.py'])
        self.assertFalse(low['workflows']['encyclopedia-provider-import']['selected'])

    def test_real_git_diff_rename_and_missing_planner_cannot_become_empty_scope(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def git(*args):
                return subprocess.check_output(['git', *args], cwd=root, text=True, stderr=subprocess.DEVNULL).strip()
            git('init');git('config', 'user.name', 'CI Test');git('config', 'user.email', 'ci@example.invalid')
            (root / 'app').mkdir()
            (root / 'app/old.py').write_text('VALUE = 1\n')
            git('add', '.');git('commit', '-m', 'base');base = git('rev-parse', 'HEAD')
            git('mv', 'app/old.py', 'app/new.py');git('commit', '-m', 'rename');head = git('rev-parse', 'HEAD')
            # No tools in this isolated checkout: a failed canonical planner must cause FULL.
            report = plan_ci(root, base_ref=base, candidate_sha=head, event='pull_request',
                             output=root / 'artifacts/plan.json')
            self.assertEqual(report['changed_paths'], ['app/new.py'])
            self.assertEqual(report['deleted_paths'], ['app/old.py'])
            self.assertTrue(report['full'])
            self.assertFalse(report['tests_executed'])
            with self.assertRaises((ValueError, subprocess.SubprocessError)):
                plan_ci(root, base_ref='missing-base', candidate_sha=head, event='pull_request', output=root / 'plan.json')
            with self.assertRaises(ValueError):
                plan_ci(root, base_ref=base, candidate_sha=base, event='pull_request', output=root / 'plan.json')
            (root / 'app/new.py').write_text('VALUE = 2\n')
            with self.assertRaises(ValueError):
                plan_ci(root, base_ref=base, candidate_sha=head, event='pull_request', output=root / 'plan.json')

    def test_pre_full_contract_gate_is_executable_fail_closed(self):
        central = (ROOT / '.github/workflows/phase-certification.yml').read_text(
            encoding='utf-8'
        )
        job = central.split('  pre-full-gate:', 1)[1].split('  certify:', 1)[0]
        script = textwrap.dedent(job.split('        run: |', 1)[1])
        successful = {
            'doctor-plan': {'result': 'success'},
            'pr-fast-validation': {'result': 'success'},
            'doctor_certification': {'result': 'success'},
            'phase8_memory_benchmark': {'result': 'success'},
            'signature_report': {'result': 'skipped'},  # Unselected optional job.
        }
        required = ['certify', 'pr-fast-validation', 'doctor_certification',
                    'phase8_memory_benchmark']
        def execute(rows, mandatory):
            env = {**os.environ, 'DOCTOR_REQUIRED': json.dumps(mandatory),
                   'DOCTOR_RESULTS': json.dumps(rows)}
            return subprocess.run([sys.executable, '-c', script], env=env,
                                  text=True, capture_output=True)
        ok = execute(successful, required)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        for key, status in (
            ('pr-fast-validation', 'failure'),
            ('doctor_certification', 'cancelled'),
            ('phase8_memory_benchmark', 'skipped'),
            ('phase8_memory_benchmark', 'failure'),
        ):
            rows = json.loads(json.dumps(successful))
            rows[key]['result'] = status
            with self.subTest(job=key, status=status):
                self.assertNotEqual(execute(rows, required).returncode, 0)
        rows = json.loads(json.dumps(successful))
        rows['signature_report']['result'] = 'failure'
        self.assertNotEqual(execute(rows, required).returncode, 0)
        self.assertNotEqual(execute(successful, ['certify', 'unknown_job']).returncode, 0)
        self.assertNotEqual(execute(successful, []).returncode, 0)
        self.assertNotEqual(execute(successful, ['pr-fast-validation']).returncode, 0)

    def test_actual_final_verdict_rejects_skipped_failed_or_cancelled_selected_ci(self):
        source = (ROOT / '.github/workflows/phase-certification.yml').read_text(encoding='utf-8')
        script = textwrap.dedent(source.rsplit('        run: |\n', 1)[1])
        for result, expected in [('success', 0), ('skipped', 1), ('failure', 1), ('cancelled', 1)]:
            env = {**os.environ, 'DOCTOR_REQUIRED': '["certify"]',
                   'DOCTOR_RESULTS': json.dumps({'doctor-plan': {'result': 'success'}, 'certify': {'result': result}})}
            done = subprocess.run([sys.executable, '-c', script], env=env, capture_output=True)
            self.assertEqual(done.returncode, expected, done.stderr)
        for value in ('{}', '{"doctor-plan":{"result":"failure"}}'):
            env = {**os.environ, 'DOCTOR_REQUIRED': '', 'DOCTOR_RESULTS': value}
            self.assertNotEqual(subprocess.run([sys.executable, '-c', script], env=env, capture_output=True).returncode, 0)

    def test_job_timing_observer_cannot_replace_or_weaken_verdict(self):
        source = (ROOT / ".github/workflows/phase-certification.yml").read_text(
            encoding="utf-8")
        verdict = source.split("  doctor-verdict:", 1)[1]
        observer = verdict.split("      - name: Publish measured CI job timings (advisory)", 1)[1].split(
            "      - name: Reject failed or skipped selected CI", 1)[0]
        self.assertIn("continue-on-error: true", observer)
        self.assertIn("jobs?per_page=100", observer)
        self.assertIn("started_at", observer)
        self.assertIn("completed_at", observer)
        self.assertIn("not billing", observer)
        self.assertIn("Required CI did not succeed", verdict)
        self.assertNotIn("continue-on-error: true", verdict.split(
            "      - name: Reject failed or skipped selected CI", 1)[1])

    def test_doctor_plan_preflights_exact_sha_whitespace_and_ai_index(self):
        workflow = (ROOT / '.github/workflows/phase-certification.yml').read_text(encoding='utf-8')
        plan = workflow.split('  doctor-plan:', 1)[1].split('  focused-validation:', 1)[0]
        self.assertIn('Fail fast on PR whitespace and stale AI context', plan)
        self.assertIn('test "$(git rev-parse HEAD)" = "$CANDIDATE_SHA"', plan)
        self.assertIn('git diff --check "$BASE_SHA...HEAD"', plan)
        self.assertIn('python -m tools.ai_context check', plan)
        self.assertLess(plan.index('git diff --check'), plan.index('Determine required CI from exact Git diff'))

    def test_single_automatic_entry_and_no_required_public_check_rename(self):
        registry = json.loads((ROOT / 'tools/atlas_doctor_lib/ci_routes.json').read_text(encoding='utf-8'))
        file_of = {name: 'contracts' if name in CONTRACTS else name for name in registry}
        for name in registry:
            source = (ROOT / f'.github/workflows/{file_of[name]}.yml').read_text(encoding='utf-8')
            trigger = source.split('permissions:', 1)[0]
            self.assertIn('  workflow_call:', trigger, name)
            self.assertNotIn('  pull_request:', trigger, name)
            self.assertNotIn('  push:', trigger, name)
        central = (ROOT / '.github/workflows/phase-certification.yml').read_text(encoding='utf-8')
        # The exact name on every Ready PR; evaluated in test_public_pr_ci_guardrails.
        self.assertIn("|| 'Public PR / Safe Validation' }}", central)
        self.assertNotIn('      - edited\n', central)
        self.assertNotIn('      - converted_to_draft\n', central)
        self.assertIn('name: Require successful Doctor plan', central)
        self.assertIn('if: always() && github.event_name == \'pull_request\'', central)
        certify = central.split('  certify:', 1)[1].split('    steps:', 1)[0]
        self.assertIn('needs: [doctor-plan, pre-full-gate]', certify)
        self.assertIn("needs.pre-full-gate.result == 'success'", certify)
        self.assertIn("needs.doctor-plan.result == 'success'", certify)
        prereq = central.split('  pre-full-gate:', 1)[1].split('  certify:', 1)[0]
        for name in ('pr-fast-validation', 'doctor_certification',
                     'doctor_ui', 'phase8_memory_benchmark',
                     'phase8_preload_benchmark', 'graphify_map'):
            self.assertIn(name, prereq)
        self.assertNotIn('certify,', prereq.split('needs: [', 1)[1].split(']', 1)[0])
        self.assertNotIn('safe-validation', prereq.split('needs: [', 1)[1].split(']', 1)[0])
        self.assertNotIn('title', certify)
        self.assertNotIn('draft', certify)
        required_public = central.split('  safe-validation:', 1)[1].split('    steps:', 1)[0]
        self.assertIn('pr-fast-validation', required_public)
        self.assertIn('certify', required_public)
        for name in registry:
            self.assertIn(file_of[name].replace('-', '_'), required_public)
        self.assertIn('static_debt', required_public)


if __name__ == '__main__':
    unittest.main()
