import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import tomllib
except ImportError:  # Python 3.9 and 3.10
    tomllib = None

CLI = Path(__file__).resolve().parents[1] / "redtack"


class OnboardingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.cli = self.home / "stable link"
        self.cli.symlink_to(CLI)
        self.db = self.home / 'private "store" 🎞.sqlite'

    def run_cli(self, *args, check=True):
        return subprocess.run(
            [sys.executable, str(self.cli), *args],
            check=check,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
            cwd=self.home,
            env={
                **os.environ,
                "HOME": str(self.home),
                "TMPDIR": str(self.home),
                "PYTHONDONTWRITEBYTECODE": "1",
            },
        )

    def test_demo_handoff_leaves_no_data(self):
        self.db.write_bytes(b"do not open")
        result = self.run_cli("--db", self.db, "demo")
        self.assertIn("Client B     Reads pnpm", result.stdout)
        self.assertRegex(result.stdout, r"shop/main\s+npm → pnpm")
        self.assertRegex(result.stdout, r"shop/legacy\s+npm unchanged")
        self.assertFalse(result.stderr)
        self.assertEqual(self.db.read_bytes(), b"do not open")
        self.assertEqual(set(self.home.iterdir()), {self.cli, self.db})

    def test_doctor_reads_metadata_only(self):
        fresh = self.run_cli("doctor")
        self.assertIn("correction verified", fresh.stdout)
        self.assertIn("not created yet", fresh.stdout)
        self.assertEqual(set(self.home.iterdir()), {self.cli})
        self.db.write_text("never disclose me")
        self.db.chmod(0o600)
        existing = self.run_cli("--db", self.db, "doctor")
        self.assertIn("present", existing.stdout)
        self.assertNotIn(str(self.home), existing.stdout)
        self.assertNotIn("never disclose me", existing.stdout)
        self.assertEqual(self.db.read_text(), "never disclose me")

    def test_doctor_reports_bad_permissions(self):
        self.db.touch()
        self.db.chmod(0o644)
        result = self.run_cli("--db", self.db, "doctor", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("0600", result.stderr)
        self.assertEqual(self.db.stat().st_mode & 0o777, 0o644)

    def test_claude_configuration_keeps_stable_path_and_starts_server(self):
        cfg = self.run_cli("--db", self.db, "config", "--client", "claude", "--scope", "shop/main")
        server = json.loads(cfg.stdout)["mcpServers"]["redtack"]
        self.assertEqual(server["command"], str(self.cli))
        self.assertEqual(server["args"], ["--db", str(self.db), "serve", "--scope", "shop/main"])
        self.assertFalse(self.db.exists())
        self.run_cli(*server["args"], check=True)

    def test_codex_configuration_handles_printable_paths(self):
        cfg = self.run_cli(
            "--db",
            self.db,
            "config",
            "--client",
            "codex",
            "--scope",
            "shop/main",
            "--allow-proposals",
        )
        header, command, args = cfg.stdout.splitlines()
        self.assertEqual(header, "[mcp_servers.redtack]")
        self.assertEqual(json.loads(command.split(" = ")[1]), str(self.cli))
        self.assertEqual(
            json.loads(args.split(" = ")[1]),
            ["--db", str(self.db), "serve", "--scope", "shop/main", "--allow-proposals"],
        )
        if tomllib:
            doc = tomllib.loads(cfg.stdout)
            self.assertEqual(doc["mcp_servers"]["redtack"]["command"], str(self.cli))
        self.assertEqual(set(self.home.iterdir()), {self.cli})

    def test_config_refuses_invalid_scope(self):
        result = self.run_cli("config", "--client", "claude", "--scope", "x\nnext", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(result.stdout)

    def test_default_db_prefers_redtack_but_keeps_legacy_on_upgrade(self):
        def configured_db():
            cfg = self.run_cli("config", "--scope", "demo", "--client", "claude")
            return json.loads(cfg.stdout)["mcpServers"]["redtack"]["args"][1]

        root = self.home / ".local" / "share"
        current = root / "redtack" / "memory.sqlite3"
        legacy = root / "blood-memory" / "memory.sqlite3"
        self.assertEqual(configured_db(), str(current))
        legacy.parent.mkdir(parents=True)
        legacy.touch()
        self.assertEqual(configured_db(), str(legacy))
        previous = root / "recairn" / "memory.sqlite3"
        previous.parent.mkdir(parents=True)
        previous.touch()
        self.assertEqual(configured_db(), str(previous))
        current.parent.mkdir(parents=True)
        current.touch()
        self.assertEqual(configured_db(), str(current))

    def test_version_and_quick_start(self):
        self.assertEqual(self.run_cli("--version").stdout.strip(), "0.4.0")
        self.assertIn("redtack demo", self.run_cli("--help").stdout)
