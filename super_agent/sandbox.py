"""Fail-closed command sandbox built on bubblewrap."""
from __future__ import annotations

import os
import json
import re
import shutil
from pathlib import Path

from . import config


_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
_ISOLATED_ROOTS = (Path("/home"), Path("/root"), Path("/tmp"))
_RUNTIME_BINDS = (Path("/usr"), Path("/bin"), Path("/sbin"), Path("/lib"), Path("/lib64"))
_SECRET_FILE_NAMES = {
    ".env", ".netrc", ".npmrc", ".pypirc", ".git-credentials", "credentials",
    "credentials.json", "secrets", "secrets.json", "secrets.yaml", "secrets.yml",
    "id_rsa", "id_ed25519", "id_ecdsa",
}
_SECRET_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".token")
_SECRET_DIR_NAMES = {".ssh", ".aws", ".gnupg", ".azure", ".kube", ".mozilla"}
_SKIP_SECRET_SCAN_DIRS = {
    ".git", ".venv", "venv", "node_modules", "vendor", "target", "dist", "build",
    "__pycache__", ".pytest_cache", ".mypy_cache", ".tox", "sessions", "runs",
}


def workspace_root() -> Path:
    return Path(os.getenv("SUPER_AGENT_WORKSPACE", str(config.PROJECT_ROOT))).expanduser().resolve()


def command_environment(cwd: Path) -> dict[str, str]:
    env = {
        "PATH": _PATH,
        "HOME": "/tmp/super-agent-home",
        "TMPDIR": "/tmp",
        "TERM": "dumb",
        "LANG": os.getenv("LANG", "C.UTF-8"),
        "LC_ALL": os.getenv("LC_ALL", "C.UTF-8"),
        "PYTHONUNBUFFERED": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "DEBIAN_FRONTEND": "noninteractive",
        "PAGER": "cat",
    }
    venv_bin = cwd / ".venv" / "bin"
    if venv_bin.is_dir():
        env["PATH"] = str(venv_bin) + os.pathsep + env["PATH"]
        env["VIRTUAL_ENV"] = str(cwd / ".venv")
    return env


def _workspace_secret_paths(workspace: Path) -> tuple[list[Path], list[Path]]:
    files: list[Path] = []
    directories: list[Path] = []
    visited = 0
    for current, dirnames, filenames in os.walk(workspace, topdown=True, followlinks=False):
        current_path = Path(current)
        kept_dirs = []
        for dirname in dirnames:
            path = current_path / dirname
            if dirname.lower() in _SECRET_DIR_NAMES:
                directories.append(path)
            elif dirname not in _SKIP_SECRET_SCAN_DIRS and not path.is_symlink():
                kept_dirs.append(dirname)
        dirnames[:] = kept_dirs

        for filename in filenames:
            visited += 1
            if visited > 100_000:
                raise RuntimeError("Workspace secret scan exceeded 100000 files; command execution is disabled.")
            path = current_path / filename
            lowered = filename.lower()
            if (
                lowered in _SECRET_FILE_NAMES
                or lowered.startswith(".env.")
                or lowered.endswith(_SECRET_SUFFIXES)
            ):
                files.append(path)
    return files, directories


def sandbox_command(
    command: list[str],
    cwd: Path,
    *,
    writable_root: Path | None = None,
) -> tuple[list[str], dict[str, str]]:
    bwrap = shutil.which("bwrap")
    if not bwrap:
        raise RuntimeError("bubblewrap is required; command execution is disabled without the sandbox")

    workspace = workspace_root()
    cwd = cwd.resolve()
    try:
        cwd.relative_to(workspace)
    except ValueError as exc:
        raise PermissionError(f"Command cwd must be inside the workspace: {cwd}") from exc
    if (
        workspace == Path("/")
        or workspace in _ISOLATED_ROOTS
        or any(root == workspace or root in workspace.parents for root in _RUNTIME_BINDS)
    ):
        raise PermissionError(f"Unsafe workspace root: {workspace}")

    task_root = None
    if writable_root is not None:
        raw_task_root = Path(writable_root)
        if raw_task_root.is_symlink():
            raise PermissionError("Scoped task directory must not be a symlink.")
        task_root = raw_task_root.resolve()
        try:
            task_root.relative_to(workspace)
            cwd.relative_to(task_root)
        except ValueError as exc:
            raise PermissionError("Scoped command cwd and writable root must remain inside the task workspace.") from exc
        marker = task_root / ".super-agent-owned.json"
        try:
            owner = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            owner = None
        if (
            task_root == workspace
            or task_root.parent.name != ".super_agent_tasks"
            or task_root.parent.parent != workspace
            or marker.is_symlink()
            or not marker.is_file()
            or not re.fullmatch(r"[0-9a-f]{32}", task_root.name)
            or not isinstance(owner, dict)
            or owner.get("run_id") != task_root.name
        ):
            raise PermissionError("Scoped command requires a marked, run-owned task directory.")

    args = [
        bwrap,
        "--die-with-parent",
        "--unshare-all",
        "--tmpfs", "/",
    ]
    runtime_dirs = {
        Path("/etc"), Path("/home"), Path("/root"), Path("/run"), Path("/tmp"),
        Path("/var"), Path("/dev"), Path("/proc"), *_RUNTIME_BINDS,
    }
    for path in sorted(runtime_dirs, key=lambda p: (len(p.parts), str(p))):
        args.extend(["--dir", str(path)])
    for path in _RUNTIME_BINDS:
        if path.exists():
            args.extend(["--ro-bind", str(path), str(path)])
    args.extend([
        "--tmpfs", "/etc",
        "--tmpfs", "/home",
        "--tmpfs", "/root",
        "--tmpfs", "/run",
        "--tmpfs", "/tmp",
        "--tmpfs", "/var",
        "--dev", "/dev",
        "--proc", "/proc",
    ])
    mount_roots = {
        Path("/etc"), Path("/home"), Path("/root"), Path("/run"), Path("/tmp"),
        Path("/var"), Path("/dev"), Path("/proc"), *_RUNTIME_BINDS,
    }
    for path in sorted({workspace, cwd}, key=lambda p: (len(p.parts), str(p))):
        for parent in reversed(path.parents):
            if parent == Path("/") or parent in mount_roots:
                continue
            args.extend(["--dir", str(parent)])
        if path not in mount_roots:
            args.extend(["--dir", str(path)])

    args.extend(["--dir", "/tmp/super-agent-home"])
    if task_root:
        args.extend(["--ro-bind", str(workspace), str(workspace)])
        args.extend(["--bind", str(task_root), str(task_root)])
    else:
        args.extend(["--bind", str(workspace), str(workspace)])
    for name in (".git", "sessions", "runs", "eklentiler", "plugins", "super_agent"):
        protected = workspace / name
        if protected.exists():
            args.extend(["--ro-bind", str(protected), str(protected)])
    secret_files, secret_dirs = _workspace_secret_paths(workspace)
    for path in secret_dirs:
        args.extend(["--tmpfs", str(path)])
    for path in secret_files:
        args.extend(["--ro-bind", "/dev/null", str(path)])
    args.extend(["--chdir", str(cwd)])
    for key, value in command_environment(cwd).items():
        args.extend(["--setenv", key, value])
    args.extend(["--", *command])
    return args, command_environment(cwd)


def apply_resource_limits() -> None:
    try:
        import resource
    except ImportError:
        return
    limits = (
        (resource.RLIMIT_CPU, (120, 120)),
        (resource.RLIMIT_FSIZE, (128 * 1024 * 1024, 128 * 1024 * 1024)),
        (resource.RLIMIT_NOFILE, (128, 128)),
        (resource.RLIMIT_CORE, (0, 0)),
    )
    for limit, value in limits:
        resource.setrlimit(limit, value)
    if hasattr(resource, "RLIMIT_AS"):
        resource.setrlimit(resource.RLIMIT_AS, (2 * 1024**3, 2 * 1024**3))
    if hasattr(resource, "RLIMIT_NPROC"):
        resource.setrlimit(resource.RLIMIT_NPROC, (2048, 2048))
