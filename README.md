# RedTack

**Shared memory for AI agents. 100% open source under [MIT](LICENSE).**

**Pin a decision to a project.** Approve the switch to pnpm once. The next agent can read it immediately over MCP, while your legacy app keeps using npm.

[![RedTack demo. An agent suggests pnpm, a human approves it and another client reads the corrected value. The legacy project still uses npm.](media/redtack.gif)](https://github.com/Dev-Kalavadia/redtack/releases/download/v0.3.0/redtack.mp4)

[Watch the launch film with sound · 26s](https://github.com/Dev-Kalavadia/redtack/releases/download/v0.3.0/redtack.mp4) · [Portrait film](https://github.com/Dev-Kalavadia/redtack/releases/download/v0.3.0/redtack-x.mp4) · [Install and run the demo · 12s](https://github.com/Dev-Kalavadia/redtack/releases/download/v0.3.0/redtack-demo.mp4) · [Test results](https://github.com/Dev-Kalavadia/redtack/actions/workflows/test.yml)

The [Blood verifier](main.blood), [Python host and MCP server](memory/), [installer](install.sh) and [tests](tests/) are all here. Everything runs locally with SQLite. No account, API key, paid tier or model required.

## Try it

Apple Silicon macOS 15+ or recent glibc Linux (x86-64 or ARM64) · Python 3.9+ with SQLite · curl

```sh
curl -fsSL https://raw.githubusercontent.com/Dev-Kalavadia/redtack/v0.3.0/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
redtack demo
```

The installer checks the release checksum and tests the native engine. The demo uses two local MCP clients and a disposable database. Your shell profile and assistant settings stay untouched. [Inspect the script](install.sh) or [install offline and build from source](docs/install.md).

![Terminal walkthrough of the install commands and the disposable MCP demo](media/demo.gif)

## Connect your agents

Save one decision and generate settings for Claude Desktop and Codex. Each client sees only the scope you choose.

```sh
redtack remember installer npm --scope shop/main
redtack config --client claude --scope shop/main --allow-proposals
redtack config --client codex --scope shop/main
```

[Add each snippet to its client](docs/clients.md) and restart the clients. Ask Claude to propose changing `installer` to `pnpm`. Read the proposal with `redtack pending --scope shop/main`. If the ID is 1 and it looks right, run `redtack approve 1 --scope shop/main`. Ask Codex to recall `installer` using RedTack.

MCP access is read-only by default. Even with proposals enabled, approval happens in the CLI. A connected agent needs to request fresh context. RedTack cannot force an agent to follow it.

## How fast is recall?

An already-connected MCP client took **14.8 ms** to recall a decision in a local Apple M1 test (median). Starting a new RedTack server for every read took **89.1 ms**. Keep the connection open to avoid paying startup time again.

| Same query, same database | Median | 95th percentile |
| --- | ---: | ---: |
| Connected MCP client | 14.8 ms | 29.4 ms |
| New MCP process per read | 89.1 ms | 131.4 ms |

We timed 100 reads per mode with 100 active keys in the project. Each mode had three warmups. The test alternates order, checks all 200 responses, and excludes model generation and server shutdown. The new-process measurement includes initialization. This measures two ways of using RedTack on one machine. Your results will depend on the machine and project size.

From a source checkout with RedTack installed, run `python3 scripts/benchmark.py "$HOME/.local/bin/redtack"`. [Benchmark code](scripts/benchmark.py) · [All 200 timings](docs/benchmarks/apple-m1.json)

## Test a correction

In a [source checkout](docs/install.md#build-from-source), run `make test` and then `python3 scripts/handoff.py`. The handoff test keeps two MCP clients connected while the CLI approves a correction. The [regression test](smoke.sh) also tries to bring back an obsolete value and checks that the last good snapshot survives.

```text
                        Before review     After approval
shop/main   installer   npm  (rev 1)      pnpm (rev 3)
shop/legacy installer   npm  (rev 2)      npm  (rev 2)
```

## Go further

- [Import selected ChatGPT, Claude, Markdown, text or JSONL files](docs/import.md) and preview them before writing.
- [Schedule daily consolidation](docs/scheduling.md) with launchd or systemd. It processes staged inputs only. Scheduling is opt-in.
- [Inspect sources, restore revisions or export a linked wiki](docs/usage.md).
- Run `redtack doctor` to check the install or `redtack --help` for all commands.

**Early release for one trusted local user.** Project scopes filter recall. They don't protect the database from other programs running as you. A hosted client can send recalled text to its provider. [Privacy and deletion limits](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)
