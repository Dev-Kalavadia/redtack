# Import selected conversations and notes

Use a small, reviewed export. Keep real files outside this checkout and out of version control. The preview counts records and eligible messages without opening a database. Applying an import stores only user messages and notes in a local SQLite database. Assistant turns count toward the preview but are discarded before storage.

## Try a synthetic handoff

Run from the project root after building the Blood verifier. This example uses an isolated database.

```sh
demo=$(mktemp -d)
./redtack --db "$demo/demo.sqlite3" import examples/import/chatgpt.json --scope shop/main
./redtack --db "$demo/demo.sqlite3" import examples/import/chatgpt.json --scope shop/main --apply
./redtack --db "$demo/demo.sqlite3" consolidate
./redtack --db "$demo/demo.sqlite3" pending --scope shop/main
```

The example contains a user saying `installer = pnpm` and an assistant saying `installer = npm`. Only the user statement should be pending. Check the source quote and any existing decision before approving. The first proposal in this fresh database has ID 1.

```sh
./redtack --db "$demo/demo.sqlite3" approve 1 --scope shop/main
./redtack --db "$demo/demo.sqlite3" recall --scope shop/main
```

Use `reject` in place of `approve` to dismiss a proposal. Neither the importer nor a model can approve a change.

## File formats

| Input | Selection |
|---|---|
| [ChatGPT JSON](../examples/import/chatgpt.json) | A conversation object or array containing `mapping`. Follows the active branch from `current_node`, or a single unambiguous leaf. Reads user and assistant text parts. Skips hidden messages, tool recipients and non-text parts. |
| [Claude JSON](../examples/import/claude.json) | One conversation or an array with `chat_messages`. Reads human and assistant text, falling back to text blocks. |
| [Generic JSONL](../examples/import/messages.jsonl) | One object per line with `role` and `text`. Use roles `user`, `assistant` or `note`. For Gemini, Grok or other clients, manually convert selected text to this format. Preserve the original speaker. |
| Markdown or plain text | One `.md` or `.txt` file becomes one note. A pasted transcript in a note does **not** preserve speaker boundaries. Use JSONL for conversations. |

Select the relevant conversations from an [OpenAI export](https://help.openai.com/en/articles/7260999-exporting-your-chatgpt-history-and-data) or [Claude export](https://support.claude.com/en/articles/9450526-export-your-claude-data). Extract archives separately. Export formats can change. Check the preview against your selection before applying it. Imports read one regular file at a time with no directory scans, ZIP handling, attachment processing or live account access.

- Limits are 4 MiB per UTF-8 file, 2,000 messages and 16,000 characters per source. Split large selections manually.
- Content IDs use the role and normalized text. Copies across files with the same role collapse within a scope. Labels identify the format and exclude local paths. Text is trimmed and CRLF is normalized to LF.
- The parser refuses symlinks, hidden filenames and some credential-like names, control characters and secret patterns. Detection is heuristic. Inspect and redact sensitive material first. Source text, review output, SQLite files and backups can contain private information.

## Default extraction

By default `consolidate` reads explicit standalone lines in the form `key = value` with whitespace on both sides. A key begins with an ASCII letter or digit and accepts letters, digits, dots, underscores, slashes and hyphens up to 80 characters. Values are single-line printable text up to 1,024 characters. Keep each note or user message to at most 20 such lines.

A run processes up to 20 eligible sources and 16,000 characters across the selected database. Review the remaining count. A failed batch does not advance its checkpoint.

## Optional local model

A model pass can propose facts from prose. It has a separate checkpoint and can revisit sources already processed by the rule pass. **Consolidation covers all scopes in the selected database.** Use separate databases to isolate model access.

Only use a trusted local [Ollama daemon with cloud features disabled](https://docs.ollama.com/faq). Set `OLLAMA_NO_CLOUD=1` on the daemon and restart it before sending data. Confirm the local-only setting in the daemon's own logs. Select an already installed local GGUF or Safetensors model supporting [structured outputs](https://docs.ollama.com/capabilities/structured-outputs). For example, if `qwen3:4b` is installed, run:

```sh
./redtack --db "$demo/demo.sqlite3" consolidate --model qwen3:4b
./redtack --db "$demo/demo.sqlite3" pending --scope shop/main
```

The client uses only `127.0.0.1:11434`, bypasses proxies and refuses redirects. It checks model metadata before sending text. Registry paths, cloud model names and reported remote aliases are rejected. The daemon itself must be trusted. No account login or model download is performed by the importer.

Each request contains one eligible source as untrusted data, no tools and a JSON schema for at most four proposals. The client checks each key, value and verbatim quote locally. A quote proves that a substring was present. Review whether it supports the claim and applies to the requested scope. Malformed, incomplete or unsupported outputs fail the batch.
