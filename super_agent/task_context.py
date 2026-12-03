"""Run-scoped writable directories for artifact tasks."""
from __future__ import annotations

import contextvars
import json
import os
import re
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from . import config

_CURRENT_TASK_ROOT: contextvars.ContextVar[Path | None] = contextvars.ContextVar(
    "super_agent_task_root", default=None
)


def current_task_root() -> Path | None:
    return _CURRENT_TASK_ROOT.get()


def activate_task_root(task_root: Path):
    candidate = Path(task_root)
    if candidate.is_symlink():
        raise ValueError(f"Task root must not be a symlink: {candidate}")
    candidate = candidate.resolve()
    from .sandbox import workspace_root
    workspace = workspace_root()
    if (
        candidate.parent.name != ".super_agent_tasks"
        or candidate.parent.parent != workspace
        or not re.fullmatch(r"[0-9a-f]{32}", candidate.name)
    ):
        raise ValueError(f"Task root is outside the run-owned workspace: {candidate}")
    marker = candidate / ".super-agent-owned.json"
    if marker.is_symlink() or not marker.is_file():
        raise ValueError(f"Task root is not marked as run-owned: {candidate}")
    try:
        owner = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"Task ownership marker is invalid: {candidate}") from exc
    if not isinstance(owner, dict) or owner.get("run_id") != candidate.name:
        raise ValueError(f"Task ownership marker does not match: {candidate}")
    return _CURRENT_TASK_ROOT.set(candidate)


def reset_task_root(token) -> None:
    _CURRENT_TASK_ROOT.reset(token)


def deactivate_task_root() -> None:
    _CURRENT_TASK_ROOT.set(None)


def create_task_root(workspace: Path | None = None) -> tuple[str, Path]:
    root = Path(workspace or config.WORKSPACE).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    parent = root / ".super_agent_tasks"
    if parent.is_symlink():
        raise ValueError(f"Task workspace must not be a symlink: {parent}")
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if parent.resolve().parent != root:
        raise ValueError(f"Task workspace escaped the configured workspace: {parent}")

    run_id = uuid.uuid4().hex
    task_root = parent / run_id
    task_root.mkdir(mode=0o700)
    marker = task_root / ".super-agent-owned.json"
    try:
        marker.write_text(json.dumps({
            "run_id": run_id,
            "pid": os.getpid(),
            "created_at": time.time(),
        }), encoding="utf-8")
        os.chmod(marker, 0o600)
    except OSError as exc:
        from .cleanup import _remove_entry
        try:
            _remove_entry(task_root)
        except OSError as cleanup_exc:
            raise OSError(
                f"Task ownership marker creation failed ({exc}); partial task root cleanup failed ({cleanup_exc})."
            ) from exc
        raise
    return run_id, task_root


def cleanup_task_root(task_root: Path, workspace: Path | None = None) -> None:
    root = Path(workspace or config.WORKSPACE).expanduser().resolve()
    candidate = Path(task_root).expanduser()
    if candidate.is_symlink():
        raise ValueError(f"Refusing to clean a symlink task root: {candidate}")
    if not candidate.exists():
        return
    candidate = candidate.resolve()
    if candidate.parent.name != ".super_agent_tasks" or candidate.parent.parent != root:
        raise ValueError(f"Refusing to clean a path outside the task workspace: {candidate}")
    marker = candidate / ".super-agent-owned.json"
    if marker.is_symlink() or not marker.is_file():
        raise ValueError(f"Refusing to clean an unmarked task directory: {candidate}")
    record = json.loads(marker.read_text(encoding="utf-8"))
    if not isinstance(record, dict) or record.get("run_id") != candidate.name:
        raise ValueError(f"Task ownership marker does not match: {candidate}")
    from .cleanup import _remove_entry
    _remove_entry(candidate)


def cleanup_task_root_retry(
    task_root: Path,
    workspace: Path | None = None,
    *,
    attempts: int = 2,
) -> tuple[bool, str | None]:
    last_error = None
    for _ in range(max(1, attempts)):
        try:
            cleanup_task_root(task_root, workspace)
            if Path(task_root).exists():
                raise OSError(f"Task root still exists after cleanup: {task_root}")
            return True, None
        except (OSError, ValueError) as exc:
            last_error = str(exc)
    return False, last_error


@contextmanager
def task_scope(task_root: Path) -> Iterator[None]:
    token = activate_task_root(task_root)
    try:
        yield
    finally:
        _CURRENT_TASK_ROOT.reset(token)
