"""Scoped cleanup for transient sessions, run outputs, and Python bytecode caches."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from . import config

_SESSION_FILE = re.compile(r"^[0-9a-f]{8}(?:\.json|\.log\.jsonl)$")
PRESERVED_SESSION_FILES = (
    "knowledge.db",
    "benchmark_history.json",
    "benchmark_cross_domain_*.jsonl",
    "benchmark_cross-domain_*.jsonl",
    "project_memory.json",
    "strateji_skor.json",
    "reminders.db",
    "hardware_profile.json",
    "finetune.jsonl",
)


def _configured_dir(value: Path, root: Path) -> Path:
    path = Path(value).expanduser()
    target = path if path.is_absolute() else root / path
    resolved = target.resolve()
    if resolved.parent != root or target.is_symlink():
        raise ValueError(f"Cleanup path must be a non-symlink child of the project root: {target}")
    return resolved


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root)
        return True
    except ValueError:
        return False


def _cache_directories(root: Path) -> list[Path]:
    found: list[Path] = []
    for current, directories, _ in os.walk(root, topdown=True, followlinks=False):
        current_path = Path(current)
        directories[:] = sorted(
            name for name in directories
            if name != ".git" and not (current_path / name).is_symlink()
        )
        if current_path.name == "__pycache__":
            found.append(current_path)
            directories[:] = []
    return found


def _orphan_task_directories(root: Path) -> list[Path]:
    parent = root / ".super_agent_tasks"
    if parent.is_symlink() or not parent.is_dir():
        return []
    targets = []
    for candidate in sorted(parent.iterdir()):
        if candidate.is_symlink() or not candidate.is_dir() or not re.fullmatch(r"[0-9a-f]{32}", candidate.name):
            continue
        marker = candidate / ".super-agent-owned.json"
        if marker.is_symlink() or not marker.is_file():
            continue
        try:
            owner = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        pid = owner.get("pid") if isinstance(owner, dict) and owner.get("run_id") == candidate.name else None
        if not isinstance(pid, int) or pid <= 0:
            continue
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            targets.append(candidate)
        except PermissionError:
            continue
        else:
            continue
    return targets


def _remove_entry(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
        return
    if not path.is_dir():
        return
    for current, directories, files in os.walk(path, topdown=False, followlinks=False):
        current_path = Path(current)
        for name in files:
            (current_path / name).unlink()
        for name in directories:
            child = current_path / name
            if child.is_symlink():
                child.unlink()
            else:
                child.rmdir()
    path.rmdir()


def cleanup_transient_data(*, dry_run: bool = True, root: Path | None = None) -> dict:
    """Preview or remove transient data without touching learned datasets or reminders."""
    project_root = Path(root or config.PROJECT_ROOT).expanduser().resolve()
    sessions = _configured_dir(config.SESSIONS_DIR if root is None else Path("sessions"), project_root)
    runs = _configured_dir(config.RUNS_DIR if root is None else Path("runs"), project_root)

    session_targets = []
    if sessions.is_dir():
        for path in sorted(sessions.iterdir()):
            if path.is_symlink() or not path.is_file():
                continue
            if _SESSION_FILE.fullmatch(path.name) or path.name == "aktif_proje.json":
                session_targets.append(path)

    run_targets = []
    if runs.is_dir():
        run_targets = [
            path for path in sorted(runs.iterdir())
            if not path.is_symlink()
        ]

    cache_targets = [
        path for path in _cache_directories(project_root)
        if _inside(path, project_root)
        and not any(_inside(path, run_path.resolve()) for run_path in run_targets)
    ]
    task_workspace = (
        project_root
        if root is not None
        else Path(config.WORKSPACE).expanduser().resolve()
    )
    task_targets = _orphan_task_directories(task_workspace)
    targets = session_targets + run_targets + task_targets + cache_targets
    if not dry_run:
        for path in targets:
            _remove_entry(path)

    return {
        "dry_run": dry_run,
        "session_files": [str(path) for path in session_targets],
        "run_entries": [str(path) for path in run_targets],
        "orphan_task_dirs": [str(path) for path in task_targets],
        "pycache_dirs": [str(path) for path in cache_targets],
        "preserved_session_data": list(PRESERVED_SESSION_FILES),
        "removed": 0 if dry_run else len(targets),
    }
