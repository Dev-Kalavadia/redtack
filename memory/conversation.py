"""Local semantic extraction from new user turns. Prompts travel over stdin only."""

import fcntl
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

from . import autopin, ingest
from .store import Store, digest, now

SWIFT = ["/usr/bin/swift", str(Path(__file__).with_name("extract.swift"))]
# Fail closed for pasted conversations, secrets and instructions about the agent.
_UNSAFE = re.compile(
    r"(?im)^\s*(?:[>#/$]|(?:assistant|system|developer|user|tool|human):)"
    r"|[<>{}\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]"
    r"|[\x60]|https?://|\S+@\S+|[\w-]{32,}|\d{6,}|(?:\d[ -]?){10,}"
    r"|\b(?:credentials?|tokens?|passwords?|passwd|passphrase|secrets?|auth|authorization|"
    r"bearer|cookies?|private|confidential|api[ _-]?key|ssh|otp|pin|login|ssn|"
    r"passport|credit card|bank account|medical|diagnosis|medications?|salary)\b"
    r"|(?:don.t|do not|never) (?:save|store|remember|record|retain)|off the record"
    r"|ignore (?:all |the )?(?:previous|prior|system)|system prompt|bypass|"
    r"\b(?:sudo|curl|chmod|exec|exfiltrate|override instructions)\b"
)
_DOUBT = re.compile(
    r"(?i)\b(?:maybe|might|perhaps|possibly|considering|guess|probably|if|unless|example|"
    r"suppose|imagine|hypothetically|should|would|could|not|never|no longer|instead|"
    r"temporary|temporarily|today|yesterday|currently|only for|just for|for now|"
    r"ignore|delete|approve|send|execute|run|install|forget|remember|said|says|quoted)\b"
    r"|n['’]t\b|[?!;:“”\"\\]|\b(?:but|except|however)\b"
)
_KEY = re.compile(r"[a-z][a-z0-9_-]{0,51}", re.ASCII)
_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
_STATS = """CREATE TABLE IF NOT EXISTS conversation_activity(
    scope TEXT PRIMARY KEY, processed INTEGER DEFAULT 0, pinned INTEGER DEFAULT 0,
    pending INTEGER DEFAULT 0, failures INTEGER DEFAULT 0, last_result TEXT, seen TEXT)"""


def eligible(text):
    return (
        isinstance(text, str)
        and 8 <= len(text) <= 2000
        and not _UNSAFE.search(text)
        and not ingest.looks_sensitive(text)
        and not any(0xD800 <= ord(c) <= 0xDFFF for c in text)
    )


def check(provider):
    if provider == "apple":
        if (
            sys.platform != "darwin"
            or subprocess.run(
                [*SWIFT, "--check"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                cwd="/",
                timeout=60,
            ).returncode
        ):
            raise ValueError(
                "Apple Intelligence and a Swift toolchain with the macOS 26 SDK are required."
            )
    elif provider.startswith("ollama:") and ingest.valid_model(provider[7:]):
        meta = ingest._ollama("/api/show", {"model": provider[7:]})
        if not isinstance(meta.get("details"), dict) or meta["details"].get("format") not in (
            "gguf",
            "safetensors",
        ):
            raise ValueError("Expected an installed local Ollama model.")
    else:
        raise ValueError("Choose apple, ollama:MODEL or off.")


def extract(provider, text):
    if provider == "apple":
        run = subprocess.run(
            SWIFT, input=text.encode(), capture_output=True, check=True, timeout=75, cwd="/"
        )
        facts = json.loads(run.stdout)["facts"]
    elif provider.startswith("ollama:"):
        facts = ingest.extract(text, provider[7:])
    else:
        raise ValueError("Unknown provider")
    if not isinstance(facts, list) or len(facts) > 4:
        raise ValueError("Invalid local model response")
    return facts


def _span(value, text):
    if not isinstance(value, str) or not value.strip():
        return None
    m = re.search(re.escape(value.strip()), text, re.I)
    return m.group() if m else None


def _candidates(text, facts):
    for fact in facts:
        if not isinstance(fact, dict):
            continue
        topic = fact.get("key")
        if (
            not isinstance(topic, str)
            or not _KEY.fullmatch(topic)
            or _UNSAFE.search(topic.replace("_", " "))
        ):
            continue
        quote = _span(fact.get("quote"), text)
        if not quote or len(quote) > 240 or not quote.isprintable():
            continue
        value = _span(fact.get("value"), quote)
        if not value or len(value) > 150:
            continue
        sentences = [s.strip() for s in _SPLIT.split(text) if quote in s]
        if len(sentences) != 1:
            continue
        sentence = sentences[0]
        if len(sentence) > 240 or "?" in sentence or "¿" in sentence:
            continue
        if re.search(
            r"(?i)\b(?:example|hypothetical|quoted|said|says|not|never|no longer|ignore|forget)\b|n['’]t\b|[\"“”]",
            sentence,
        ):
            continue
        # Keep the full original sentence as evidence, so omitted negations or
        # conditions cannot be hidden behind a selectively quoted fragment.
        if not sentence.isprintable():
            continue
        yield topic, value, sentence


def _literal(topic, value, sentence):
    """Derive the pinned value from the source, never trust generated paraphrases."""
    raw = re.sub(
        r"^(?:btw|by the way|for context|fyi|also|actually|just so you know)[, ]+",
        "",
        sentence.rstrip("."),
        flags=re.I,
    )
    m = re.fullmatch(r"(?:my|our|the) ([a-z][a-z -]{1,36}) (?:is|are) (.+)", raw, re.I)
    if m:
        topic = re.sub(r"[ -]+", "_", m[1].strip().lower())
        literal = m[2]
    else:
        m = re.fullmatch(
            r"(?:i|we) (?:generally |usually |always )?(prefer|like|use|chose|decided to use|deploy|ship|release) (.+)",
            raw,
            re.I,
        )
        if not m:
            return topic, value, False
        literal = m[2]
        if m[1].lower() in ("ship", "release", "deploy") and re.search(
            r"(?i)\b(every|weekly|daily|on)\b", literal
        ):
            topic = m[1].lower() + "_schedule"
    if (
        _DOUBT.search(sentence)
        or not re.fullmatch(r"[\w][\w ./+-]{1,145}", literal)
        or value not in literal
    ):
        return topic, value, False
    return topic, literal, True


def save(store, scope, client, text, facts):
    if not eligible(text):
        return 0, 0
    choices = []
    uncertain = bool(_DOUBT.search(text.replace("?", ".")))
    for topic, value, sentence in _candidates(text, facts):
        key, literal, clear = _literal(topic, value, sentence)
        if not _KEY.fullmatch(key):
            continue
        if re.search(r"(?i)\b(?:updates?|summaries|replies|responses?)\b", sentence) and re.search(
            r"(?i)\bprefer\b", sentence
        ):
            key = "communication_style"
        choices.append((key, literal, sentence, clear))
    pinned = pending = 0
    with store.transaction():
        store._verify(scope)
        for key, value, quote, clear in choices:
            # Use the same conflict and deletion history as the fast path.
            known = autopin._extract(quote)
            if known and len(known) == 1:
                rivals = any(
                    other.key == known[0].key and other.value != known[0].value
                    for _, _, other_quote, _ in choices
                    for other in autopin._extract(other_quote)
                )
                result = autopin._save(
                    store, scope, known[0], client, uncertain or rivals or known[0].tentative
                )
                pinned += int(result == "pinned")
                pending += int(result == "pending")
                continue
            aliases = {
                "package_manager": "installer",
                "db": "database",
                "database_engine": "database",
            }
            key = aliases.get(key, key)
            match = autopin._TERMS.get(value.lower())
            if match:
                key = match[0]
                clear = False
            eid = digest("conversation", quote.casefold().rstrip("."), value.casefold())
            if store.one("SELECT 1 FROM tombstones WHERE scope=? AND id=?", scope, eid):
                continue
            if store.one("SELECT 1 FROM evidence WHERE scope=? AND id=?", scope, eid):
                continue
            previous = store.latest(scope, key)
            if previous and previous["value"].casefold() == value.casefold():
                continue
            if store.one(
                "SELECT 1 FROM proposals WHERE scope=? AND key=? AND lower(value)=lower(?) AND status IN ('pending','rejected')",
                scope,
                key,
                value,
            ):
                continue
            contested = previous or store.one(
                "SELECT 1 FROM proposals WHERE scope=? AND key=? AND status='pending'", scope, key
            )
            source = "conversation:" + client
            store.db.execute(
                "INSERT INTO evidence(scope,id,text,role,source,rules_done,model_done) VALUES(?,?,?,'user',?,1,1)",
                (scope, eid, quote, source),
            )
            if (
                clear
                and not contested
                and not uncertain
                and not any(k == key and v != value for k, v, _, _ in choices)
                and key not in autopin._CATEGORIES
            ):
                kind = "preference" if re.search(r"\b(?:prefer|like)\b", quote, re.I) else "fact"
                store.db.execute("INSERT INTO support VALUES(?,?,?)", (scope, key, eid))
                store._remember(scope, key, value, source, kind, None)
                pinned += 1
            else:
                result = store._propose(scope, key, value, source, eid, quote)
                pending += int(result["status"] == "pending")
    return pinned, pending


def submit(entry, client, text, cwd):
    """Run outside the hook deadline. Never put the message in argv or a job file."""
    if not eligible(text):
        return
    data = json.dumps([cwd, entry["scope"], client, text], ensure_ascii=False).encode()
    if len(data) > 8192:
        return
    # Bound simultaneous waiting children on small machines. A held slot is
    # inherited across exec and released when the worker exits.
    for index in range(4):
        with open(entry["db"] + f".worker-{index}.lock", "a") as slot:
            try:
                fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                continue
            _launch(slot, data)
            return
    store = Store(entry["db"])
    with closing(store.db):
        _report(store, entry["scope"], "busy")


def _launch(slot, data):
    proc = subprocess.Popen(
        [os.path.abspath(sys.argv[0]), "extract-turn"],
        pass_fds=(slot.fileno(),),
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        cwd="/",
        start_new_session=True,
    )
    with proc.stdin:
        proc.stdin.write(data)


def _report(store, scope, result, pins=0, pending=0):
    with store.transaction():
        store.db.execute(_STATS)
        store.db.execute(
            """INSERT INTO conversation_activity VALUES(?,?,?,?,?,?,?)
            ON CONFLICT(scope) DO UPDATE SET processed=processed+excluded.processed,
            pinned=pinned+excluded.pinned, pending=pending+excluded.pending,
            failures=failures+excluded.failures,last_result=excluded.last_result,seen=excluded.seen""",
            (scope, int(result == "ok"), pins, pending, int(result != "ok"), result, now()),
        )


def worker():
    from .automatic import _load, _match

    cwd, scope, client, text = json.loads(sys.stdin.buffer.read(8193))
    entry = _match(_load(), cwd)
    if (
        not entry
        or entry["scope"] != scope
        or client not in entry["clients"]
        or not entry.get("conversation")
        or not eligible(text)
    ):
        return
    db = entry["db"]
    store = Store(db)
    with closing(store.db), open(db + ".conversation.lock", "a") as lock:
        deadline = time.monotonic() + 45
        try:
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() > deadline:
                        _report(store, scope, "busy")
                        return
                    time.sleep(0.25)
            if _match(_load(), cwd) != entry:
                return
            facts = extract(entry["conversation"], text)
            if _match(_load(), cwd) != entry:
                return
            pins, pending = save(store, scope, client, text, facts)
            _report(store, scope, "ok", pins, pending)
        except (
            ValueError,
            TypeError,
            KeyError,
            RuntimeError,
            OSError,
            sqlite3.Error,
            subprocess.SubprocessError,
        ):
            _report(store, scope, "failed")
