# Install RedTack

The v0.5.0 release includes a native Blood engine and a Python command line interface. The default mode uses the Python standard library and needs no compiler or pip. [Optional conversation memory](automatic.md#conversation-memory) uses Apple Intelligence with a Swift toolchain or a local Ollama model.

## Requirements

Use a trusted account on Apple Silicon macOS 15+ or recent glibc Linux (x86_64 or arm64). You need Python 3.9+ with SQLite in a standard location and `/usr/bin/curl`. Prefer a maintained Python release.

## Use npm or npx

With Node.js 18+ and npm, run this in each trusted project and [review the hooks](automatic.md).

```sh
npx @dev23/redtack init
```

For everyday use and [Codex or Claude Code](clients.md), install the command globally.

```sh
npm i -g @dev23/redtack
redtack doctor
```

The npm launcher has no package dependencies or postinstall script. The first invocation calls the [release installer](../install.sh), which checks the archive's SHA-256 and executable. It caches the runtime under `~/.local/share/redtack/npm` for later use, including when you run with npx. The demo database is temporary. Your own database lives separately.

If `redtack` is missing after installation, check that `$(npm prefix -g)/bin` is on your PATH. If you have both the standalone and npm versions, check the active one with `command -v redtack`.

Run `redtack disable` at each enrolled root first. Use `npm uninstall -g @dev23/redtack` to remove the global npm command. Disconnect clients and stop any scheduled job before removing a cached runtime. Generated configurations may reference it directly. Keep the parent data directory.

## Install without Node

```sh
curl -fsSL https://raw.githubusercontent.com/Dev-Kalavadia/redtack/v0.5.0/install.sh | sh
"$HOME/.local/bin/redtack" doctor
"$HOME/.local/bin/redtack" demo
```

The installer fetches the archive for your CPU, compares its SHA-256 digest to the accompanying release file and tests the executable. These checks detect incomplete or changed downloads. Both files come from the same GitHub release, so trust in the publisher is still required.

The demo uses disposable synthetic data. Installation doesn't register services, edit shell profiles or change assistant settings. To type just `redtack` in the current shell, run `export PATH="$HOME/.local/bin:$PATH"`. Add that line to your shell startup file if needed.

## Review first or install offline

You can [inspect the installer](../install.sh) before running it. Download `install.sh` from the v0.5.0 source and the matching pair from the [release assets](https://github.com/Dev-Kalavadia/redtack/releases/tag/v0.5.0).

| Host | Archive |
| --- | --- |
| macOS arm64 | `redtack-v0.5.0-macos-arm64.tar.gz` |
| Linux x86_64 | `redtack-v0.5.0-linux-x86_64.tar.gz` |
| Linux arm64 | `redtack-v0.5.0-linux-arm64.tar.gz` |

Also download the file with `.sha256` appended to the archive name. From the directory containing all three files, run the following command.

```sh
sh install.sh --from-dir "$PWD"
```

Pass `--prefix /absolute/private/path` to install under a different base directory. This changes the executable and runtime locations. The database location is selected separately using the CLI's global `--db` option.

## Build from source

Use [Blood 0.0.27](https://github.com/anomalyco/blood/releases/tag/v0.0.27) and its required C toolchain, Make and Python 3.9+. Build on the system that will run the binary. A binary built against newer glibc may require rebuilding on older Linux systems.

```sh
git clone https://github.com/Dev-Kalavadia/redtack.git
cd redtack
make
make test
./redtack demo
```

For an install from that checkout, package the native build and run the installer locally.

```sh
sh scripts/package.sh
sh install.sh --from-dir "$PWD/dist"
```

The installer looks for Python in `/opt/homebrew/bin`, `/usr/local/bin` and `/usr/bin`. It pins the selected absolute interpreter path for desktop clients. If you use a custom Python installation, run the source checkout directly.

## Upgrade or uninstall

Keep the same database path across your clients. An explicit `--db` takes priority. If you already have a scheduled consolidation job, stop it before enabling a replacement. Installing RedTack leaves your settings and databases untouched.

For the standalone installer the default launcher is `~/.local/bin/redtack`. It points to the validated runtime under `~/.local/share/redtack/releases/v0.5.0`. [Configure your clients](clients.md) using the stable launcher. When upgrading, run the new tagged installer and restart any clients. An unrelated executable or a modified same-version directory stops the install. Inspect the conflicting path and choose another prefix if needed.

To uninstall, disconnect your MCP clients and [stop any scheduled job](scheduling.md) first. Check where the launcher points with `ls -l "$HOME/.local/bin/redtack"`. If it points to the expected release, remove that symlink and the corresponding version directory only. Keep the rest of `~/.local/share/redtack` intact. It may contain your database.
