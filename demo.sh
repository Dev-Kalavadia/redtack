#!/bin/sh
# Fully isolated, disposable two-scope demo.
set -eu
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -f "$tmp/demo.sqlite" "$tmp/demo.sqlite.lock" "$tmp/demo.sqlite-journal"; rmdir "$tmp"' EXIT
demo_memory() {
    ./redtack --db "$tmp/demo.sqlite" "$@"
}
echo "Both projects start on npm"
demo_memory remember installer npm --scope shop/main
demo_memory remember installer npm --scope shop/legacy
echo "A user suggests pnpm. An assistant repeats npm."
demo_memory import examples/import/chatgpt.json --scope shop/main --apply
demo_memory consolidate
demo_memory pending --scope shop/main
echo "Approve the synthetic change for main"
demo_memory approve 1 --scope shop/main
demo_memory verify
echo "Main"
demo_memory recall --scope shop/main
echo "Legacy"
demo_memory recall --scope shop/legacy
