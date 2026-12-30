# RedTack

**Shared memory for AI agents. 100% open source under [MIT](LICENSE).**

**Pin a decision to a project.** Approve the switch to pnpm once. The next agent can read it immediately over MCP, while your legacy app keeps using npm.

[![RedTack demo. An agent suggests pnpm, a human approves it and another client reads the corrected value. The legacy project still uses npm.](media/redtack.gif)](https://github.com/Dev-Kalavadia/redtack/releases/download/v0.3.0/redtack.mp4)

[Watch the launch film with sound · 26s](https://github.com/Dev-Kalavadia/redtack/releases/download/v0.3.0/redtack.mp4) · [Portrait film](https://github.com/Dev-Kalavadia/redtack/releases/download/v0.3.0/redtack-x.mp4) · [npm walkthrough · 12s](https://github.com/Dev-Kalavadia/redtack/releases/download/v0.3.0/redtack-npx.mp4) · [Test results](https://github.com/Dev-Kalavadia/redtack/actions/workflows/test.yml)

The [Blood verifier](main.blood), [Python host and MCP server](memory/), [installer](install.sh) and [tests](tests/) are all here. Everything runs locally with SQLite. No account, API key, paid tier or model required.

## Try it in one command

```sh
npx @dev23/redtack demo
```

The demo uses two local MCP clients and a disposable database. It leaves your assistant settings alone. To keep the `redtack` command available, install it globally from [npm](https://www.npmjs.com/package/@dev23/redtack).

```sh
npm i -g @dev23/redtack
```

Use Node.js 18+ with npm, Python 3.9+ with SQLite, and curl on Apple Silicon macOS 15+ or recent glibc Linux (x86-64 or ARM64). The first run downloads and checks the native runtime. [Install without Node, work offline or build from source](docs/install.md).

<details>
<summary>Watch the 12-second npm walkthrough</summary>

![Install RedTack with npm or run the temporary demo with npx](media/demo.gif)

</details>

## Connect Codex and Claude Code

After the global install, run the commands for the clients you use. Replace `shop/main` with the same project name in both. The scope is a label you choose, independent of Git branches.

**Codex** · Read-only, available across your Codex projects.

```sh
codex mcp add redtack -- redtack serve --scope shop/main
codex mcp get redtack
```

**Claude Code** · Run inside your project. This private, project-local entry lets Claude suggest changes for review. Omit `--allow-proposals` for read-only access.

```sh
claude mcp add redtack -- redtack serve --scope shop/main --allow-proposals
claude mcp get redtack
```

Start a new session in each client. Try asking Claude Code to **use RedTack to propose `installer = pnpm`**. Check the source with `redtack pending --scope shop/main`. If the proposal is correct and its ID is 1, run `redtack approve 1 --scope shop/main`. Ask Codex to **use RedTack to recall `installer`**.

[Project-only Codex settings, Claude Desktop, verification and removal](docs/clients.md)

## How scheduled memory review works

![At the scheduled time, RedTack checks imported facts against approved project memory. Matching values stay unchanged. New or conflicting values wait for human approval. Each client can request the verified result.](media/daily-review.svg)

[Enable the daily job on macOS or Linux](docs/scheduling.md) to process notes and selected messages you import. RedTack reads explicit `key = value` lines by default. [Optional local Ollama extraction](docs/import.md#optional-local-model) can suggest facts from prose.

Agent proposals go straight to the same review queue. RedTack never crawls your chats or approves its own suggestions. Agents must call `recall` to see changes.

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
