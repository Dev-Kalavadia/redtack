# RedTack

**Tell Claude Code once. Start Codex with the decision already in context.**

RedTack shares project memory between coding agents. It runs on your machine with SQLite and a [Blood verifier](main.blood). The CLI, hooks, MCP server and tests are [open source under MIT](LICENSE).

[![RedTack captures a pnpm decision, recalls it in Codex and holds a conflicting npm suggestion for review.](media/redtack-auto.gif)](https://github.com/Dev-Kalavadia/redtack/releases/download/v0.4.0/redtack-auto.mp4)

[Watch the full film with sound · 28s](https://github.com/Dev-Kalavadia/redtack/releases/download/v0.4.0/redtack-auto.mp4) · [Portrait film](https://github.com/Dev-Kalavadia/redtack/releases/download/v0.4.0/redtack-auto-x.mp4) · [npm](https://www.npmjs.com/package/@dev23/redtack) · [Tests](https://github.com/Dev-Kalavadia/redtack/actions/workflows/test.yml)

## Turn it on

In the project you want your agents to remember, run

```sh
npx @dev23/redtack init
```

In **Codex**, open `/hooks` and trust the two RedTack hooks after review. In **Claude Code**, open a fresh session in the trusted project. Start a new session after setup. [Setup, privacy and removal](docs/automatic.md)

> **You in Claude Code** — We use pnpm for this project.
>
> **Next Codex session** — RedTack supplies `installer = pnpm` automatically.
>
> **Later** — “Use npm for this project.” RedTack keeps pnpm active until you review the change.

### Learn from everyday conversation

On a Mac with Apple Intelligence and the Swift toolchain, run this once per project. You can use it in place of plain `init`.

```sh
npx @dev23/redtack init --conversation apple
```

> “Looks good. We ship every Thursday. I prefer short updates without emojis. Can you fix the footer?”

RedTack can remember the release schedule and writing preference while skipping the one-off request. A local model identifies candidates in new user messages. RedTack checks the original wording before saving. Explicit, uncontested statements can become active immediately. Ambiguous or conflicting changes wait for review.

[Conversation setup, Ollama on Linux or Mac, and privacy](docs/automatic.md#conversation-memory)

Plain `init` uses the [fast local parser](docs/automatic.md#what-gets-saved) without a model. Both modes keep the same project scope and review queue. At 02:00 local time, the daily job verifies memory, processes queued sources and closes suggestions that already match. Conflicts stay pending.

```sh
npx @dev23/redtack status
npx @dev23/redtack pending
npx @dev23/redtack recall
```

Use Node.js 18+, npm, Python 3.9+ with SQLite and curl on Apple Silicon macOS 15+ or recent glibc Linux (x86-64 or ARM64). The first run downloads the native runtime and checks its digest. [Install without Node or build from source](docs/install.md).

## Other ways to use it

- Install once with `npm i -g @dev23/redtack` and run `redtack init` in each project.
- Try `npx @dev23/redtack demo` for a disposable two-client MCP example. This leaves your client settings alone.
- [Use MCP tools directly with Codex or Claude Code](docs/clients.md) for searches, revision history and suggestions.
- [Enable optional local model extraction](docs/automatic.md#optional-extraction-from-short-prose) for short decisions outside the built-in vocabulary.

## How fast is recall?

In the v0.3.0 benchmark, an already-connected MCP client took **14.8 ms** to recall a decision in a local Apple M1 test (median). Starting a new RedTack server for every read took **89.1 ms**. Keep the connection open to avoid paying startup time again.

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
- [Schedule daily consolidation](docs/scheduling.md) with launchd or systemd. Use manual scheduling only if you skipped the built-in timer.
- [Inspect sources, restore revisions or export a linked wiki](docs/usage.md).
- Run `redtack doctor` to check the install or `redtack --help` for all commands.

**Early release for one trusted local user.** Project scopes filter recall. They don't protect the database from other programs running as you. A hosted client can send recalled text to its provider. [Privacy and deletion limits](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)
