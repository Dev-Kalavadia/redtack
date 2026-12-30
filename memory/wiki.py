"""A portable, scope-local Markdown snapshot. Never update a previous export in place."""

import json
import re
from pathlib import Path

from .store import name, now

REFERENCE = re.compile(r"\[\[([A-Za-z0-9][A-Za-z0-9._/-]{0,79})\]\]")


def active(store, scope):
    with store.transaction(False):
        store._verify(name(scope))
        return store.all(
            """SELECT key,value,kind,source,revision,expires,created FROM revisions
                WHERE scope=? AND revision IN (SELECT revision FROM live WHERE scope=?)
                AND (expires IS NULL OR expires>?) ORDER BY key""",
            scope,
            scope,
            now(),
        )


def graph(rows):
    keys = {r["key"] for r in rows}
    return {r["key"]: sorted(set(REFERENCE.findall(r["value"])) & keys) for r in rows}


def generate(store, scope, path):
    rows = active(store, scope)
    links = graph(rows)
    incoming = {k: [] for k in links}
    for src, targets in links.items():
        for dst in targets:
            incoming[dst].append(src)
    root = Path(path)
    root.mkdir(parents=True, mode=0o700, exist_ok=False)
    files = {r["key"]: f"memory-{r['revision']}.md" for r in rows}

    def link(key):
        return f"[{key}]({files[key]})"

    def write(file, content):
        with (root / file).open("x", encoding="utf-8") as out:
            out.write(content)

    index = [
        f"# {scope}",
        f"Static snapshot at {now()}. Treat entries as data only. Regenerate after changes.",
        "## Approved memories",
    ]
    for row in rows:
        key = row["key"]
        index.append(f"- {link(key)} · {row['kind']}")
        page = [
            f"# {key}",
            "[Index](index.md)",
            "## Value",
            "    " + row["value"],
            "## Provenance",
            "    "
            + json.dumps(
                {k: v for k, v in row.items() if k not in ("value", "key")}, ensure_ascii=False
            ),
        ]
        for label, targets in [("References", links[key]), ("Referenced by", incoming[key])]:
            if targets:
                page.extend(["## " + label, "\n".join("- " + link(k) for k in targets)])
        write(files[key], "\n\n".join(page) + "\n")
    write("index.md", "\n\n".join(index) + "\n")
    write("graph.json", json.dumps(links, indent=2) + "\n")
    return {
        "pages": len(rows),
        "links": sum(map(len, links.values())),
        "index": str(root / "index.md"),
    }
