"""Own only the daily timer installed by init. Never replace a manual job."""

import os
import subprocess
import sys
from pathlib import Path

from . import schedule


def _run(*args):
    return subprocess.run(args, capture_output=True, timeout=15, check=True)


def _manager(platform, folder, enable):
    if platform == "launchd":
        domain = f"gui/{os.getuid()}"
        label = "local.redtack.consolidate"
        target = f"{domain}/{label}"
        try:
            _run("launchctl", "print", target)
        except subprocess.CalledProcessError:
            if enable:
                _run("launchctl", "bootstrap", domain, str(folder / (label + ".plist")))
        else:
            if not enable:
                _run("launchctl", "bootout", target)
    elif enable:
        _run("systemctl", "--user", "daemon-reload")
        _run("systemctl", "--user", "enable", "--now", "redtack.timer")
    else:
        _run("systemctl", "--user", "disable", "--now", "redtack.timer")


def _files(spec):
    platform = spec["platform"]
    folder = Path.home() / (
        "Library/LaunchAgents" if platform == "launchd" else ".config/systemd/user"
    )
    files = schedule.render(platform, spec["executable"], spec["db"], spec["at"], spec.get("model"))
    return folder, {folder / k: v for k, v in files.items()}


def enable(executable, db, at, owned, model=None):
    spec = dict(
        platform="launchd" if sys.platform == "darwin" else "systemd",
        executable=str(executable),
        db=str(db),
        at=at,
        model=model,
    )
    folder, files = _files(spec)
    if owned and owned != spec:
        raise ValueError("One RedTack timer per account. Reuse its time, database and launcher.")
    folder.mkdir(mode=0o700, exist_ok=True, parents=True)
    if not owned and spec["platform"] == "launchd":
        try:
            _run("launchctl", "print", f"gui/{os.getuid()}/local.redtack.consolidate")
        except subprocess.CalledProcessError:
            pass
        else:
            raise ValueError("A manual RedTack service is already loaded. Use --no-schedule.")
    made = []
    try:
        for path, body in files.items():
            if path.is_symlink() or path.exists():
                if not owned or path.is_symlink() or not path.is_file() or path.read_text() != body:
                    raise ValueError(
                        "Existing schedule left intact. Inspect it or use --no-schedule."
                    )
            else:
                with path.open("x") as out:
                    made.append(path)
                    out.write(body)
        _manager(spec["platform"], folder, True)
    except Exception:
        for path in made:
            path.unlink(missing_ok=True)
        raise
    return spec


def disable(owned):
    folder, files = _files(owned)
    for path, body in files.items():
        if path.is_symlink() or (path.exists() and path.read_text() != body):
            raise ValueError("Schedule edited outside RedTack. Inspect before removing it.")
    _manager(owned["platform"], folder, False)
    for path in files:
        path.unlink(missing_ok=True)
    if owned["platform"] == "systemd":
        _run("systemctl", "--user", "daemon-reload")
