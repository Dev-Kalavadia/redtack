"""Conservative, local capture for direct UserPromptSubmit events only.

This path never reads conversation history, parses arbitrary prose or runs a model.
Every sentence must match, and every stored value comes from a closed vocabulary.
"""

import re
from dataclasses import dataclass

from . import ingest
from .store import digest, name

# Keep one canonical value across clients, spelling variants and sentence forms.
_CHOICES = {
    "installer": ("npm", "pnpm", "yarn", "bun", "pip", "uv", "poetry"),
    "database": ("PostgreSQL", "MySQL", "SQLite", "MongoDB", "Supabase", "Convex", "MariaDB"),
    "language": ("Python", "TypeScript", "JavaScript", "Swift", "Rust", "Go", "Blood", "Kotlin"),
    "framework": ("Next.js", "React", "React Native", "Vue", "Svelte", "Django", "FastAPI", "Expo"),
    "runtime": ("Node.js", "Deno"),
    "test-runner": ("Jest", "Vitest", "pytest", "Playwright", "Mocha"),
    "formatter": ("Prettier", "Black"),
    "linter": ("ESLint", "Ruff"),
    "indentation": ("tabs", "spaces", "2 spaces", "4 spaces"),
    "quotes": ("single", "double"),
    "theme": ("dark", "light"),
}
_TERMS = {v.lower(): (k, v) for k, values in _CHOICES.items() for v in values}
_TERMS.update(
    {
        "postgres": ("database", "PostgreSQL"),
        "node": ("runtime", "Node.js"),
        "nextjs": ("framework", "Next.js"),
        "single quotes": ("quotes", "single"),
        "double quotes": ("quotes", "double"),
        "dark mode": ("theme", "dark"),
        "light mode": ("theme", "light"),
        "two spaces": ("indentation", "2 spaces"),
        "four spaces": ("indentation", "4 spaces"),
    }
)
_CATEGORIES = {k: k for k in _CHOICES}
_CATEGORIES.update(
    {
        "package manager": "installer",
        "db": "database",
        "test runner": "test-runner",
        "testing": "test-runner",
        "linting": "linter",
        "formatting": "formatter",
    }
)
_VERB = re.compile(
    r"(?:(?P<verb>(?:i|we) (?:use|prefer|chose|decided to use|should use|might use)"
    r"|we are using|let's use|use)|"
    r"(?:we are switching|we're switching|we switched|switch)(?: from (?P<old>.+?))? to)"
    r" (?P<term>.+?)(?: (?:for|as) (?P<target>.+))?"
)
_FIELD = re.compile(r"(?:our |the )?(.+?) (?:is|=) (.+)")


@dataclass(frozen=True)
class _Choice:
    key: str
    value: str
    quote: str
    tentative: bool


def _parse(sentence):
    plain = sentence.lower().replace("’", "'")
    field = _FIELD.fullmatch(plain)
    tentative = False
    previous = None
    if field:
        target, term = field.groups()
        quote = sentence[slice(*field.span(2))]
    else:
        m = _VERB.fullmatch(plain)
        if not m:
            return None
        verb, previous, term, target = m.groups()
        if target in ("this project", "this repo", "this repository", "this codebase"):
            target = None
        elif target:
            target = re.sub(r"^(?:the|our) ", "", target)
        tentative = verb in (
            "we should use",
            "i should use",
            "we might use",
            "i might use",
            "let's use",
        )
        quote = sentence[slice(*m.span("term"))]
    choice = _TERMS.get(term)
    if not choice or (target and _CATEGORIES.get(target) != choice[0]):
        return None
    if not target and term in ("single", "double", "dark", "light", "black", "go"):
        return None
    if previous and _TERMS.get(previous, (None,))[0] != choice[0]:
        return None
    return _Choice(*choice, quote, tentative)


def _extract(prompt):
    if not isinstance(prompt, str) or not 0 < len(prompt) <= 512:
        return []
    if not prompt.replace("’", "'").isascii() or ingest.looks_sensitive(prompt):
        return []
    sentences = re.split(r"[.!] +|[.!]?\n", prompt.rstrip(" "))
    if len(sentences) > 4:
        return []
    choices = []
    for sentence in sentences:
        choice = _parse(re.sub(r"[.!]$", "", sentence))
        if not choice:
            return []  # A pasted example, quotation or later caveat invalidates the entire event.
        choices.append(choice)
    return choices


def _save(store, scope, choice, client, review):
    # Keep the established spelling if a client already uses e.g. package_manager or db.
    aliases = [alias.replace("-", " ") for alias, key in _CATEGORIES.items() if key == choice.key]
    keys = store.all(
        """SELECT key FROM (SELECT key FROM live WHERE scope=?
        UNION SELECT key FROM proposals WHERE scope=? AND status IN ('pending','rejected'))
        WHERE lower(replace(replace(key, '_', ' '), '-', ' ')) IN ("""
        + ",".join("?" for _ in aliases)
        + ") LIMIT 2",
        scope,
        scope,
        *aliases,
    )
    if len(keys) > 1:
        return "ignored"  # Existing aliases disagree about which key is authoritative.
    key = keys[0]["key"] if keys else choice.key
    value = choice.value
    pair = (scope, key)
    eid = digest("live", choice.key, value)
    if store.one("SELECT 1 FROM tombstones WHERE scope=? AND id=?", scope, eid):
        return "ignored"
    current = store.latest(*pair)
    if current and _TERMS.get(current["value"].lower()) == (choice.key, value):
        return "ignored"
    equivalents = [t for t, pair_value in _TERMS.items() if pair_value == (choice.key, value)]
    if store.one(
        """SELECT 1 FROM proposals WHERE scope=? AND key=? AND base IS ?
        AND status IN ('pending','rejected') AND lower(value) IN ("""
        + ",".join("?" for _ in equivalents)
        + ")",
        *pair,
        current["revision"] if current else None,
        *equivalents,
    ):
        return "ignored"
    # Never resolve a contested key automatically, even if no value has been approved yet.
    review = (
        review
        or current
        or store.one("SELECT 1 FROM proposals WHERE scope=? AND key=? AND status='pending'", *pair)
    )
    source = "live:" + client
    # Keep only the choice span, never the prompt. Live evidence has already been processed.
    store.db.execute(
        """INSERT OR IGNORE INTO evidence(scope,id,text,role,source,rules_done,model_done)
        VALUES(?,?,?,'user',?,1,1)""",
        (scope, eid, choice.quote, source),
    )
    if review:
        evidence = store.one("SELECT text,source FROM evidence WHERE scope=? AND id=?", scope, eid)
        proposal = store._propose(scope, key, value, evidence["source"], eid, evidence["text"])
        return "pending" if proposal["status"] == "pending" else "ignored"
    store.db.execute("INSERT INTO support VALUES(?,?,?)", (*pair, eid))
    kind = "preference" if choice.key in ("quotes", "indentation", "theme") else "decision"
    store._remember(scope, key, value, source, kind, None)
    return "pinned"


def capture(store, scope, prompt, client):
    """Apply one opt-in prompt event atomically. Return counters only, never prompt content."""
    name(scope)
    if client not in ("codex", "claude"):
        raise ValueError("Unsupported prompt client")
    choices = _extract(prompt)
    counts = {"pinned": 0, "pending": 0, "ignored": int(not choices)}
    if choices:
        with store.transaction():
            store._verify(scope)
            for choice in choices:
                rivals = any(c.key == choice.key and c.value != choice.value for c in choices)
                outcome = _save(store, scope, choice, client, rivals or choice.tentative)
                counts[outcome] += 1
    return counts
