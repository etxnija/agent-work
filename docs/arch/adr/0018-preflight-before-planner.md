# ADR-0018: Preflight before the planner

## Status

Accepted

## Context

The Worker runs in a git worktree that holds only HEAD's tracked files. An untracked `sensors/` means no sensors run and every task passes (false green); untracked or stale `.claude/settings.json` and hook mean the Worker runs without its allow/deny list and destructive-command guard; a `planner.md` without the `## Tasks` contract (pre-ADR-0008) burns `PLANNER_RETRY_LIMIT` Opus calls before failing.

## Decision

Add side-effect-free checks (read-only `git` queries) in `runner/preflight.py` and run them before the planner, only when the sandbox uses a committed tree (`SandboxRuntime.uses_committed_tree`). Refuse to start with one message listing every problem. The planner check covers only the `## Tasks` contract. Auto-sync or diffing agent files against the harness copies was rejected as too invasive.

## Consequences

- One `git status` subprocess (plus `git cat-file` per watched path) per run.
- Projects with uncommitted sensor or `.claude` edits must commit before `agent loop`.
- `agents/` and AGENTS.md are not checked: they are read from the main checkout, not the worktree.
- A stale planner is only detected structurally; other drift in agent files goes unnoticed.
