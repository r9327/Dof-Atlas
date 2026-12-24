---
name: codebase-navigation
description: Locate canonical Dofus Atlas owners, consumers and scoped tests before unfamiliar or cross-module changes.
---

# codebase navigation

Use for unfamiliar code, uncertain ownership or cross-module tasks. Skip the extra routing work for a trivial known-file edit.

1. Start with root `AGENTS.md`; `README.md` lists one short doc per subject; read only the touched one.
2. Identify affected paths, inspect real HEAD/worktree, and check remote PR drift when applicable.
3. For non-trivial edits use `py -3.13 -m tools.atlas_doctor agent plan <paths> --base-ref HEAD --json --compact --startup`; grouped context/work card, exact selected rules (including AI_ENTRYPOINT.md and nested AGENTS), edit contract, checks and guardians.
4. Use `tools.ai_context route` only if extra navigation is needed; do not repeat grouped status. Resolve REVIEW/BLOCKED before editing.
5. Find the canonical implementation and its consumers. For structural impact, follow `AI_ENTRYPOINT.md` § Graphify and require an exact-candidate-SHA graph.
6. Summarize real ownership, dependency paths, existing tests and unknowns without inventing a second context index or claiming unavailable checks.
