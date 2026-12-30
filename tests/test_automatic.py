"""End-to-end tests with temporary client homes and no real service manager."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from memory import automatic, consolidate, service
from memory.store import Store

CLI = Path(__file__).resolve().parents[1] / "redtack"


class Automatic(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.home / "demo repo"
        self.root.mkdir()
        self.env = dict(os.environ, HOME=str(self.home), CODEX_HOME="", CLAUDE_CONFIG_DIR="")
        self.client = ("--client", "claude", "--client", "codex")
        self.db = self.home / ".local/share/redtack/memory.sqlite3"

    def cli(self, *args, where=None, ok=True):
        result = subprocess.run(
            [str(CLI), *args],
            env=self.env,
            cwd=where or self.root,
            capture_output=True,
            text=True,
            timeout=12,
        )
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result.stdout

    def event(self, client, prompt=None, cwd=None, **extra):
        path = self.home / (".codex/hooks.json" if client == "codex" else ".claude/settings.json")
        event = "SessionStart" if prompt is None else "UserPromptSubmit"
        (group,) = json.loads(path.read_text())["hooks"][event]
        cmd = group["hooks"][0]["command"]
        data = dict(hook_event_name=event, cwd=str(cwd or self.root), prompt=prompt, **extra)
        res = subprocess.run(
            ["/bin/sh", "-c", cmd],
            input=json.dumps(data),
            env=self.env,
            cwd=self.home,
            check=True,
            text=True,
            capture_output=True,
            timeout=10,
        )
        self.assertFalse(res.stderr)
        if res.stdout:
            reply = json.loads(res.stdout)["hookSpecificOutput"]
            self.assertEqual(reply["hookEventName"], event)
            return reply["additionalContext"]
        return ""

    def test_handoff_conflict_and_disable(self):
        for _ in range(2):
            self.cli("init", "--scope", "main", "--no-schedule", *self.client)
        self.assertIn("pnpm", self.event("claude", "We use pnpm for this project."))
        self.assertIn("pnpm", self.event("codex"))
        self.assertIn("pending", self.event("codex", "Use npm for this project."))
        self.assertNotIn('"npm"', self.event("claude"))
        self.assertEqual(json.loads(self.cli("pending"))[0]["current"], "pnpm")
        self.cli("approve", "1")
        self.assertIn('"npm"', self.event("claude"))
        report = json.loads(self.cli("status"))["automatic"]
        self.assertEqual(len(report["events"]), 4)
        self.cli("disable")
        self.assertTrue(self.db.is_file())
        self.assertIn('"npm"', self.cli("recall", "--scope", "main"))
        self.cli("recall", ok=False)

    def test_projects_and_untrusted_events(self):
        self.cli("init", "--no-schedule", *self.client)
        child = self.root / "src"
        child.mkdir()
        self.assertFalse(self.event("claude", "We use npm.", agent_id="child"))
        self.assertFalse(self.event("claude", "We use npm.", is_scheduled=True))
        self.assertFalse(self.event("codex", "We use npm.", cwd=self.home))
        self.assertFalse(self.event("codex", "We decided to keep the UI simple."))
        self.assertEqual(json.loads(self.cli("sources")), [])
        self.assertIn("pnpm", self.event("claude", "We use pnpm.", cwd=child))
        (child / ".git").mkdir()
        self.assertFalse(self.event("codex", cwd=child))
        self.cli("init", "--no-schedule", "--client", "claude", where=child)
        self.assertIn("bun", self.event("claude", "We use bun.", cwd=child))
        self.assertFalse(self.event("codex", cwd=child))
        self.assertIn("pnpm", self.event("codex"))
        self.cli("disable", where=child)
        self.assertFalse(self.event("codex", cwd=child))
        self.assertIn("pnpm", self.event("codex"))

    def test_automatic_reconciliation(self):
        self.cli("init", "--no-schedule", *self.client)
        self.event("claude", "We might use bun.")
        self.event("claude", "We might use npm.")
        self.cli("remember", "installer", "bun")
        report = json.loads(self.cli("consolidate", "--daily"))
        self.assertEqual(report["matched"], 1)
        self.assertEqual(json.loads(self.cli("pending"))[0]["value"], "npm")
        self.assertEqual(
            json.loads(self.cli("consolidate", "--daily"))["status"], "already completed"
        )

    def test_opt_in_prose_only_proposes(self):
        store = Store(self.db)
        self.addCleanup(store.db.close)
        text = "We decided to deploy the dashboard on Fly.io."
        for msg in [text, text, "I prefer private keys.", "I want a secret token", "hello"]:
            automatic._stage_prose(store, "project", msg, "claude")
        self.assertEqual(store.one("SELECT count(*) FROM evidence")[0], 1)
        with patch(
            "memory.ingest.extract",
            return_value=[dict(key="hosting", value="Fly.io", quote="Fly.io")],
        ):
            self.assertEqual(consolidate.run(store, self.db, "local")["proposed"], 1)
        self.assertEqual(store.recall("project"), [])

    def test_non_overwrite_and_timer_lifecycle(self):
        for platform in ("darwin", "linux"):
            with self.subTest(platform=platform), patch("memory.service.sys.platform", platform):
                self.check_timer()

    def check_timer(self):
        def fake_run(*args):
            if args[:2] == ("launchctl", "print"):
                raise subprocess.CalledProcessError(1, args)
            if args[0] != "systemctl":
                self.fail("unexpected manager command")

        with (
            patch.dict(os.environ, self.env),
            patch("memory.service._run", side_effect=fake_run),
            patch("memory.service._manager") as manager,
        ):
            at = "02:00"
            spec = service.enable(CLI, self.db, at, None)
            self.assertEqual(service.enable(CLI, self.db, at, spec), spec)
            with self.assertRaises(ValueError):
                service.enable(CLI, self.db, at, None)
            _, files = service._files(spec)
            for path in files:
                self.assertTrue(path.exists())
            service.disable(spec)
            for path in files:
                self.assertFalse(path.exists())
            manager.assert_called()

    def test_bad_schedule_rolls_back(self):
        self.cli("init", "--at", "bad", *self.client, ok=False)
        self.assertFalse(json.loads(self.cli("status"))["automatic"]["configured"])
        self.assertNotIn("redtack", (self.home / ".codex/hooks.json").read_text())
