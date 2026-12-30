"""Hook configuration tests use disposable homes and never invoke either AI client."""

import json
import os
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from memory import registration


class RegistrationTest(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.root = Path(home.name)
        env = patch.dict(os.environ, HOME=home.name, CODEX_HOME="", CLAUDE_CONFIG_DIR="")
        env.start()
        self.addCleanup(env.stop)
        self.clients = ["codex", "claude"]
        self.codex = self.root / ".codex" / "hooks.json"
        self.claude = self.root / ".claude" / "settings.json"
        self.exe = self.root / "François' $(touch oops) & $HOME redtack"

    def _seed(self, path, text):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.write_text(text, encoding="utf8")
        path.chmod(0o600)

    def test_register_round_trip_and_literal_command(self):
        self.exe.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
        self.exe.chmod(0o700)
        existing = {"type": "command", "command": "preexisting"}
        original = {
            "hooks": {
                "SessionStart": [{"matcher": "resume", "hooks": [existing]}],
                "Stop": [{"hooks": [existing]}],
            }
        }
        self._seed(self.codex, json.dumps(original))
        settings = {"permissions": {"deny": ["Bash(cat:*)"]}, **original}
        self._seed(self.claude, json.dumps(settings))
        self.assertEqual(
            registration.install(self.exe, self.clients),
            {"codex": "installed", "claude": "installed"},
        )
        for client, path in zip(self.clients, [self.codex, self.claude]):
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            data = json.loads(path.read_bytes())
            for event in ("SessionStart", "UserPromptSubmit"):
                handler = data["hooks"][event][-1]["hooks"][0]
                self.assertEqual(handler["type"], "command")
                self.assertEqual(handler["timeout"], 5)
                cmd = handler["command"]
                self.assertEqual(shlex.split(cmd), [str(self.exe), "hook", "--client", client])
                output = subprocess.check_output(["/bin/sh", "-c", cmd], cwd=self.root, text=True)
                self.assertEqual(output.splitlines(), ["hook", "--client", client])
                self.assertFalse((self.root / "oops").exists())
            inode = path.stat().st_ino
            self.assertEqual(registration.install(self.exe, [client]), {client: "unchanged"})
            self.assertEqual(path.stat().st_ino, inode)
        self.assertEqual(
            registration.uninstall(self.exe, self.clients),
            {"codex": "removed", "claude": "removed"},
        )
        self.assertEqual(json.loads(self.codex.read_bytes()), original)
        self.assertEqual(json.loads(self.claude.read_bytes()), settings)
        self.assertEqual(
            registration.uninstall(self.exe, self.clients),
            {"codex": "unchanged", "claude": "unchanged"},
        )

    def test_absent_clients_and_custom_paths(self):
        registration.uninstall(self.exe, self.clients)
        self.assertEqual(list(self.root.iterdir()), [])
        with patch.dict(
            os.environ,
            CODEX_HOME=str(self.root / "a"),
            CLAUDE_CONFIG_DIR=str(self.root / "b"),
        ):
            registration.install(self.exe, self.clients)
            self.assertTrue((self.root / "a/hooks.json").is_file())
            self.assertTrue((self.root / "b/settings.json").is_file())
            self.assertFalse(self.codex.exists())
            self.assertFalse(self.claude.exists())
            registration.uninstall(self.exe, ["codex"])
            self.assertEqual(json.loads((self.root / "a/hooks.json").read_bytes()), {"hooks": {}})
            self.assertIn("SessionStart", (self.root / "b/settings.json").read_text())

    def test_preserve_user_edits(self):
        registration.install(self.exe, ["claude"])
        data = json.loads(self.claude.read_bytes())
        other = {"type": "command", "command": "unrelated"}
        data["hooks"]["SessionStart"][0]["hooks"].append(other)
        data["hooks"]["UserPromptSubmit"][0]["hooks"][0]["timeout"] = 20
        self._seed(self.claude, json.dumps(data))
        registration.uninstall(self.exe, ["claude"])
        data["hooks"]["SessionStart"][0]["hooks"] = [other]
        self.assertEqual(json.loads(self.claude.read_bytes()), data)

    def test_reject_invalid_and_disabled_settings_before_writing(self):
        self._seed(self.codex, "{}")
        for text in (
            "null",
            '{"broken":',
            '{"hooks": false}',
            '{"hooks": {}, "hooks": {}}',
            '{"hooks":{"SessionStart":null}}',
            '{"hooks":{"UserPromptSubmit":[{}]}}',
            '{"disableAllHooks":true}',
            '{"value":NaN}',
        ):
            with self.subTest(text=text):
                self._seed(self.claude, text)
                with self.assertRaises(ValueError):
                    registration.install(self.exe, self.clients)
                self.assertEqual(self.claude.read_text(), text)
                self.assertEqual(self.codex.read_text(), "{}")

    def test_refuse_symlinks_hardlinks_or_insecure_permissions(self):
        target = self.root / "unrelated"
        self._seed(target, "{}")
        self.codex.parent.mkdir()
        self.codex.symlink_to(target)
        with self.assertRaises(ValueError):
            registration.install(self.exe, ["codex"])
        self.codex.unlink()
        os.link(target, self.codex)
        with self.assertRaises(ValueError):
            registration.install(self.exe, ["codex"])
        self.codex.unlink()
        self._seed(self.codex, "{}")
        self.codex.chmod(0o666)
        with self.assertRaises(ValueError):
            registration.install(self.exe, ["codex"])
        self.claude.parent.symlink_to(self.codex.parent)
        with self.assertRaises(OSError):
            registration.install(self.exe, ["claude"])
        self.assertEqual(target.read_text(), "{}")
        self.assertFalse((self.codex.parent / self.claude.name).exists())

    def test_invalid_inputs(self):
        for path in ("relative", "~/bin/redtack", "/bad\npath", "/bad\x00path", "/bin/"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                registration.install(path, self.clients)
        with patch.dict(os.environ, CODEX_HOME="relative"), self.assertRaises(ValueError):
            registration.install(self.exe, ["codex"])
        with self.assertRaises(ValueError):
            registration.install(self.exe, ["unknown"])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_concurrent_change_is_preserved_and_first_file_rolled_back(self):
        self._seed(self.codex, '{"description": "keep me"}')
        self._seed(self.claude, "{}")
        replace = registration._replace

        def edit(path, before, after):
            if path == self.claude:
                path.write_text('{"model":"changed"}')
            replace(path, before, after)

        with patch.object(registration, "_replace", edit), self.assertRaises(ValueError):
            registration.install(self.exe, self.clients)
        self.assertEqual(self.codex.read_text(), '{"description": "keep me"}')
        self.assertEqual(self.claude.read_text(), '{"model":"changed"}')
        self.assertEqual(list(self.claude.parent.iterdir()), [self.claude])
