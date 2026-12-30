#!/bin/sh
# Local research demo only. Use synthetic TSV data, never untrusted transcripts.
set -eu
umask 077
if [ "$#" -ne 3 ] || [ -z "$2" ]; then
    echo "usage: snapshot.sh INPUT.tsv SCOPE OUTPUT_DIR" >&2
    exit 2
fi
binary="$(dirname "$0")/review"
input=$1
scope=$2
dir=$3
mkdir -p "$dir"
if ! mkdir "$dir/.running"; then
    echo "Cannot acquire output lock" >&2
    exit 1
fi
tmp="$dir/.running/next"
trap 'rm -f "$tmp"; rmdir "$dir/.running"' EXIT
trap 'exit 1' HUP INT TERM
if ! "$binary" "$scope" < "$input" > "$tmp"; then
    echo "Rejected batch. Existing snapshot unchanged." >&2
    exit 1
fi
if [ -f "$dir/context.txt" ] && cmp -s "$dir/context.txt" "$tmp"; then
    echo "Unchanged"
else
    mv -f "$tmp" "$dir/context.txt"
    echo "Updated"
fi
