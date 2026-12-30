# Automatic project memory

Run this command inside each project you want to enroll, on [a supported Mac or Linux machine](install.md).

```sh
npx @dev23/redtack init
```

RedTack detects the installed Codex and Claude Code CLIs, registers two user-level hooks per client and sets up one daily job for this account. You can restrict enrollment to one client with `--client claude` or `--client codex`. Use `--scope shop/main` to pick a stable label. Otherwise the directory name and a digest of its absolute path form a unique scope. Nested Git repositories need their own enrollment.

1. **Codex** — Open [`/hooks`](https://developers.openai.com/codex/hooks/) in the CLI. Review and trust the RedTack commands on `SessionStart` and `UserPromptSubmit`. Codex skips untrusted hooks.
2. **Claude Code** — Start a new session in a [trusted workspace](https://code.claude.com/docs/en/hooks#workspace-trust). Check `/hooks` if hooks are disabled by settings or policy.
3. **Verify** — Tell one client “We use pnpm for this project.” in a project where that's true. Start a new session in the other client and ask which package manager the project uses. Check `npx @dev23/redtack status` for actual hook counts and `npx @dev23/redtack recall` for the saved facts. Registration alone does not show that your client ran a hook.

Use a recent client with command-hook support. The hooks work without MCP or a model running in RedTack. For explicit searches, history and proposals through a tool, use the optional [MCP setup](clients.md) with the scope and database printed by init.

## Conversation memory

Enable a local model per project, either during setup or later. On an Apple Intelligence Mac with macOS 26 or newer and a Swift toolchain with the Foundation Models SDK, use

```sh
npx @dev23/redtack init --conversation apple
```

On Linux or macOS, you can instead use a [trusted, local-only Ollama instance](import.md#optional-local-model) with an installed model, for example

```sh
npx @dev23/redtack init --conversation ollama:qwen3:4b
```

Say something like “Looks good. We ship every Thursday. Our release branch is canary. Could you fix the footer?” The fast parser handles familiar tool choices first. For other eligible messages, the local model selects up to four possible facts across arbitrary topics. The hook returns while extraction continues. RedTack checks each quote against the original sentence, skips questions, and can save an uncontested, explicit statement using its literal wording. Other candidates go to review. The model can miss facts or label the same topic differently. Check `status` for per-project processed, pinned, pending and failure counts, `recall` for current memory and `pending` for open suggestions.

This operates one new user message at a time. It never scans old transcripts or reads assistant responses. Prompts over 2,000 characters and likely secrets, code, links or pasted transcripts are skipped. The worker reads input from a pipe and keeps only short supporting sentences and structured results. A sentence may include surrounding details. Sensitive text detection is imperfect. Your coding client can send recalled values to its provider.

There is one active local extractor per database and room for three waiting workers. A busy or failed extraction is counted and dropped without saving a prompt for retry. New sessions see only completed writes. Run `init --conversation off` to return to the fast parser without removing existing memories. This mode is independent of the daily timer. It cannot be combined with the older `init --model` setting.

## What gets saved

| Input in an enrolled project | Result |
| --- | --- |
| We use pnpm for this project. | Pin `installer = pnpm` when the key is uncontested. |
| We decided to use PostgreSQL for the database. | Pin `database = PostgreSQL`. |
| We prefer single quotes. We use tabs for indentation. | Pin the two preferences independently. |
| We might use npm. | Queue a suggestion for review. |
| Use npm for this project. | If pnpm is already recorded, keep pnpm and queue npm. |
| What about using npm? | Skip. No decision. |
| A pasted log, a mixed instruction or an unsupported phrase | Skip by default. |

The [local parser](../memory/autopin.py) recognizes a limited vocabulary for package managers, databases, languages, frameworks, runtimes, test runners, formatters, linters, themes, quotes and indentation. It accepts up to four short recognized statements in one prompt, 512 characters total. A first explicit choice can be pinned immediately. Tentative choices and conflicts wait for a human. Missing metadata can make a client-generated prompt look like a user submission.

By default, RedTack keeps the matched choice, a short source span, the originating client and event times/counts. It never opens transcript files. A new session gets up to 12 recent active values of at most 160 characters each. The data stays in local SQLite until your assistant includes it in a request to its provider. See [privacy and limits](../SECURITY.md).

## Review, correct or disable

Run in the enrolled directory. With the global install you can replace `npx @dev23/redtack` with `redtack`. Inspect a suggestion and use its actual ID. Choose one action per suggestion.

```sh
npx @dev23/redtack pending
npx @dev23/redtack approve 1
```

To dismiss it, use `reject 1` instead. Check the revision trail with `explain installer`. If another change has made a proposal stale, inspect the current value and reject the stale proposal. To stop automatic capture and injection, run `npx @dev23/redtack disable` at the enrolled root before moving a checkout. This retains the database. The last project removes the managed timer and client registrations. Unrelated settings stay intact.

## Daily processing

The default is 02:00 local time. Use `init --at 04:30` on first setup to choose another time. One timer covers all scopes in the database. It checks at login or load, processes staged evidence, verifies the current state against the revision history with Blood, closes proposals that already match active values and leaves disagreements for review. See `status` for receipts. A sleeping or powered-off machine can delay the run.

Use `init --no-schedule` if you have a manual job, lack a user service manager or only want the live hooks. This leaves an existing account timer intact. Run `consolidate` on demand or follow the [manual scheduling guide](scheduling.md). Do not install two timers.

### Optional extraction from short prose

After reviewing the [local-only Ollama setup](import.md#optional-local-model), a fresh installation can use `init --model qwen3:4b` with an already installed model. This opts into retaining short, single-line decision statements beginning with phrases such as “We decided” or “I prefer” when the normal parser cannot classify them. The daily job sends eligible statements and imported evidence across the database to that local service. Only suggestions with a source quote can enter review. No model output pins itself. All automatic projects sharing a timer must use the same model setting. Disable enrolled projects before switching the timer's mode.
