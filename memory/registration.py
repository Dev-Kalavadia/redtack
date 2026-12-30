"""Merge RedTack's two command hooks into user settings. Never grant hook trust."""

import fcntl
import json
import os
import stat
import tempfile
from contextlib import ExitStack
from pathlib import Path

_CONFIG = {
    "codex": ("CODEX_HOME", ".codex", "hooks.json"),
    "claude": ("CLAUDE_CONFIG_DIR", ".claude", "settings.json"),
}
_EVENTS = ("SessionStart", "UserPromptSubmit")
_MAX_BYTES = 4 * 1024 * 1024


def _path(client):
    if client not in _CONFIG:
        raise ValueError("Choose codex or claude")
    env, default, filename = _CONFIG[client]
    root = Path(os.environ.get(env) or Path.home() / default)
    if not root.is_absolute():
        raise ValueError(f"Set {env} to an absolute directory")
    return root / filename


def _object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate settings keys")
    return obj


def _read(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_nlink != 1
        or info.st_mode & 0o022
        or not info.st_mode & 0o200
        or info.st_size > _MAX_BYTES
    ):
        raise ValueError(f"Expected a small, writable, user-owned settings file at {path}")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        return stream.read(_MAX_BYTES + 1)


def _merge(path, before, client, command, enable):
    try:
        doc = json.loads(
            (before if before is not None else b"{}").decode("utf-8"),
            object_pairs_hook=_object,
        )
    except (ValueError, RecursionError):
        raise ValueError(f"Invalid or ambiguous JSON in {path}") from None
    if not isinstance(doc, dict) or not isinstance(doc.get("hooks", {}), dict):
        raise ValueError(f"Expected a JSON object with optional hooks at {path}")
    if enable and client == "claude" and doc.get("disableAllHooks"):
        raise ValueError("Claude Code hooks are disabled in user settings")
    hooks = doc.setdefault("hooks", {})
    handler = {"type": "command", "command": command, "timeout": 5}
    changed = False
    for event in _EVENTS:
        groups = hooks.get(event, [])
        if not isinstance(groups, list) or any(
            not isinstance(group, dict)
            or not isinstance(group.get("hooks"), list)
            or any(not isinstance(item, dict) for item in group["hooks"])
            for group in groups
        ):
            raise ValueError(f"Invalid {event} hook list at {path}")
        if enable:
            if not any(
                item.get("command") == command for group in groups for item in group["hooks"]
            ):
                hooks[event] = [*groups, {"hooks": [handler]}]
                changed = True
        else:
            # Only remove our exact handler. Preserve other handlers, matchers
            # and user-edited definitions even if the executable is the same.
            kept = []
            for group in groups:
                if handler not in group["hooks"]:
                    kept.append(group)
                    continue
                changed = True
                others = [item for item in group["hooks"] if item != handler]
                if others:
                    kept.append({**group, "hooks": others})
            if kept:
                hooks[event] = kept
            elif groups:
                del hooks[event]
    if not changed:
        return before
    if not hooks and client == "claude":
        del doc["hooks"]
    try:
        result = (json.dumps(doc, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()
    except (ValueError, RecursionError):
        raise ValueError(f"Invalid settings in {path}") from None
    if len(result) > _MAX_BYTES:
        raise ValueError(f"Settings at {path} would exceed 4 MiB")
    return result


def _replace(path, before, after):
    # Check again immediately before replacing to avoid losing client edits.
    if after is None:  # rollback of a file we just created
        if _read(path) == before:
            path.unlink()
        return
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".redtack-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(after)
            stream.flush()
            os.fsync(stream.fileno())
        if _read(path) != before:
            raise ValueError(f"{path} changed during hook registration. Retry.")
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def _update(executable, clients, enable):
    executable = os.fspath(executable)
    if not executable.startswith("/") or executable.endswith("/") or not executable.isprintable():
        raise ValueError("Use an absolute printable executable path")
    # A stable symlink is intentional. Never resolve to a versioned runtime.
    quoted = "'" + executable.replace("'", "'\"'\"'") + "'"
    paths = {client: _path(client) for client in clients}
    report = dict.fromkeys(paths, "unchanged")
    changes = []
    with ExitStack() as stack:
        locked = set()
        for client, path in paths.items():
            if enable:
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            elif not path.parent.exists():
                continue
            if path.parent not in locked:
                fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                stack.callback(os.close, fd)
                info = os.fstat(fd)
                if info.st_uid != os.getuid() or info.st_mode & 0o022:
                    raise ValueError(f"Use a user-owned settings directory at {path.parent}")
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked.add(path.parent)
            before = _read(path)
            command = f"{quoted} hook --client {client}"
            after = _merge(path, before, client, command, enable)
            if after != before:
                changes.append((path, before, after))
                report[client] = "installed" if enable else "removed"
        # Preflight all clients before changing either one.
        written = []
        try:
            for path, before, after in changes:
                _replace(path, before, after)
                written.append((path, before, after))
        except (OSError, ValueError):
            for path, before, after in reversed(written):
                _replace(path, after, before)
            raise
    return report


def install(executable, clients):
    """Register both events. Project selection is enforced by the hook command."""
    return _update(executable, clients, True)


def uninstall(executable, clients):
    """Remove only the command definitions emitted by this installation."""
    return _update(executable, clients, False)
