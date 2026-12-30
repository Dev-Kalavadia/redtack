#!/bin/sh
set -eu
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -f "$work/context.txt" "$work/expected"; rmdir "$work"' EXIT
printf '%s\n' 'shop/main | installer = pnpm [h4]' > "$work/expected"
./snapshot.sh examples/night.tsv shop/main "$work"
cmp "$work/expected" "$work/context.txt"
./snapshot.sh examples/night.tsv shop/main "$work" | grep -x Unchanged
if ./snapshot.sh examples/regression.tsv shop/main "$work"; then
    echo "Unexpectedly accepted a stale decision" >&2
    exit 1
fi
cmp "$work/expected" "$work/context.txt"
echo "PASS: rejection preserved the previous snapshot"
