# Security and privacy

This alpha is for a single trusted local user. Test with synthetic data first. Keep all data, exports and schedules outside the repository in private folders. Never store credentials, secret tokens or regulated data. [Blood is pre-alpha](https://github.com/anomalyco/blood/blob/v0.0.27/.github/SECURITY.md).

- SQLite files contain plaintext. The CLI creates the database with mode 0600. Use a private parent directory and OS disk encryption. Only use databases you created. Scope checks on MCP tools cannot constrain a process with access to your files, terminal or account. Command-line arguments may be logged or recorded in shell history.
- Imported notes and proposed changes are untrusted. The credential screen is a heuristic. Inspect data before import. The trusted operator controls the CLI. MCP cannot approve or delete. Tools can return historical content, and a connected assistant may send tool results to a cloud provider. Use separate databases for incompatible access policies.
- Only an explicit model option enables HTTP requests to the local Ollama port. A local daemon or alias can forward data. Disable cloud features on that daemon and verify the configuration independently. One model run can read eligible text across the selected database.
- Never serve the stdio interface on a public network. Keep the checkout and scheduler writable only by trusted users. Run jobs as yourself. Approved changes take effect immediately. Generated Markdown, backups, logs and previously supplied context do not update or disappear automatically.
- Forgetting applies to one key and its directly linked sources in this database. A separately worded note, a different role, a copied value under another key, a backup or an assistant's own history may retain the information. Tombstones store digests of the source role and text to block identical reimports. They are not anonymous. Physical media erasure is outside the application's guarantees.

For sensitive reports use a private vulnerability report through GitHub when available. Do not include real memory data in an issue, screenshot, CI artifact or reproduction.

## Automatic mode

Running `init` installs user-level client commands. They receive events from all projects, then check the canonical working directory against a private enrollment file before opening a database. No transcript files are read. Treat a submitted prompt as input from the client, not proof of human authorship. A client may submit automated turns without identifying them. Only enable automatic mode in trusted projects and accounts. The default extractor keeps recognized values and short evidence spans, never entire conversations. Hooks also record last activity and counts.

The first supported, uncontested decision is saved immediately. This is a narrow exception to the review workflow. The next session can send up to 12 active values of up to 160 characters each to the client's provider. Treat those values as data. With opt-in `--conversation`, new user messages that pass heuristic filters go to the chosen on-device model or local Ollama daemon. It selects short source sentences and topic labels. Clear literal claims can become active automatically, so review the resulting memory periodically. Never use this mode for sensitive conversations. A project path that is later reused by another checkout can inherit its scope. Run `redtack disable` before replacing a project directory.

`init --model NAME` opts into storing short decision-like statements and running Ollama on eligible evidence across the database. It can retain sensitive text. Review the [privacy and model prerequisites](docs/import.md#optional-local-model) before opting in. Suggestions from this nightly model always require review.
