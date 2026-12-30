#!/bin/sh
# Test the npm package against the local release artifacts, even before publishing.
set -eu
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export HOME="$work/isolated home"
export npm_config_cache="$work/cache"
mkdir -p "$HOME"
archive=$(npm pack --offline --silent --pack-destination "$work")
npm install --offline --global --ignore-scripts --prefix "$work/npm" "$work/$archive"
# Seed the same cache used by the launcher without relying on a network or a tag.
sh install.sh --prefix "$HOME/.local/share/redtack/npm" --from-dir "$PWD/dist"
cd "$work"
"$work/npm/bin/redtack" doctor
npx --offline --yes --package="file:$work/$archive" redtack demo
# MCP stdout must contain just the JSON-RPC messages. Check the registration path
# is stable even when the client will be launched outside npm's PATH.
"$work/npm/bin/redtack" config --client claude --scope shop/main |
  python3 -c 'import json,sys,os
entry=json.load(sys.stdin)["mcpServers"]["redtack"]
assert os.access(entry["command"], os.X_OK)
assert entry["args"][-2:] == ["--scope", "shop/main"]'
echo '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"npm-test","version":"1"}}}' |
  "$work/npm/bin/redtack" serve --scope shop/main |
  python3 -c 'import json,sys
assert json.load(sys.stdin)["result"]["serverInfo"]["name"] == "redtack"'
# A disposable project with isolated client homes. Test the actual npm launcher
# plus the stable registered executable, with no real scheduler or API calls.
export CODEX_HOME="$HOME/.codex" CLAUDE_CONFIG_DIR="$HOME/.claude"
mkdir project
cd project
rt="$work/npm/bin/redtack"
"$rt" init --client codex --client claude --no-schedule
python3 - <<'PY'
from pathlib import Path
import json, os, shlex, subprocess

def event(path, name, **fields):
    item = json.loads(path.read_text())["hooks"][name][0]["hooks"][0]
    payload = dict(cwd=os.getcwd(), hook_event_name=name, **fields)
    return subprocess.check_output(shlex.split(item["command"]), text=True, input=json.dumps(payload))

event(Path.home()/".claude/settings.json", "UserPromptSubmit", prompt="We use pnpm for this project.")
reply = event(Path.home()/".codex/hooks.json", "SessionStart")
assert "pnpm" in json.loads(reply)["hookSpecificOutput"]["additionalContext"]
PY
"$rt" disable
