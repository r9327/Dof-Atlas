# Tooling-local agent guidance

Root `AGENTS.md`, `DEVELOPMENT_GUARDRAILS.md` and certification rules apply.

- Audits/gates/baselines detect regressions: never weaken for green.
- Deterministic, inspectable scripts, explicit nonzero failure exit codes.
- FAST/local checks cheap; expensive validation uses existing FULL/certification paths.
- Integrity, certification, mutation, coverage, performance and hooks changes require targeted tests.
- Generated metadata reproducible from repo, never second manual truth.

Ponytail: `tools/ponytail_policy.json` is the shared decision profile;
`tools.atlas_doctor_lib.ponytail.evaluate_ponytail()` reusable API,
`py -3.13 -m tools.atlas_doctor ponytail --json` canonical CLI.
Findings advisory only; no weakened guardrails or deletion without
consumer/runtime proof.

AI-facing tools (new/modernized):

- Callable Python modules and `py -3.13 -m tools.<name>` preferred over launch-only scripts unless platform shell behavior required.
- Stable `--json` with explicit `schema_version`.
- Diagnostic/discovery read-only by default; mutation needs explicit apply/write/repair opt-in visible in help/output.
- Anchor paths to repo/tool location, not cwd; no `sys.path` hacks.
- Thin CLI, reusable functions; compose engines, not duplicate scripts.
- One canonical implementation per contract; temporary version wrappers/shims never default entry.
- Structured deterministic failures where practical, useful human summaries.
- Expose cost/mode boundary for expensive commands; broad FAST/FULL/DEEP via canonical orchestrators.
- Recurring executable tool needs targeted contract tests before preferred entrypoint.
- `tools.tool_audit` and `tools.tool_catalog`: read-only derived views for consolidation/readiness, never sole proof of dead code/deletion safety.

`tools/skills/dofus-atlas-tools/SKILL.md` is the routing playbook, not authority:
`tools.tool_catalog` and each `TOOL_SPEC` are canonical. Keep volatile CLI
details there and query the catalog rather than duplicate. Keep skill wired
into ROAD IA `quality_ci` and its targeted contract test.
