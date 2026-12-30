"""Exercise the stdio transport, not just individual tool functions."""

import io
import json
import unittest
from unittest.mock import Mock

from memory import mcp


def request(method, params=None, rid=1):
    message = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if rid is not None:
        message["id"] = rid
    return (json.dumps(message) + "\n").encode()


def call(name, args=None, rid=2):
    return request("tools/call", {"name": name, "arguments": args or {}}, rid)


INIT = request(
    "initialize",
    {
        "protocolVersion": "2025-11-25",
        "clientInfo": {"name": "test", "version": "1"},
        "capabilities": {},
    },
)
READY = request("notifications/initialized", rid=None)
META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientCapabilities": {},
}
PROPOSAL = {"key": "installer", "value": "pnpm", "source": "conversation"}


class MCPTests(unittest.TestCase):
    def setUp(self):
        self.store = Mock()
        self.store.recall.return_value = [{"key": "installer", "value": "pnpm"}]
        self.store.explain.return_value = {"scope": "shop/main", "history": []}
        self.store.propose.return_value = {"status": "proposed", "id": 8}

    def exchange(self, *lines, writes=False):
        session = mcp._Session(self.store, "shop/main", writes)
        out = io.BytesIO()
        mcp._run(session, io.BytesIO(b"".join(lines)), out)
        return [json.loads(line) for line in out.getvalue().splitlines()]

    def test_legacy_handshake_ping_readonly_and_scoped_default_recall(self):
        init, ping, tools, reply = self.exchange(
            INIT, READY, request("ping", rid="check"), request("tools/list", rid=3), call("recall")
        )
        self.assertEqual(init["result"]["protocolVersion"], "2025-11-25")
        self.assertEqual(ping, {"id": "check", "jsonrpc": "2.0", "result": {}})
        self.assertEqual([t["name"] for t in tools["result"]["tools"]], ["recall", "explain"])
        self.assertEqual(
            json.loads(reply["result"]["content"][0]["text"]), self.store.recall.return_value
        )
        self.store.recall.assert_called_once_with("shop/main", "", 10)

    def test_modern_stateless_discovery_and_explain(self):
        discover, tools, reply = self.exchange(
            request("server/discover", {"_meta": META}),
            request("tools/list", {"_meta": META}, 2),
            request(
                "tools/call",
                {"_meta": META, "name": "explain", "arguments": {"key": "installer"}},
                3,
            ),
        )
        self.assertIn("2026-07-28", discover["result"]["supportedVersions"])
        self.assertEqual(tools["result"]["cacheScope"], "private")
        self.assertEqual(reply["result"]["resultType"], "complete")
        self.store.explain.assert_called_once_with("shop/main", "installer")

    def test_unsupported_modern_version_and_invalid_metadata(self):
        invalid = {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}
        old = {"io.modelcontextprotocol/protocolVersion": "1900-01-01"}
        malformed, unsupported = self.exchange(
            request("server/discover", {"_meta": invalid}),
            request("server/discover", {"_meta": old}, 2),
        )
        self.assertEqual(malformed["error"]["code"], -32602)
        self.assertEqual(unsupported["error"]["code"], -32022)
        self.assertIn("2026-07-28", unsupported["error"]["data"]["supported"])

    def test_proposals_require_flag_and_request_id(self):
        _, denied = self.exchange(INIT, call("propose", PROPOSAL))
        self.assertEqual(denied["error"]["code"], -32602)
        _, tools, reply = self.exchange(
            INIT,
            request("tools/list", rid=5),
            call("propose", PROPOSAL, None),
            call("propose", PROPOSAL),
            writes=True,
        )
        self.assertEqual(tools["result"]["tools"][-1]["name"], "propose")
        self.assertFalse(reply["result"]["isError"])
        self.store.propose.assert_called_once_with("shop/main", "installer", "pnpm", "conversation")

    def test_spoofed_scope_bad_limits_and_bad_fields_never_reach_store(self):
        invalid = [
            call("recall", {"limit": x}, i + 10) for i, x in enumerate([0, 31, True, 1.5, "2"])
        ]
        invalid += [
            call("recall", {"scope": "another"}, 2),
            call("explain", {"key": " "}, 3),
            call("propose", {**PROPOSAL, "scope": "other"}, 4),
            call("propose", {**PROPOSAL, "value": "new\nrecord"}, 5),
            call("propose", {**PROPOSAL, "source": "x" * 161}, 6),
            call("explain", {"key": "x" * 81}, 7),
            call("recall", {"query": "\ud800"}, 8),
        ]
        results = self.exchange(INIT, *invalid, writes=True)[1:]
        self.assertEqual(len(results), len(invalid))
        self.assertTrue(all(r["result"]["isError"] for r in results))
        self.assertFalse(self.store.method_calls)

    def test_bad_frames_do_not_kill_connection_or_echo_contents(self):
        replies = self.exchange(
            b"private\n", b"\xff\n", b"x" * 70000 + b"\n", b"[]\n", INIT, request("ping", rid=9)
        )
        self.assertEqual(
            [r["error"]["code"] for r in replies[:4]], [-32700, -32700, -32600, -32600]
        )
        self.assertNotIn("private", str(replies))
        self.assertEqual(replies[-1]["id"], 9)

    def test_no_exception_details_or_cross_scope_results(self):
        self.store.recall.side_effect = RuntimeError("sensitive local path")
        self.store.explain.return_value = {"history": [{"scope": "other", "value": "sensitive"}]}
        _, failure, mixed = self.exchange(
            INIT, call("recall"), call("explain", {"key": "installer"}, 3)
        )
        for response in (failure, mixed):
            self.assertTrue(response["result"]["isError"])
            self.assertNotIn("sensitive", str(response))

    def test_reject_invalid_launch_scope(self):
        for scope in ("", "*", "two scopes", "x\n"):
            with self.assertRaises(ValueError):
                mcp._Session(self.store, scope, False)
