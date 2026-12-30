# Security and privacy

This alpha is for a single trusted local user. Test with synthetic data first. Keep all data, exports and schedules outside the repository in private folders. Never store credentials, secret tokens or regulated data. [Blood is pre-alpha](https://github.com/anomalyco/blood/blob/v0.0.27/.github/SECURITY.md).

- SQLite files contain plaintext. The CLI creates the database with mode 0600. Use a private parent directory and OS disk encryption. Only use databases you created. Scope checks on MCP tools cannot constrain a process with access to your files, terminal or account. Command-line arguments may be logged or recorded in shell history.
- Imported notes and proposed changes are untrusted. The credential screen is a heuristic. Inspect data before import. The trusted operator controls the CLI. MCP cannot approve or delete. Tools can return historical content, and a connected assistant may send tool results to a cloud provider. Use separate databases for incompatible access policies.
- Only an explicit model option enables HTTP requests to the local Ollama port. A local daemon or alias can forward data. Disable cloud features on that daemon and verify the configuration independently. One model run can read eligible text across the selected database.
- Never serve the stdio interface on a public network. Keep the checkout and scheduler writable only by trusted users. Run jobs as yourself. Approved changes take effect immediately. Generated Markdown, backups, logs and previously supplied context do not update or disappear automatically.
- Forgetting applies to one key and its directly linked sources in this database. A separately worded note, a different role, a copied value under another key, a backup or an assistant's own history may retain the information. Tombstones store digests of the source role and text to block identical reimports. They are not anonymous. Physical media erasure is outside the application's guarantees.

For sensitive reports use a private vulnerability report through GitHub when available. Do not include real memory data in an issue, screenshot, CI artifact or reproduction.
