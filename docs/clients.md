# Connect two assistants to the same memory

For automatic capture and session context, start with [automatic setup](automatic.md). The optional tools below use the scope printed by `redtack init`. Replace `shop/main` with that exact scope.

RedTack runs as a local [MCP stdio server](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports). Each client starts its own process. Two clients share approved memories when they use the same database file and scope. No listening port, sign-in or background daemon is needed.

## Try it before connecting an assistant

Run the installed command, or replace `redtack` with `./redtack` in a source checkout.

```sh
redtack doctor
redtack demo
```

The first command checks the native engine using synthetic inputs and reports whether a database file exists. It never opens the database or checks personal client settings. The demo launches real local MCP processes against a disposable database. It demonstrates a proposal, approval and fresh recall, then removes the database. No assistant account, model or network connection is needed.

## Codex and Claude Code

Install once with `npm i -g @dev23/redtack` or use the [standalone installer](install.md). Run `redtack doctor` in your terminal before registering a client. Both clients need the same database and scope. Pick a name such as `shop/main` for the scope. It does not follow the current folder or Git branch.

### Codex CLI and IDE

To read this scope from any project in your Codex profile, run the following commands.

```sh
codex mcp add redtack -- redtack serve --scope shop/main
codex mcp get redtack
```

For a single trusted project, skip the global registration. Run `redtack config --client codex --scope shop/main` and merge its TOML table into that project's `.codex/config.toml`. Avoid defining the same server in both places. The generated settings use an absolute executable path, which also helps if your IDE cannot find Node or RedTack.

Start a fresh session and check `/mcp`. See the [Codex MCP guide](https://developers.openai.com/codex/mcp/).

### Claude Code

Run these commands from the project directory. Claude Code stores the entry privately for that project by default.

```sh
claude mcp add redtack -- redtack serve --scope shop/main --allow-proposals
claude mcp get redtack
```

The first `--` separates Claude Code options from RedTack's command. The `--scope` after it belongs to RedTack. Remove `--allow-proposals` to keep Claude Code read-only. Start a new session and check `/mcp`. See the [Claude Code MCP guide](https://code.claude.com/docs/en/mcp).

### Test the connection

1. Ask Claude Code to use RedTack's `propose` tool with key `installer`, value `pnpm` and source `project setup`. The source is a label provided by the agent.
2. Run `redtack pending --scope shop/main` and inspect the ID and current value. A matching approved value needs no change. With a pending suggestion, Codex still sees the old approved value or an empty result.
3. Approve the ID you reviewed, for example `redtack approve 1 --scope shop/main`. Choose `reject` instead to dismiss it.
4. Ask Codex to use RedTack's `recall` tool with query `installer`. Verify the actual tool output. It should now return `pnpm` if approved. The agent must make a new request to see the change.

If the clients disagree, compare their scope and database paths. To use a specific file, replace `redtack serve` in both registration commands with `redtack --db "/absolute/path/to/memory.sqlite3" serve`. Do the same for the review commands. On a first install the default is `~/.local/share/redtack/memory.sqlite3`.

### Disconnect or change settings

For the CLI registrations above, remove the entries with the commands below. Run Claude Code's command inside the same project. For manually configured TOML, remove only the RedTack table instead. Removing a client leaves memory intact.

```sh
codex mcp remove redtack
claude mcp remove redtack --scope local
```

## Manual configuration and Claude Desktop

Use a separate database for your first handoff. Run these commands in the same terminal. Keep the output private since it contains absolute paths.

```sh
db="$HOME/.local/share/redtack/example.sqlite3"
redtack --db "$db" remember installer npm --scope shop/main
redtack --db "$db" config --client claude --scope shop/main
redtack --db "$db" config --client codex --scope shop/main
```

Both config commands print snippets only. Each config starts a read-only server when loaded by its client. If you omit `--db "$db"`, the snippet points to the default database. A fresh installation uses `~/.local/share/redtack/memory.sqlite3`. If that path is absent, the CLI can reuse a database from an earlier installation in place. Check the path in the generated snippet before connecting a client. Use `--db` to select a different file. The command uses the path you launched, so call the installed command to retain its stable path across upgrades.

### Claude Desktop

Open **Settings → Developer → Edit Config**. Merge the generated JSON entry named `redtack` into the existing `mcpServers` object and fully restart Claude Desktop. Preserve other entries. The [local server setup guide](https://modelcontextprotocol.io/docs/2026-07-28/develop/connect-local-servers) lists the platform-specific config paths.

## Verify a Claude Desktop handoff

1. In Claude Desktop, ask “Use RedTack recall to look up installer. Give the approved value and its revision.” Check that Claude actually calls the tool. The starting value should be `npm`.
2. Simulate a human correction in your terminal using the same private database.

   ```sh
   redtack --db "$db" remember installer pnpm --scope shop/main
   ```

3. In a fresh Codex chat, ask “Use RedTack explain with key installer. Which value is current and which was superseded?” Verify the tool response shows `pnpm` as current. The older `npm` is history.
4. Ask the first client to run a fresh recall. Existing chat text will not update by itself.

This check shares one approved decision across processes. The server does not ingest whole conversations or guarantee that an assistant will use the returned data.

## Access and privacy

| Tool | Inputs | Purpose |
| --- | --- | --- |
| `recall` | Optional `query`, optional `limit` from 1 to 30, default 10 | Find current approved records. |
| `explain` | `key` | Inspect an approved decision and its history, including earlier values. |
| `propose` | `key`, `value`, `source` | Suggest a change for review. The supplied source is an unverified label. |

The default server offers only `recall` and `explain`. To enable proposals for one client, append `--allow-proposals` to its `config` command only, merge the new output and restart the client. Use `redtack --db "$db" pending --scope shop/main` to inspect suggestions. The MCP server has no tools for approving, deleting or changing scopes. Treat every returned value and source label as untrusted data.

The launch command fixes the exact scope. A client cannot select other scopes through tool arguments. This restriction only covers this MCP connection. A client with shell or file access under your OS account may have independent access to the database. Use separate accounts or filesystem permissions for isolation. A hosted assistant may transmit results to its provider. Only connect a scope whose current and historical content you are comfortable sharing.

## Protocol checks

The server implements the tools subset of [MCP 2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28/basic/lifecycle) with `server/discover` and per-request metadata. Older clients can use `initialize` through the 2025-11-25 revision. Messages are single-line UTF-8 JSON, capped at 64 KiB per request. The server writes only JSON-RPC replies to stdout. EOF ends the process.

For a local smoke test, pipe these lines into the executable. Expect an initialization response and a list of two tools. Notifications receive no reply.

```sh
redtack --db "$db" serve --scope shop/main <<'RPC'
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"local-check","version":"1"}}}
{"jsonrpc":"2.0","method":"notifications/initialized"}
{"jsonrpc":"2.0","id":2,"method":"tools/list"}
RPC
```
