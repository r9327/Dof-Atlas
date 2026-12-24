# Dofus Atlas — AI entrypoint

Root `AGENTS.md` is the bootstrap; Doctor is the control plane, the agent
owns code. This detailed protocol is not a second unconditional startup read.
Subject docs: `README.md` § Documentation; read only the touched subject and
update that doc in the same PR.

## Required loop

Before resuming an open main-targeting PR, inspect exact HEAD/base/merge-base,
ahead/behind, mergeability and dependency changes via the
[branch drift preflight](docs/outils.md#dérive-dune-pr).
Reconcile merged dependencies, overlap or conflicts before dependent edits.
Unknown/stale ≠ PASS; never force-push or blanket ours/theirs.

```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan <paths> --base-ref HEAD --json --compact --startup
```

--startup groups context index/drift and the independent work card; --quality
if requested. --include-rules includes exact missing BEFORE_EDIT text;
--received-rules accepts explicit retained ranges only in the same active
context; absent/changed text is read again. No proof transferred. Omit
--compact for detail; remote PR drift remains separate. Use --structural for moves/deletion,
dependency/cycle/architecture work: § Graphify before edits.
Use agent explain for unclear routes; resolve REVIEW/BLOCKED, never guess.
On GitHub-only without Python, follow docs/outils.md and its
exact-SHA/freshness artifact procedure; source or old artifacts are not tool
execution.

Phase-sized change, major feature, migration or structural refactor: derive scope from
the repository, then generate a compact spec, never a second source of truth nor a user
questionnaire; trivial or small targeted changes need none:
`py -3.13 -m tools.work_spec --objective "..." --scope <scope> [--structural] --json`

### Specialist diagnostics

Other Draft tools/benchmarks use docs/outils.md
(/atlas tools, audit, ponytail, oss, bounded bench); no Windows/real DOFUS
or phase proof by implication.

## Graphify (structure and consumers)

Mandatory for non-trivial structural work: refactor, deletion, move, dependencies,
cycles, consumer discovery, architecture cleanup, blast radius, tool consolidation.
Optional for trivial edits that do not change structure. It complements source, tests
and contracts, and never replaces them.

1. Identify the exact candidate SHA and use a graph built from that same SHA.
2. Run `agent plan --structural`: it requires a current graph, never starts a scan.
3. Inspect relevant nodes, hubs, cycles, communities; find likely consumers and impact
   paths with `explain --view graph <paths>`.
4. Confirm important relationships, inferred edges above all, in current source, runtime
   consumers and tests before editing.
5. After a meaningful structural change, regenerate and compare the affected area.

Never justify deletion or decoupling from text search alone, nor from the graph alone:
reports do not certify the absence of dynamic or indirect consumers. A cleaner graph never
justifies a functional, performance or persistence regression.

Local checkout: refresh the graph locally. GitHub-only: use the `Graphify Code Map`
artifact of the exact SHA (Draft: `/atlas graphify [SHA]`). Neither: say so and stop before
a risky structural refactor. Absent, unverified, stale or invalid graph is never PASS.

`tools/agent.py` owns plans, Doctor diagnostics, `tools/graphify.py` the single pinned
command sequence, `tools.atlas_integrity` validation. Never run `graphify hook install`:
Atlas owns its Git hooks. Commands and limits: docs/outils.md § Graphify.

## Machine-readable tool execution contract

Every non-trivial agent consumes `ai_tool_workflow` in
`tools.atlas_doctor agent plan/check/validate --json`:

### Plan

- Read status, edit_contract, selected_checks, rule_receipt,
  ai_tool_workflow, oss_selection. Resolve REVIEW/BLOCKED and structural
  Graphify before editing.
### Check

`py -3.13 -X utf8 -m tools.atlas_doctor agent check <paths> --base-ref HEAD --run-tests --json`

- `--run-tests` opts into required targeted tests and approved local
  scoped read-only Ruff (Python)/zizmor offline (workflows) when present.
  Read execution and ai_tool_workflow.approved_oss_execution.tools.
  CLEAN/FINDINGS are actual scanner responses; NOT_RUN, NOT_AVAILABLE,
  TIMEOUT, ERROR are not PASS. Absent tools not installed.
  --run-oss is OSS-only; --no-oss skips third-party checks, not required tests.
  oss_selection is advice, not authorization for other executables.
### Validate

`py -3.13 -X utf8 -m tools.atlas_doctor agent validate <paths> --base-ref HEAD --json`

- Validate before proposing fusion, then apply both PR audits and exact-SHA
  certification contract.
### Specialists

- ai_tool_workflow.native_routes lists owners to consult;
  `native_routes_executed_by_selection=false` means recommendation ≠ execution.
  Inspect `tools.tool_catalog` and `tools/skills/dofus-atlas-tools/SKILL.md`:

  ```powershell
  py -3.13 -m tools.tool_catalog --preferred-only --safe-only --ready-only --json
  ```

  Catalog/native-route selection proves no invocation; record actual
  owner/scanner execution and status separately.
### Windows qualification

- tools/setup_doctor_oss.ps1 checks Ruff/zizmor
  without installation by default; -Install is separate, explicit developer
  opt-in; neither is a runtime dependency. docs/outils.md owns
  details. 34 catalog candidates ≠ 34 installed. Only approved adapters
  auto-run; keep #313 tool integration and #346 real-PC Windows evidence open.

## Required PR review

Apply the mandatory per-commit THEN integrated review, verdicts and proof
distinctions in `docs/AI_AGENT_RULES.md` § Mandatory PR logic audit.

## Agent and AI rule changes

Apply the bounded before/after rule audit in `docs/AI_AGENT_RULES.md`
§ Audit agent, AI and policy rules when they change. No extra certification gate.

## Machine contract

- Protocol atlas-doctor-agent/v1; exit 0 READY/PASS, 1 REVIEW (evidence or
  judgment missing), 2 BLOCKED/FAIL (no automatic continuation).
- edit_contract limits initial paths/protected areas; selected_checks is
  minimum validation, never permission to skip failure.
- guardians = UI, quest/guide, network, persistence, performance, release,
  security, simplicity review lenses; tests deduplicated into existing batch,
  not parallel gates.
- certification.full_certified remains false until independent exact-SHA
  Phase Certification proves FULL.

Read every Doctor-selected rule: SCOPED_EXACT complete BEFORE_EDIT ranges,
otherwise full documents; unlisted docs in full; deferred ranges before their
action or before editing behavior they govern (replan on expansion). Changes
to CI, validation selection or certification require full PHASE_CERTIFICATION.md
before editing, even in a context-only path. Reading does not change
edit authorization. AGENTS.md, docs/AI_AGENT_RULES.md,
DEVELOPMENT_GUARDRAILS.md and PHASE_CERTIFICATION.md remain authoritative.
