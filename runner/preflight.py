"""Preflight checks run before a Worker task starts.

The Worker runs in a git worktree built from HEAD, so it only sees what is
committed. Sensors and the `.claude` safety files that are untracked are
missing there, and ones with uncommitted edits run in their committed (older)
form. Either way the worktree silently runs different checks than the main
checkout shows. This module reports those files so the caller can warn or stop.
"""

import re
import subprocess
from pathlib import Path

from bootstrap.bootstrap import HARNESS_ROOT
from runner.drivers.claude import _AGENT_SEARCH_PATHS

SAFETY_FILES = (".claude/settings.json", ".claude/hooks/block-destructive.sh")
SENSORS_DIR = "sensors"


def _watched_paths(project_root: Path) -> list[str]:
    paths = [p for p in SAFETY_FILES if (project_root / p).is_file()]
    if (project_root / SENSORS_DIR).is_dir():
        paths.append(SENSORS_DIR)
    return paths


def _in_head(project_root: Path, path: str) -> bool:
    result = subprocess.run(
        ["git", "cat-file", "-e", f"HEAD:{path}"],
        cwd=project_root,
        capture_output=True,
        check=False,
    )
    return result.returncode == 0


def untracked_or_modified(project_root: Path) -> list[str]:
    """One problem string per sensor / safety file the worktree would miss or run stale.

    Files absent from HEAD (untracked, staged-new, or the new path of a staged
    rename) are reported as untracked; files whose committed version exists but
    differs (including staged-only edits) as uncommitted changes. Missing paths
    are skipped. Gitignored files are intentionally not reported, so this
    includes an ignored safety file or sensor script that the worktree would
    lack. Returned paths are relative to the git repository root, as `git
    status` reports them, which equals project_root when it is the repo root.
    """
    paths = _watched_paths(project_root)
    if not paths:
        return []
    result = subprocess.run(
        ["git", "status", "--porcelain", "-z", "--untracked-files=all", "--", *paths],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=True,
    )
    problems = []
    entries = result.stdout.split("\0")
    i = 0
    while i < len(entries):
        entry = entries[i]
        i += 1
        if len(entry) < 4:
            continue
        code, path = entry[:2], entry[3:]
        if code[0] in "RC":
            i += 1  # skip the rename/copy origin path
        if code == "??" or not _in_head(project_root, path):
            problems.append(f"{path}: untracked — the worktree will not have it")
        else:
            problems.append(
                f"{path}: uncommitted changes — the worktree runs the committed version"
            )
    return problems


def stale_planner(project_root: Path) -> list[str]:
    """Report a planner definition that predates the `## Tasks` plan format (ADR-0008).

    Resolves planner.md with the driver's search order (`_AGENT_SEARCH_PATHS`
    against project_root, first hit wins). Only the `## Tasks` heading is
    checked; customised planners are fine. A missing planner.md yields no
    problem — the driver reports that itself.
    """
    for base in _AGENT_SEARCH_PATHS:
        candidate = project_root / base / "planner.md"
        if candidate.exists():
            if re.search(r"^## Tasks", candidate.read_text(), re.MULTILINE):
                return []
            harness_copy = HARNESS_ROOT / "agents" / "planner.md"
            problem = (
                f"{candidate}: agent definitions are out of date (no '## Tasks' "
                f"section; pre-ADR-0008 plan format) — update from {harness_copy}"
            )
            return [problem]
    return []


def run_preflight(project_root: Path) -> list[str]:
    """All preflight problems for project_root, across every check."""
    return [*untracked_or_modified(project_root), *stale_planner(project_root)]
