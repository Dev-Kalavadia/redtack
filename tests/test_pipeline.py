"""Real Blood process, real SQLite and synthetic content only."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from memory import consolidate
from memory.store import Store

CLI = Path(__file__).resolve().parents[1] / "redtack"


class TestPipeline(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.path = self.root / "data.db"
        self.store = Store(self.path)
        self.addCleanup(self.store.db.close)
        self.events = [
            {"id": "a", "role": "user", "text": "installer = pnpm", "source": "Text"},
            {"id": "b", "role": "assistant", "text": "installer = yarn", "source": "Text"},
        ]

    def cli(self, *args, data=None):
        return subprocess.run(
            [str(CLI), "--db", str(self.path), *args],
            text=True,
            input=data,
            capture_output=True,
            timeout=20,
            check=True,
        ).stdout

    def test_takeback(self):
        s = self.store
        first = s.remember("demo", "town", "أبو ظبي")["revision"]
        self.assertEqual(s.remember("demo", "town", "أبو ظبي")["status"], "unchanged")
        s.remember("demo", "town", "Paris")
        s.remember("demo/next", "town", "Rome")
        s.restore("demo", first)
        self.assertEqual(s.recall("demo")[0]["value"], "أبو ظبي")
        self.assertEqual(s.recall("demo/next")[0]["value"], "Rome")
        self.assertEqual(len(s.explain("demo", "town")["history"]), 3)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_rollback(self):
        self.store.remember("demo", "day", "Friday")
        with patch("memory.store.ENGINE", self.root / "no-engine"):
            with self.assertRaises(RuntimeError):
                self.store.remember("demo", "day", "Monday")
        self.assertEqual(self.store.recall("demo")[0]["value"], "Friday")

    def test_corruption_blocks_recall(self):
        s = self.store
        s.remember("a", "k", "v1")
        s.remember("a", "k", "v2")
        s.db.execute("UPDATE live SET revision=1")
        with self.assertRaises(RuntimeError):
            s.recall("a")

    def test_expiry_does_not_revive(self):
        s = self.store
        s.remember("a", "k", "v1")
        s.remember("a", "k", "v2", expires="2099-01-01T00:00:00Z")
        with patch("memory.store.now", return_value="2100-01-01"):
            self.assertEqual(s.recall("a"), [])
            self.assertIsNone(s.explain("a", "k")["current"])

    def test_dedup_and_approval(self):
        s = self.store
        s.ingest_sources("demo", self.events)
        self.assertEqual(s.ingest_sources("demo", self.events)["added"], 0)
        receipt = consolidate.run(s, self.path, daily=True)
        self.assertEqual(receipt["proposed"], 1)
        self.assertEqual(consolidate.run(s, self.path, daily=True)["status"], "already completed")
        self.assertEqual(s.recall("demo"), [])
        s.decide("demo", s.pending("demo")[0]["id"], True)
        self.assertEqual(s.recall("demo")[0]["value"], "pnpm")
        s.forget("demo", "installer")
        self.assertEqual(s.ingest_sources("demo", self.events)["added"], 0)
        self.assertEqual(s.recall("demo"), [])
        self.assertEqual(s.explain("demo", "installer")["history"], [])

    def test_bad_quote_retries_without_skipping(self):
        s = self.store
        s.ingest_sources("demo", self.events)
        with patch(
            "memory.ingest.extract", return_value=[dict(key="k", value="v", quote="invented")]
        ), self.assertRaises(ValueError):
            consolidate.run(s, self.path, model="local", daily=True)
        self.assertEqual(s.pending("demo"), [])
        self.assertEqual(consolidate.run(s, self.path, daily=True)["proposed"], 1)

    def test_import_preview(self):
        sample = self.root / "sample.md"
        sample.write_text("device = phone\n")
        self.assertTrue(json.loads(self.cli("import", str(sample), "--scope", "a"))["preview"])
        self.assertEqual(self.store.one("SELECT count(*) FROM evidence")[0], 0)
        self.cli("import", str(sample), "--scope", "a", "--apply")
        self.cli("consolidate")
        self.assertEqual(self.store.pending("a")[0]["value"], "phone")

    def test_conflicting_proposals(self):
        s = self.store
        pid = s.propose("a", "k", "new", "agent")["id"]
        self.assertEqual(s.propose("a", "k", "new", "again")["status"], "duplicate")
        s.remember("a", "k", "approved")
        self.assertTrue(s.pending("a")[0]["stale"])
        with self.assertRaises(ValueError):
            s.decide("a", pid, True)
        s.decide("a", pid, False)
        self.assertFalse(s.pending("a"))

    def test_bounded(self):
        self.store.ingest_sources(
            "a", [dict(self.events[0], id=str(i), text=f"k{i} = value") for i in range(23)]
        )
        self.assertEqual(consolidate.run(self.store, self.path)["remaining"], 3)
        self.assertEqual(consolidate.run(self.store, self.path)["processed"], 3)

    def test_two_client_handoff(self):
        def request(scope, tool, args, allow=False):
            commands = [
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-11-25",
                        "capabilities": {},
                        "clientInfo": {"name": "test", "version": "1"},
                    },
                },
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": tool, "arguments": args},
                },
            ]
            response = self.cli(
                "serve",
                "--scope",
                scope,
                *(["--allow-proposals"] if allow else []),
                data="".join(json.dumps(r) + "\n" for r in commands),
            )
            return json.loads(json.loads(response.splitlines()[-1])["result"]["content"][0]["text"])

        self.cli("remember", "installer", "npm", "--scope", "demo")
        p = request("demo", "propose", dict(key="installer", value="pnpm", source="client A"), True)
        self.assertEqual(request("demo", "recall", {})[0]["value"], "npm")
        self.cli("approve", str(p["id"]), "--scope", "demo")
        self.assertEqual(request("demo", "recall", {})[0]["value"], "pnpm")
        self.assertEqual(request("other", "recall", {}), [])

    def test_scoped_wiki(self):
        s = self.store
        s.remember("a", "one", "See [[two]] [[hidden]]")
        s.remember("a", "two", "<script>")
        s.remember("b", "hidden", "private")
        wiki = self.root / "wiki"
        self.cli("wiki", "--scope", "a", "--output", str(wiki))
        self.assertEqual(json.loads((wiki / "graph.json").read_text()), {"one": ["two"], "two": []})
        self.assertIn("    <script>", (wiki / "memory-2.md").read_text())
        self.assertIn("Referenced by", (wiki / "memory-2.md").read_text())

    def test_credentials(self):
        with self.assertRaises(ValueError):
            self.store.remember("a", "password", "example")
        with self.assertRaises(ValueError):
            self.store.propose("a", "api_key", "example", "testing")

    def test_forget_matching_and_unprocessed_sources(self):
        for scope in ("unprocessed", "matched"):
            s = self.store
            s.remember(scope, "installer", "pnpm")
            s.ingest_sources(scope, self.events)
            if scope == "matched":
                consolidate.run(s, self.path)
            self.assertEqual(s.forget(scope, "installer")["linked_sources_removed"], 1)
            self.assertEqual(s.ingest_sources(scope, self.events)["added"], 0)
            self.assertEqual(s.one("SELECT count(*) FROM evidence WHERE scope=?", scope)[0], 0)

    def test_reject_import_that_would_block_queue(self):
        with self.assertRaises(ValueError):
            self.store.ingest_sources(
                "a", [self.events[0], dict(self.events[0], id="z", text="a = v\n" * 21)]
            )
        self.assertEqual(self.store.one("SELECT count(*) FROM evidence")[0], 0)

    def test_purge(self):
        self.store.ingest_sources("a", self.events)
        consolidate.run(self.store, self.path)
        self.store.purge("a", "a")
        self.assertEqual(self.store.pending("a"), [])
        self.assertEqual(self.store.ingest_sources("a", self.events)["added"], 0)

    def test_approval_keeps_expiration(self):
        s = self.store
        s.remember("a", "day", "thu", kind="temporary", expires="2099-02-01T00:00:00Z")
        s.decide("a", s.propose("a", "day", "fri", "client")["id"], True)
        item = s.recall("a")[0]
        self.assertEqual(item["kind"], "temporary")
        self.assertTrue(item["expires"].startswith("2099-02-01"))

    def test_damaged_scope_fails_closed(self):
        s = self.store
        s.remember("b", "k", "private")
        s.db.execute("INSERT INTO live VALUES('a','k',1)")
        with self.assertRaises(RuntimeError):
            s.recall("a")
