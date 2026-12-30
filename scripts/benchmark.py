"""Compare a new MCP stdio process per read to an already-connected MCP process.
Run with python3 scripts/benchmark.py /path/to/installed/cli > run.json. No models, no network.
"""

import json
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from handoff import LEGACY, MAIN, client, require


def benchmark(root):
    cli = [sys.argv[1], "--db", str(root / "bench.sqlite3")]

    def run(*args):
        return json.loads(subprocess.check_output([*cli, *args], timeout=20))

    run("remember", "installer", "npm", "--scope", MAIN)
    run("remember", "installer", "npm", "--scope", LEGACY)
    for n in range(99):
        run("remember", f"fact{n}", f"value{n}", "--scope", MAIN)
    with client(cli, True) as a, client(cli) as b:

        def read():
            return b("recall", query="installer")

        before = read()
        p = a("propose", key="installer", value="pnpm", source="synthetic")
        require(
            p["status"] == "pending" and read() == before and before[0]["value"] == "npm",
            "leaked before approval",
        )
        run("approve", str(p["id"]), "--scope", MAIN)
        after = read()
        require(after[0]["value"] == "pnpm", "new answer not visible")
        require(
            run("recall", "installer", "--scope", LEGACY)[0]["value"] == "npm", "legacy changed"
        )
        packets = [
            {
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "test-client", "version": "1"},
                },
            },
            {"method": "notifications/initialized", "params": {}},
            {
                "id": 2,
                "method": "tools/call",
                "params": {"name": "recall", "arguments": {"query": "installer"}},
            },
        ]
        request = "".join(json.dumps(dict(jsonrpc="2.0", **p)) + "\n" for p in packets)

        def fresh():
            # Measure process start, protocol setup and result. Exclude shutdown.
            t = time.perf_counter_ns()
            with subprocess.Popen(
                [*cli, "serve", "--scope", MAIN],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
            ) as s:
                s.stdin.write(request)
                s.stdin.flush()
                require(json.loads(s.stdout.readline())["id"] == 1, "init failed")
                value = json.loads(json.loads(s.stdout.readline())["result"]["content"][0]["text"])
                ms = (time.perf_counter_ns() - t) / 1e6
                s.stdin.close()
                s.wait(timeout=10)
                require(s.returncode == 0 and value == after, "fresh read failed")
                return ms

        def warm():
            t = time.perf_counter_ns()
            value = read()
            ms = (time.perf_counter_ns() - t) / 1e6
            require(value == after, "warm read failed")
            return ms

        for i in range(3):
            fresh()
            warm()
        rows = {"connected": [], "new_process": []}
        for i in range(100):
            order = [("connected", warm), ("new_process", fresh)]
            for key, fn in order[:: 1 if i % 2 else -1]:
                rows[key].append(fn())
        results = {
            key: {
                "median_ms": statistics.median(values),
                "p95_ms": sorted(values)[94],
                "samples_ms": values,
            }
            for key, values in rows.items()
        }
        return {
            "device": subprocess.check_output(
                ["sysctl", "-n", "machdep.cpu.brand_string"], text=True
            ).strip()
            if sys.platform == "darwin"
            else platform.machine(),
            "os": platform.system(),
            "product": Path(cli[0]).name,
            "version": subprocess.check_output([cli[0], "--version"], text=True).strip(),
            "active_keys_in_scope": 100,
            "read_before": before,
            "read_after": after,
            "legacy": "npm",
            "checked": 200,
            "results": results,
        }


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        print(json.dumps(benchmark(Path(d)), indent=2))
