"""Tests for runner/preflight.py."""

import subprocess

import pytest

from bootstrap.bootstrap import HARNESS_ROOT
from runner.preflight import run_preflight, stale_planner, untracked_or_modified


def _git(root, *args):
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=root,
        check=True,
        capture_output=True,
    )


def _write(root, rel, text="x\n"):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _commit_all(root):
    _git(root, "add", "-A")
    _git(root, "commit", "-m", "init")


def _clean(root):
    _write(root, "sensors/lint.sh")


def _untracked_sensor(root):
    _write(root, "sensors/new.sh")


def _modified_sensor(root):
    _write(root, "sensors/lint.sh", "changed\n")


def _staged_sensor(root):
    _write(root, "sensors/lint.sh", "changed\n")
    _git(root, "add", "sensors/lint.sh")


def _staged_new_sensor(root):
    _write(root, "sensors/new.sh")
    _git(root, "add", "sensors/new.sh")


def _untracked_settings(root):
    _write(root, ".claude/settings.json")


def _untracked_hook(root):
    _write(root, ".claude/hooks/block-destructive.sh")


def _ignored_file(root):
    _write(root, "sensors/__pycache__/x.pyc")


UNTRACKED = "untracked"
UNCOMMITTED = "uncommitted changes"

# (case id, setup before the commit, setup after the commit, expected [(path, wording)])
CASES = [
    ("clean-tracked", _clean, lambda r: None, []),
    ("untracked-sensor", _clean, _untracked_sensor, [("sensors/new.sh", UNTRACKED)]),
    ("modified-sensor", _clean, _modified_sensor, [("sensors/lint.sh", UNCOMMITTED)]),
    ("staged-only", _clean, _staged_sensor, [("sensors/lint.sh", UNCOMMITTED)]),
    ("staged-new", _clean, _staged_new_sensor, [("sensors/new.sh", UNTRACKED)]),
    (
        "untracked-settings",
        _clean,
        _untracked_settings,
        [(".claude/settings.json", UNTRACKED)],
    ),
    (
        "untracked-hook",
        _clean,
        _untracked_hook,
        [(".claude/hooks/block-destructive.sh", UNTRACKED)],
    ),
    ("gitignored-ignored", _clean, _ignored_file, []),
    ("nothing-present", lambda r: _write(r, "README.md"), lambda r: None, []),
]


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [c[1:] for c in CASES],
    ids=[c[0] for c in CASES],
)
def test_untracked_or_modified(tmp_path, before, after, expected):
    _git(tmp_path, "init", "-q")
    _write(tmp_path, ".gitignore", "__pycache__/\n")
    before(tmp_path)
    _commit_all(tmp_path)
    after(tmp_path)
    problems = untracked_or_modified(tmp_path)
    assert len(problems) == len(expected)
    for problem, (path, wording) in zip(problems, expected, strict=True):
        assert problem.startswith(f"{path}:")
        assert wording in problem


def test_renamed_staged_file_reports_new_path_once(tmp_path):
    _git(tmp_path, "init", "-q")
    _write(tmp_path, "sensors/old.sh", "same content here\n")
    _commit_all(tmp_path)
    _git(tmp_path, "mv", "sensors/old.sh", "sensors/new.sh")
    problems = untracked_or_modified(tmp_path)
    assert [p.split(":")[0] for p in problems] == ["sensors/new.sh"]
    assert UNTRACKED in problems[0]
    assert UNCOMMITTED not in problems[0]


CURRENT_PLANNER = "# Planner\n\nWrite plan.md.\n\n## Tasks\n\n1. **Title** — desc\n"
STALE_PLANNER = "# Planner\n\nWrite plan.md.\n\n## Steps\n\n1. do it\n"

# (case id, {relative path: content}, expected problem path or None)
PLANNER_CASES = [
    ("current-in-agents", {"agents/planner.md": CURRENT_PLANNER}, None),
    ("stale-in-agents", {"agents/planner.md": STALE_PLANNER}, "agents/planner.md"),
    (
        "stale-in-claude-agents-only",
        {".claude/agents/planner.md": STALE_PLANNER},
        ".claude/agents/planner.md",
    ),
    (
        "current-shadows-stale",
        {
            "agents/planner.md": CURRENT_PLANNER,
            ".claude/agents/planner.md": STALE_PLANNER,
        },
        None,
    ),
    ("no-planner", {"README.md": "x\n"}, None),
    (
        "customized-keeps-tasks",
        {"agents/planner.md": "# My own planner\n\nExtra rules.\n\n## Tasks\n"},
        None,
    ),
]


@pytest.mark.parametrize(
    ("files", "expected"),
    [c[1:] for c in PLANNER_CASES],
    ids=[c[0] for c in PLANNER_CASES],
)
def test_stale_planner(tmp_path, files, expected):
    for rel, text in files.items():
        _write(tmp_path, rel, text)
    problems = stale_planner(tmp_path)
    if expected is None:
        assert problems == []
        return
    assert len(problems) == 1
    assert expected in problems[0]
    assert "out of date" in problems[0]
    assert "ADR-0008" in problems[0]
    assert str(HARNESS_ROOT / "agents" / "planner.md") in problems[0]


def test_run_preflight_combines_checks(tmp_path):
    _git(tmp_path, "init", "-q")
    _write(tmp_path, "sensors/lint.sh")
    _commit_all(tmp_path)
    _write(tmp_path, "sensors/new.sh")
    _write(tmp_path, "agents/planner.md", STALE_PLANNER)
    problems = run_preflight(tmp_path)
    assert len(problems) == 2
    assert problems[0].startswith("sensors/new.sh:")
    assert "out of date" in problems[1]
