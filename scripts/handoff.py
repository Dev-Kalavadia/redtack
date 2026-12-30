#!/usr/bin/env python3
"""Reproduce a live MCP handoff with two clients, fresh synthetic data and no models."""

import json
import multiprocessing
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

CLI = Path(__file__).resolve().parents[1] / "redtack"
MAIN = "shop/main"
LEGACY = "shop/legacy"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def worker(pipe, command, writable):
    """Keep one real MCP server connected for this client process's entire lifetime."""
    flags = ["--allow-proposals"] if writable else []
    with pipe, subprocess.Popen(
        [*command, "serve", "--scope", MAIN, *flags],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as server:
        sequence = 0

        def rpc(method, params, notify=False):
            nonlocal sequence
            request = {"jsonrpc": "2.0", "method": method, "params": params}
            if not notify:
                sequence += 1
                request["id"] = sequence
            server.stdin.write(json.dumps(request) + "\n")
            server.stdin.flush()
            if notify:
                return
            response = json.loads(server.stdout.readline())
            require(response.get("id") == sequence and "result" in response, "RPC failed")
            return response["result"]

        try:
            rpc("initialize", {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "test-client", "version": "1"},
            })
            rpc("notifications/initialized", {}, notify=True)
            tools = {tool["name"] for tool in rpc("tools/list", {})["tools"]}
            require(("propose" in tools) == writable, "Unexpected client permissions")
            pipe.send("ready")
            while True:
                call = pipe.recv()
                if call is None:
                    return
                result = rpc("tools/call", call)
                require(not result.get("isError"), "Tool call failed")
                pipe.send(json.loads(result["content"][0]["text"]))
        finally:
            server.stdin.close()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()


@contextmanager
def client(command, writable=False):
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe()
    process = ctx.Process(target=worker, args=(child, command, writable))
    process.start()
    child.close()

    def receive():
        require(parent.poll(20), "MCP client timed out")
        return parent.recv()

    def call(tool, **arguments):
        parent.send({"name": tool, "arguments": arguments})
        return receive()

    try:
        require(receive() == "ready", "Client did not initialize")
        yield call
    finally:
        if process.is_alive():
            try:
                parent.send(None)
            except BrokenPipeError:
                pass
        parent.close()
        process.join(7)
        if process.is_alive():
            process.terminate()
            process.join()
    require(process.exitcode == 0, "MCP client exited abnormally")


def handoff(db):
    command = [sys.executable, "-B", str(CLI), "--db", str(db)]

    def run(*args):
        result = subprocess.run(command + list(args), capture_output=True, timeout=20, check=True)
        return json.loads(result.stdout)

    def verify(rows, value, revision):
        require(len(rows) == 1, "Expected a single installer record")
        row = rows[0]
        require((row["key"], row["value"], row["revision"]) == ("installer", value, revision),
                "Incorrect installer or revision")
        return f"{row['value']}  (revision {row['revision']})"

    main = run("remember", "installer", "npm", "--scope", MAIN)
    legacy = run("remember", "installer", "npm", "--scope", LEGACY)
    with client(command, writable=True) as first, client(command) as second:
        def recall(value, revision):
            return verify(second("recall", query="installer"), value, revision)

        print("Client B   shop/main    ", recall("npm", main["revision"]))
        proposal = first("propose", key="installer", value="pnpm", source="synthetic")
        require(proposal["status"] == "pending", "Expected a pending proposal")
        print("Client A   proposes      pnpm")
        print("Client B   before review", recall("npm", main["revision"]))
        approval = run("approve", str(proposal["id"]), "--scope", MAIN)
        require(approval["previous"] == main["revision"], "Unexpected correction target")
        print("CLI        approved      proposal", proposal["id"])
        print("Client B   fresh recall ", recall("pnpm", approval["revision"]))
        previous = run("recall", "installer", "--scope", LEGACY)
        print("CLI        shop/legacy  ", verify(previous, "npm", legacy["revision"]))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        handoff(Path(directory) / "synthetic.sqlite3")
    print("PASS   Two live MCP clients. No reconnect. Legacy scope unchanged.")
