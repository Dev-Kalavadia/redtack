"""First-run checks, disposable demo and pasteable client configurations."""

import json
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path

from .store import Store, name, project

VERSION = "0.5.0"


def config(client, executable, db, scope, allow_proposals=False):
    """Emit configuration only. The parent process owns client settings."""
    command = str(executable)
    args = ["--db", str(db), "serve", "--scope", name(scope)]
    if allow_proposals:
        args.append("--allow-proposals")
    if not all(s.isprintable() for s in (command, *args)):
        raise ValueError("Use printable paths for the executable and database")
    if client == "claude":
        server = {"command": command, "args": args}
        return json.dumps({"mcpServers": {"redtack": server}}, indent=2, ensure_ascii=False)
    if client == "codex":
        # JSON-quoted printable strings are also valid TOML basic strings.
        return (
            "[mcp_servers.redtack]\n"
            f"command = {json.dumps(command, ensure_ascii=False)}\n"
            f"args = {json.dumps(args, ensure_ascii=False)}"
        )
    raise ValueError("Choose claude or codex")


def doctor(db):
    """Verify the native binary with synthetic data. Never open the user's database."""
    print(f"RedTack       {VERSION}")
    print(f"Python        {sys.version.split()[0]}")
    print(f"SQLite        {sqlite3.sqlite_version}")
    row = dict(
        scope="demo",
        key="installer",
        value="npm",
        revision=1,
        kind="fact",
        source="synthetic",
        expires=None,
    )
    try:
        ok = project([row, dict(row, value="pnpm", revision=2)]) == [2]
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        ok = False
    print("Blood engine  " + ("correction verified" if ok else "failed"))
    print("MCP           stdio server included")
    if db.is_symlink() or (db.exists() and not db.is_file()):
        raise ValueError("Choose a regular database file, without a symlink")
    if db.exists():
        if db.stat().st_mode & 0o077:
            raise ValueError("Database exists with broad permissions. Restrict it to mode 0600.")
        print("Database      present, owner-only permissions")
    else:
        print("Database      not created yet")
    if not ok:
        raise RuntimeError("Reinstall the package or run make in the source checkout.")
    print("\nRun redtack init in a project, or try redtack demo")


def _tool(executable, db, scope, tool, **arguments):
    # Exercise a new, independent stdio connection just as a second client would.
    # The installed launcher runs in isolated mode. Preserve that boundary in children.
    interpreter = [sys.executable, "-IB"] if sys.flags.isolated else [sys.executable]
    args = [*interpreter, str(executable), "--db", str(db), "serve", "--scope", scope]
    if tool == "propose":
        args.append("--allow-proposals")
    messages = [
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "redtack-demo", "version": VERSION},
            },
        },
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/call", "params": {"name": tool, "arguments": arguments}},
    ]
    data = "".join(json.dumps(dict(message, jsonrpc="2.0")) + "\n" for message in messages)
    reply = subprocess.run(args, input=data, text=True, capture_output=True, timeout=15)
    if not reply.returncode:
        try:
            response = json.loads(reply.stdout.splitlines()[-1])
            result = response["result"]
            if response["id"] == 2 and not result.get("isError"):
                return json.loads(result["content"][0]["text"])
        except (KeyError, ValueError, TypeError, IndexError):
            pass
    raise RuntimeError(f"Demo failed during MCP {tool}. Run redtack doctor.")


def demo(executable):
    """Verify proposal, approval, recall and scope separation in an isolated database."""
    main, legacy = "shop/main", "shop/legacy"
    print("RedTack  /  MCP demo\n", flush=True)
    with tempfile.TemporaryDirectory(prefix="redtack-") as root:
        db = Path(root) / "demo.sqlite3"
        store = Store(db)
        with closing(store.db):
            for scope in (main, legacy):
                store.remember(scope, "installer", "npm")
            proposal = _tool(
                executable,
                db,
                main,
                "propose",
                key="installer",
                value="pnpm",
                source="demo client A",
            )
            before = store.recall(main)
            if proposal["status"] != "pending" or len(before) != 1 or before[0]["value"] != "npm":
                raise RuntimeError("An unapproved suggestion changed the demo")
            print("Client A     Proposes pnpm for shop/main", flush=True)
            result = store.decide(main, proposal["id"], True)
            if result["status"] != "corrected":
                raise RuntimeError("The demo correction did not apply")
            print("Demo user    Approves the correction", flush=True)
            current = _tool(executable, db, main, "recall", query="installer")
            other = _tool(executable, db, legacy, "recall", query="installer")
            if (
                [r["value"] for r in current] != ["pnpm"]
                or [r["value"] for r in other] != ["npm"]
                or store.verify() != {main: 1, legacy: 1}
            ):
                raise RuntimeError("The demo did not preserve both project decisions")
            print(f"Client B     Reads {current[0]['value']} on shop/main\n")
            print(f"  {main:<14} {before[0]['value']} → {current[0]['value']}")
            print(f"  {legacy:<14} {other[0]['value']} unchanged")
    print("\nVerified both scopes. Temporary database removed.")
