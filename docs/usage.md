# Using RedTack

These examples run from a [source checkout](install.md#build-from-source) with a built engine. For a prebuilt install, use `redtack` in place of `./redtack` and download the [example files](../examples/import/) if needed. For a clean test, use a temporary database as shown in the [import guide](import.md).

## Use it locally

```sh
./redtack remember installer npm --scope shop/main --kind decision
./redtack import examples/import/chatgpt.json --scope shop/main
./redtack import examples/import/chatgpt.json --scope shop/main --apply
./redtack consolidate
./redtack pending --scope shop/main
```

Inspect the source quotation, previous value and proposal ID. On a fresh database the example creates proposal 1.

```sh
./redtack approve 1 --scope shop/main
./redtack recall installer --scope shop/main
./redtack explain installer --scope shop/main
./redtack verify
```

Default storage is `~/.local/share/redtack/memory.sqlite3`. Put `--db /absolute/private/demo.sqlite` before the command to use a separate database. Store only data you are comfortable sharing with clients in that scope. [Read the privacy boundaries](../SECURITY.md).

| Task | Command or guide |
| --- | --- |
| Share confirmed context | [Claude Desktop and Codex setup](clients.md) · `./redtack serve --scope shop/main` |
| Import selected data | [ChatGPT, Claude, Markdown, text or JSONL](import.md). Convert selected Gemini and Grok content to JSONL manually. |
| Schedule a daily review | [Generate, inspect and install a launchd or systemd job](scheduling.md). Nothing starts by default. |
| Extract proposals from prose | [Optional local Ollama setup](import.md#optional-local-model). Default extraction accepts explicit `key = value` lines. |
| Check progress | `./redtack status` shows counts and seven recent runs. Repeat `consolidate` when there is a backlog. |
| Reject a suggestion | `./redtack reject 1 --scope shop/main` |
| Restore a revision | `./redtack restore 1 --scope shop/main` adds a new revision and preserves history. |
| Export current values | `./redtack export --scope shop/main --format json` or omit the format for Markdown. |
| Inspect staged sources | `./redtack sources --scope shop/main` lists IDs and processing flags without message text. |

## Build a personal wiki

Link keys with double brackets. Only approved, unexpired keys from the same scope become graph edges.

```sh
./redtack remember app "Build with [[installer]]" --scope shop/main --kind relationship
./redtack wiki --scope shop/main --output "$HOME/.local/share/redtack/example-wiki"
```

Open `index.md` in the new directory. Each page lists references, backlinks and provenance. The graph is available in `graph.json`. A snapshot is static. Choose a fresh directory for each export and remove old copies when no longer needed.

## How a correction survives

1. The CLI accepts a direct human decision or an explicitly approved proposal. Agents can only suggest changes when their MCP server is started with `--allow-proposals`.
2. [Blood](../main.blood) builds the current set in commit order and independently walks confirmations backwards. Each scope and key must resolve to the same value and source revision. The Python host encodes fields losslessly before passing them over stdin.
3. [SQLite](../memory/store.py) commits the revision and current pointer together. Reads check the latest ledger entries against the stored pointers using Blood before filtering for expiration and search. A failed check blocks the affected read.
4. [Consolidation](../memory/consolidate.py) validates projections, processes up to 20 sources and 16,000 characters, checks evidence, records conflicts and commits proposals and checkpoints together. Only a successful run consumes a daily slot. The schedule processes staged inputs. It does not crawl account histories.
5. [MCP](../memory/mcp.py) shares one exact scope per process. An assistant can ignore or misinterpret returned context. These checks verify the data it receives, not the model's behavior.

### Scope and retention

Keys and scopes are case-sensitive identifiers up to 80 characters. Values are printable single lines up to 1,024 characters. Kinds include fact, decision, preference, procedure, task, relationship and temporary. Use `--expires` with an explicit future timestamp and timezone to expire a decision. Expiration hides the current value from recall without reviving its predecessor. Explain still shows up to 30 historical revisions.

`forget KEY --scope S --confirm` removes all revisions of that key, linked source messages and proposals derived from those messages, including proposals for other keys on the same message. Independently approved keys survive. `purge-source ID --scope S --confirm` removes the source and associated proposals while keeping approved revisions. Identical source imports are blocked by a local digest. See [deletion limits](../SECURITY.md).

## Project status

Blood handles revision selection and validation. Python's standard library handles local storage, import adapters, the review queue, MCP and scheduler files. No embeddings, hosted synchronization or background account access. A desktop MCP connection cannot automatically share data with every web or mobile client.

[Contribute](../CONTRIBUTING.md) · [MIT license](../LICENSE) · [Security](../SECURITY.md)
