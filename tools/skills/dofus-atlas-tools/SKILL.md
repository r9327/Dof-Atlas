---
name: dofus-atlas-tools
description: Route AI agents through the canonical Dofus Atlas repository tooling for discovery, diagnostics, dependency analysis, integrity checks and controlled maintenance work.
---

# Dofus Atlas Tools

Use this skill when the task concerns repository tooling, diagnostics, code-health analysis, dependency/consumer discovery, integrity, Guide validation, CI/quality checks or controlled maintenance in Dofus Atlas.

This file is a routing playbook, not a second registry. The canonical machine-readable source of truth for AI-facing tools is `tools/tool_catalog.py` plus each tool's `TOOL_SPEC`. Never copy a tool's full CLI contract into this skill when the catalog can expose it directly.

## Start here

1. Start with root `AGENTS.md`; read the applicable `AI_ENTRYPOINT.md` ranges (full fallback) and `tools/AGENTS.md` for tool changes.
2. For non-trivial work, use the current ROAD IA scope and the canonical grouped
   Doctor `agent plan` below with --startup (context status and work card included).
   Do not repeat their standalone commands after a current successful preflight.
3. Discover extra tools only when needed; use the relevant catalog filter and
   TOOL_SPEC before selecting a specialist, not an unconditional full inventory.

The stable protocol is `agent plan`, then `agent check`, then `agent validate`.
Read the selected exact rule ranges, full fallback when required.

For automatic agent execution, prefer canonical entry points that are both safe and automation-ready:

```powershell
py -3.13 -m tools.tool_catalog --preferred-only --safe-only --ready-only --json
```

Inspect one exact tool before using it when its contract, side effects or cost are not already known:

```powershell
py -3.13 -m tools.tool_catalog --tool tools/atlas_doctor.py --json
```

Filter by a required capability rather than guessing a script name:

```powershell
py -3.13 -m tools.tool_catalog --capability validation --safe-only --json
```

Use `--max-cost` and `--limit` when the task calls for a bounded/cheap discovery pass.
For an explicit full tool-inventory task, `py -3.13 -m tools.tool_catalog --json`
remains available; do not run it as a default startup step.

## Mandatory Doctor/AI execution loop

When coding, **consume** the `ai_tool_workflow` object returned by
`py -3.13 -m tools.atlas_doctor agent plan <paths> --base-ref HEAD --json --compact --startup` before edits.
After edits, use the same paths with `agent check --run-tests --json` (same test
selection as the PR certificate; read `not_covered` for what did not run),
inspect the individual `approved_oss_execution.tools` statuses, then
`agent validate`. If scope expands, replan.

For tools beyond Doctor and Graphify, the authorized command and artifact
route is `docs/atlas-tools-on-demand.md`. Use `/atlas tools` to discover the
canonical catalog, and the exact approved `audit`, `ponytail`, `oss` or
`bench` modes when the agent has no checkout; do not invent an arbitrary
remote tool-execution command or treat a simulated eight-process bench as
live DOFUS evidence.

If the agent has **GitHub-only access** (no executable checkout), it may
request Doctor or Graphify on an open PR (including Draft) using the authorized
on-demand workflow described in `docs/doctor-on-demand-pr.md`. Read the
report/artifact for the exact current PR HEAD, not just the workflow definition.
Do not claim local tests or Windows behavior from a remote Ubuntu diagnostic.

The `native_routes` are recommendations for calling the existing owners;
they are not proof that a tool ran. `oss_recommendations` may contain
evaluated or rejected projects that must **not** be launched. Only the
approved, already-installed Ruff and zizmor adapters may run automatically.
An absent scanner remains a reported gap. Local Windows readiness uses
`tools/setup_doctor_oss.ps1` in check-only mode by default; installation
requires the explicit `-Install` switch. Follow #346 for real-PC proof.

### Integration paths actually implemented

The Doctor agent result now exposes `oss_local_preflight` and
`oss_selection.local_package_probes/local_binary_probes` for *relevant*
candidate IDs. These read installed package metadata or PATH only. They do not
install, import, execute, license, or qualify the detected candidates.

- Python or workflow edits: the existing `agent check --run-tests` owns scoped
  unit tests and the already approved Ruff/zizmor subprocesses. Keep their
  individual `CLEAN/FINDINGS/NOT_AVAILABLE/ERROR` states intact.
- Changes to the OSS router: the canonical `tools.ai_context.recommended_tests`
  now routes its actual Doctor OSS tests into the **existing** unittest runner.
  When Hypothesis is locally installed, the same selector additionally runs
  `tests.test_doctor_oss_hypothesis`. A missing dependency is not PASS.
- JSON data evaluation: the canonical catalog now advertises
  `tools.atlas_json_benchmark` with explicit `--compare-parsers`
  (stdlib/orjson/msgspec), `--compare-streaming` (ijson quest parity) and
  `--compare-compression` (zlib/zstandard round-trip). These are **manual
  offline trials**, not a runtime parser/installer migration or RAM proof.
- Local visual/font assets: Doctor can propose `oss --asset-trial` to compare
  *explicit* image files using ImageHash, or `oss --font-trial` to inspect
  selected Unity TTF/OTF using fontTools. Both commands are read-only, opt-in,
  bounded, and do not demonstrate safe deletion, licence or Qt rendering.
- Hypothesis: select the existing targeted test owner when the package is
  installed; missing is not PASS. Qt/Launcher/Organizer/Guide specialists use
  their established owners and branch-specific sources, never a fabricated
  common runtime or third-party scanner.
- An `OPT_IN_TRIAL_AVAILABLE` candidate means a tested invocation path has
  been *implemented*, **not** that its dependency is present, the command ran,
  or the backend has been approved for runtime. `locally_available=true`
  does not authorize any new binary. Preserve independent Windows-only proofs.

## Routing rules

- Broad repository health or post-change verification: select the current Doctor contract through `tools.tool_catalog` and follow its declared modes/costs.
- Structural refactor, deletion, dependency/cycle work or blast-radius analysis: Graphify is mandatory under the root contract. Read `GRAPHIFY.md`, use an exact-candidate-SHA graph when available, and confirm important consumers against source/tests before changing code.
- Tool inventory, consolidation or readiness analysis: use `py -3.13 -m tools.tool_audit --json` together with `tools.tool_catalog`; neither is sole proof that an apparently unused file is dead.
- AI context/navigation: use `tools.ai_context` and the scope manifests under `.ai/scopes/` rather than inventing a parallel context index.
- Integrity, Guide, agent/planner or other specialist work: query the catalog for the capability first, then use the selected canonical entry point and its `TOOL_SPEC`.

## Staged Guide previews (Phase 0, explicit and non-active)

The canonical `atlas-guide-pipeline` entry point exposes the exact-SHA
read-only CLI, while `atlas-guide-candidate-store` remains a mutation-capable
**library only** (no standalone CLI or automatic agent execution). Query the
pipeline's current `TOOL_SPEC` from `tools.tool_catalog` before use.
On-demand inspection uses the immutable candidate store: no scan at
application startup and no automatic route import.

```powershell
py -3.13 -m tools.tool_catalog --tool tools/atlas_guide_pipeline.py --json
py -3.13 -m tools.atlas_guide_pipeline --preview-root artifacts/guide-candidates --expected-selected <64-character-sha256> --list
py -3.13 -m tools.atlas_guide_pipeline --preview-root artifacts/guide-candidates --expected-selected <64-character-sha256> --route-id source_guide:fictional-example
py -3.13 -m tools.atlas_guide_pipeline --preview-root artifacts/guide-candidates --expected-selected <64-character-sha256> --route-id source_guide:fictional-example --stage-id source:fictional-example:step-1
```

An explicit pinned selection is mandatory. Unknown IDs, stale pointers,
tampering and absent stores block the read; a candidate is always
`NOT_CERTIFIED` and `runtime_activation=false`. This is tooling for
synthetic previews and independent verification, **not** an authorization to
publish, activate, mutate progress, or register one of the 95 real guides.
Continue to enforce the independent witness/sequence gates before any real
guide is staged and the full Phase 0/Graphify/Doctor/Windows rules before
runtime integration.

## Specialist skills

Use a matching project skill from `.agents/skills/` for task-specific guidance (navigation, root-cause debugging, Graphify cleanup, Qt UI, persistence, Dofus data, validation and performance). These are focused playbooks, not alternative registries or weaker gates: the catalog, Doctor, Graphify and the permanent guardrails remain authoritative.

## Safety and mutations

Read-only discovery is the default. Do not automatically execute a tool merely because `safe_for_agent` is true; automatic execution requires `automation_ready=true` in the catalog.

Never automatically run a tool whose mutation state is unguarded or unknown. Repository mutation must be explicit through the tool's declared apply/write/repair-style gate. Respect declared side effects, verification requirements and cost boundaries.

Do not weaken tests, integrity gates, certification checks or guardrails to make validation green. Do not infer that a file is deletable from reference counts alone. Structural deletion requires Graphify/consumer evidence plus source/runtime/test confirmation.

## Validation discipline

Use the narrowest canonical validation that proves the requested change first. Escalate to broader Doctor/full/certification paths only when the task or project contract requires it.

For tooling changes, validate at least the directly affected contract tests and the relevant catalog/audit checks. Before reporting a phase or major lot as certified, follow `PHASE_CERTIFICATION.md`; a green PR alone is not certification.

## Reporting

When an agent used repository tooling, report the selected canonical tool or capability, the important validation performed, and any verification that could not be completed. Do not claim Graphify, Doctor, FULL validation or certification was run unless evidence exists for the exact candidate SHA.
