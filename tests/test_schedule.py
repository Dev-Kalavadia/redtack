"""Validate emitted jobs in isolation. Never register or start a service."""

import plistlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from memory.schedule import render


class ScheduleTest(unittest.TestCase):
    executable = "/Users/Stuff & More/redtack"
    db = '/Users/François/100% "private"/$HOME\\backup.sqlite'

    def test_apple_calendar(self):
        name = "local.redtack.consolidate"
        files = render("launchd", self.executable, self.db, "00:07", "llama3.2:1b")
        self.assertEqual(list(files), [name + ".plist"])
        spec = plistlib.loads(files[name + ".plist"].encode())
        self.assertEqual(spec["Label"], name)
        self.assertEqual(spec["StartCalendarInterval"], {"Hour": 0, "Minute": 7})
        self.assertTrue(spec["RunAtLoad"])
        self.assertEqual(spec["Umask"], 0o077)
        self.assertEqual(
            spec["ProgramArguments"],
            [
                self.executable,
                "--db",
                self.db,
                "consolidate",
                "--daily",
                "--after",
                "00:07",
                "--model",
                "llama3.2:1b",
            ],
        )

    def test_systemd_arguments_and_catchup(self):
        files = render("systemd", self.executable, self.db, "23:59")
        self.assertEqual(set(files), {"redtack.timer", "redtack.service"})
        service = files["redtack.service"]
        self.assertIn(
            'ExecStart=:/usr/bin/env -- "/Users/Stuff & More/redtack" "--db" '
            r'"/Users/François/100%% \"private\"/$HOME\\backup.sqlite" '
            '"consolidate" "--daily" "--after" "23:59"\n',
            service,
        )
        self.assertIn("Type=oneshot", service)
        self.assertIn("UMask=0077", service)
        self.assertNotIn("--model", service)
        timer = files["redtack.timer"]
        self.assertIn("OnCalendar=*-*-* 23:59:00\n", timer)
        self.assertIn("OnStartupSec=1min", timer)
        self.assertIn("Persistent=true", timer)

    def test_bad_times(self):
        for at in ("2:00", "24:00", "12:60", "10:10\n", "00:00:00", "12:３0", None):
            with self.subTest(at=at), self.assertRaises(ValueError):
                render("launchd", self.executable, self.db, at)

    def test_paths_and_model_must_be_literal(self):
        for platform in ("launchd", "systemd"):
            for path in ("", "bin/run", "~/db", "/db/", "/bad\0", "/x\nExecStart=evil"):
                for idx in (1, 2):
                    args = [platform, self.executable, self.db, "02:00"]
                    args[idx] = path
                    with self.subTest(args=args), self.assertRaises(ValueError):
                        render(*args)
            for model in ("", "--flag", "x\narg", "a b", "llama:cloud", "x" * 512):
                with self.subTest(model=model), self.assertRaises(ValueError):
                    render(platform, self.executable, self.db, "00:00", model)
        with self.assertRaises(ValueError):
            render("cron", self.executable, self.db, "02:00")

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("plutil"), "macOS only")
    def test_plist_native_parser(self):
        data = render("launchd", self.executable, self.db, "02:00")
        with tempfile.TemporaryDirectory() as path:
            for name, contents in data.items():
                file = Path(path, name)
                file.write_text(contents, encoding="utf-8")
                subprocess.run(["plutil", "-lint", str(file)], check=True, capture_output=True)

    @unittest.skipUnless(shutil.which("systemd-analyze"), "requires systemd-analyze")
    def test_unit_native_parser(self):
        data = render("systemd", self.executable, self.db, "02:00", "llama3.2:1b")
        with tempfile.TemporaryDirectory() as path:
            command = ["systemd-analyze", "verify", "--man=no"]
            for name, contents in data.items():
                file = Path(path, name)
                file.write_text(contents, encoding="utf-8")
                command.append(str(file))
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
