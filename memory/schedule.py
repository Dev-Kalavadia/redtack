"""Render per-user jobs without touching the service manager or the filesystem."""

import plistlib
import re
from typing import Dict, Optional


def _path(value: str) -> str:
    if not isinstance(value, str) or not value.startswith("/") or value.endswith("/"):
        raise ValueError("Provide absolute paths to the executable and database files")
    if not value.isprintable():
        raise ValueError("Schedule paths must not contain control characters")
    return value


def _argument(value: str) -> str:
    # systemd processes C escapes and % specifiers even inside quoted words.
    # ExecStart's ':' prefix disables its separate environment expansion pass.
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'


def render(
    platform: str, executable: str, db: str, at: str, model: Optional[str] = None
) -> Dict[str, str]:
    """Return config file names and contents. Times follow the machine's local clock."""
    if not isinstance(at, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", at):
        raise ValueError("Use a local time in HH:MM format, from 00:00 to 23:59")
    args = [_path(executable), "--db", _path(db), "consolidate", "--daily", "--after", at]
    if model is not None:
        from .ingest import valid_model

        if not isinstance(model, str) or not valid_model(model):
            raise ValueError("Invalid local model name")
        args.extend(["--model", model])

    if platform == "launchd":
        hour, minute = map(int, at.split(":"))
        job = {
            "Label": "local.redtack.consolidate",
            "ProgramArguments": args,
            "RunAtLoad": True,
            "StartCalendarInterval": {"Hour": hour, "Minute": minute},
            "ProcessType": "Background",
            "Umask": 0o077,
        }
        return {job["Label"] + ".plist": plistlib.dumps(job).decode("utf-8")}

    if platform == "systemd":
        # Keep the service executable fixed. Even unusual file names are
        # literal arguments to env, which directly execs the absolute path.
        command = " ".join(_argument(arg) for arg in args)
        service = f"""[Unit]
Description=Consolidate RedTack

[Service]
Type=oneshot
ExecStart=:/usr/bin/env -- {command}
UMask=0077
NoNewPrivileges=yes
StandardOutput=null
StandardError=null
TimeoutStartSec=30min
"""
        timer = f"""[Unit]
Description=Check RedTack at login and consolidate daily

[Timer]
OnStartupSec=1min
OnCalendar=*-*-* {at}:00
Persistent=true
AccuracySec=1s

[Install]
WantedBy=timers.target
"""
        return {"redtack.service": service, "redtack.timer": timer}

    raise ValueError("Choose launchd or systemd")
