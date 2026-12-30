# Connect two assistants to the same memory

RedTack runs as a local [MCP stdio server](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports). Each client starts its own process. Two clients share approved memories when they use the same database file and scope. No listening port, sign-in or background daemon is needed.

## Try it before connecting an assistant

Run the installed command, or replace `redtack` with `./redtack` in a source checkout.

```sh
redtack doctor
redtack demo
```

The first command checks the native engine using synthetic inputs and reports whether a database file exists. It never opens the database or checks personal client settings. The demo launches real local MCP processes against a disposable database. It demonstrates a proposal, approval and fresh recall, then removes the database. No assistant account, model or network connection is needed.

## Generate client settings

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

### Codex CLI or IDE

Merge the generated TOML table into your Codex configuration, typically `~/.codex/config.toml`. Replace any existing `[mcp_servers.redtack]` table instead of duplicating it. A trusted project's `.codex/config.toml` can limit where this configuration is loaded. Follow the [Codex MCP guide](https://developers.openai.com/codex/mcp/) for client settings. Start a new session and check `codex mcp list`.

## Verify a handoff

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
