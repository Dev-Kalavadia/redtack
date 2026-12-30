"""SQLite persistence. A write and the Blood-checked projection commit together."""

import base64
import hashlib
import json
import os
import re
import sqlite3
import subprocess
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import ingest

ENGINE = Path(__file__).resolve().parents[1] / "review"
KINDS = ("fact", "preference", "decision", "task", "procedure", "relationship", "temporary")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,79}")
FIELDS = "revision, scope, key, value, kind, source, created, expires"
SCHEMA = """
CREATE TABLE IF NOT EXISTS revisions (
 revision INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT NOT NULL, key TEXT NOT NULL,
 value TEXT NOT NULL, kind TEXT NOT NULL, source TEXT NOT NULL, created TEXT NOT NULL,
 expires TEXT, proposal INTEGER);
CREATE INDEX IF NOT EXISTS history ON revisions(scope,key,revision);
CREATE TABLE IF NOT EXISTS live (
 scope TEXT NOT NULL, key TEXT NOT NULL, revision INTEGER NOT NULL REFERENCES revisions,
 PRIMARY KEY(scope,key));
CREATE TABLE IF NOT EXISTS evidence (
 scope TEXT NOT NULL, id TEXT NOT NULL, text TEXT NOT NULL, role TEXT NOT NULL,
 source TEXT NOT NULL, rules_done INTEGER DEFAULT 0, model_done INTEGER DEFAULT 0,
 PRIMARY KEY(scope,id));
CREATE TABLE IF NOT EXISTS proposals (
 id INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
 source TEXT NOT NULL, evidence TEXT, quote TEXT, base INTEGER, created TEXT NOT NULL,
 status TEXT DEFAULT 'pending', fingerprint TEXT UNIQUE);
CREATE INDEX IF NOT EXISTS inbox ON proposals(scope,status);
CREATE TABLE IF NOT EXISTS support (
 scope TEXT, key TEXT, id TEXT, PRIMARY KEY(scope,key,id));
CREATE TABLE IF NOT EXISTS tombstones (scope TEXT, id TEXT, PRIMARY KEY(scope,id));
CREATE TABLE IF NOT EXISTS runs (
 id INTEGER PRIMARY KEY AUTOINCREMENT, started TEXT NOT NULL, slot TEXT UNIQUE,
 status TEXT NOT NULL, report TEXT);
PRAGMA user_version=1;
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def name(s):
    if not isinstance(s, str) or not NAME.fullmatch(s):
        raise ValueError("Expected a 1–80 character identifier, starting with a letter or digit")
    return s


def clean(s, limit=1024):
    if (
        not isinstance(s, str)
        or len(s) > limit
        or not s.strip()
        or not s.isprintable()
        or ingest.looks_sensitive(s)
    ):
        raise ValueError("Invalid, oversized or potentially sensitive field")
    return s.strip()


def digest(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def project(rows, candidate=None):
    """Use Blood to select current revisions or reject a proposed projection."""

    def encode(action, row):
        payload = [row[k] for k in ("value", "kind", "source", "expires")]
        encoded = base64.b64encode(json.dumps(payload, ensure_ascii=False).encode()).decode()
        return f"{action}\t{row['revision']}\t{row['scope']}\t{row['key']}\t{encoded}\n"

    batch = "".join(encode("confirm", row) for row in rows)
    if candidate is not None:
        if not candidate and rows:
            raise RuntimeError("Missing current revisions")
        batch += "".join(encode("candidate", row) for row in candidate)
    if not ENGINE.is_file():
        raise RuntimeError("Build the Blood engine first with make")
    result = subprocess.run(
        [str(ENGINE), "--project"],
        input=batch.encode(),
        capture_output=True,
        timeout=10,
        check=False,
    )
    if result.returncode:
        raise RuntimeError("Blood rejected this projection. Run verify and inspect the ledger.")
    ids = [int(x) for x in result.stdout.splitlines()]
    if len(set(ids)) != len(ids) or len(ids) != len({r["key"] for r in rows}):
        raise RuntimeError("Invalid Blood response")
    return ids


class Store:
    def __init__(self, path):
        path = Path(path).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError("Database symlinks are not supported")
        if not path.exists():
            try:
                os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            except FileExistsError:
                if path.is_symlink() or not path.is_file():
                    raise ValueError("Invalid database path")
        if path.stat().st_mode & 0o077:
            raise ValueError("Restrict database permissions to the owner (chmod 600)")
        self.db = sqlite3.connect(str(path), timeout=10, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA trusted_schema=OFF")
        self.db.execute("PRAGMA secure_delete=ON")
        version = self.one("PRAGMA user_version")[0]
        if version not in (0, 1):
            raise ValueError("Unsupported schema version")
        if not version:
            if (
                self.one("SELECT 1 FROM sqlite_master WHERE type='table'")
                and not self.one("PRAGMA user_version")[0]
            ):
                raise ValueError("Choose a new, dedicated database")
            self.db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA + "COMMIT;")

    @contextmanager
    def transaction(self, write=True):
        self.db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def one(self, sql, *args):
        return self.db.execute(sql, args).fetchone()

    def all(self, sql, *args):
        return [dict(row) for row in self.db.execute(sql, args)]

    def latest(self, scope, key):
        return self.one(
            "SELECT * FROM revisions WHERE scope=? AND key=? ORDER BY revision DESC LIMIT 1",
            scope,
            key,
        )

    def _verify(self, scope):
        # Check the materialized view against the independent revision ledger.
        rows = self.all(
            """SELECT * FROM revisions WHERE revision IN
            (SELECT max(revision) FROM revisions WHERE scope=? GROUP BY key) ORDER BY key""",
            scope,
        )
        live = self.all(
            """SELECT r.* FROM live l JOIN revisions r ON l.revision=r.revision
            AND r.scope=l.scope AND r.key=l.key WHERE l.scope=? ORDER BY l.key""",
            scope,
        )
        if (
            len(rows) != len(live)
            or len(live) != self.one("SELECT count(*) FROM live WHERE scope=?", scope)[0]
        ):
            raise RuntimeError("Snapshot inconsistent with history")
        for i in range(0, len(rows), 32):
            project(rows[i : i + 32], live[i : i + 32])
        return len(rows)

    def verify(self):
        with self.transaction(False):
            scopes = self.all("SELECT scope FROM revisions UNION SELECT scope FROM live")
            return {s["scope"]: self._verify(s["scope"]) for s in scopes}

    def _remember(self, scope, key, value, source, kind, expires, proposal=None):
        scope, key, value, source = name(scope), name(key), clean(value), clean(source, 160)
        if ingest.looks_sensitive(key + "=" + value):
            raise ValueError("Potential credential rejected")
        if kind not in KINDS:
            raise ValueError("Invalid memory kind")
        if expires is not None:
            dt = datetime.fromisoformat(expires.replace("Z", "+00:00"))
            if dt.tzinfo is None or dt <= datetime.now(timezone.utc):
                raise ValueError("Expiration must be in the future with an explicit time zone")
            expires = dt.astimezone(timezone.utc).isoformat(timespec="microseconds")
        old = self.latest(scope, key)
        if old and (old["value"], old["kind"], old["expires"]) == (value, kind, expires):
            return {"status": "unchanged", "revision": old["revision"]}
        rev = self.db.execute(
            """INSERT INTO revisions(scope,key,value,kind,source,created,expires,proposal)
            VALUES(?,?,?,?,?,?,?,?)""",
            (scope, key, value, kind, source, now(), expires, proposal),
        ).lastrowid
        current = self.latest(scope, key)
        selected = project([old, current] if old else [current])
        if selected != [rev]:
            raise RuntimeError("Correction rejected")
        self.db.execute("INSERT OR REPLACE INTO live VALUES(?,?,?)", (scope, key, selected[0]))
        return {
            "status": "corrected" if old else "added",
            "revision": rev,
            "previous": old["revision"] if old else None,
        }

    def remember(self, scope, key, value, source="human", kind="fact", expires=None):
        with self.transaction():
            return self._remember(scope, key, value, source, kind, expires)

    def recall(self, scope, query="", limit=10):
        if not 1 <= limit <= 30 or len(query) > 256:
            raise ValueError("Invalid search parameters")
        terms = query.casefold().split()
        with self.transaction(False):
            self._verify(name(scope))
            records = self.all(
                """SELECT r.key,r.value,r.revision,r.kind,r.source,r.expires
                FROM live l JOIN revisions r ON r.revision=l.revision
                WHERE l.scope=? AND r.scope=l.scope AND r.key=l.key
                AND (r.expires IS NULL OR r.expires>?) ORDER BY r.revision DESC""",
                scope,
                now(),
            )
        results = [
            r for r in records if all(t in (r["key"] + " " + r["value"]).casefold() for t in terms)
        ]
        results.sort(key=lambda r: r["key"].casefold() != query.casefold())
        return results[:limit]

    def explain(self, scope, key):
        with self.transaction(False):
            self._verify(name(scope))
            history = self.all(
                f"""SELECT {FIELDS} FROM revisions WHERE scope=? AND key=?
                ORDER BY revision DESC LIMIT 30""",
                scope,
                name(key),
            )
            live = history and (not history[0]["expires"] or history[0]["expires"] > now())
            return {"current": history[0] if live else None, "history": history}

    def restore(self, scope, revision):
        with self.transaction():
            row = self.one(
                "SELECT * FROM revisions WHERE scope=? AND revision=?", name(scope), revision
            )
            if not row:
                raise ValueError("No such revision in this scope")
            return self._remember(
                scope, row["key"], row["value"], f"restore:{revision}", row["kind"], row["expires"]
            )

    def _propose(self, scope, key, value, source, evidence=None, quote=None):
        scope, key, value, source = name(scope), name(key), clean(value), clean(source, 160)
        if ingest.looks_sensitive(key + "=" + value):
            raise ValueError("Potential credential rejected")
        current = self.latest(scope, key)
        if evidence:
            self.db.execute("INSERT OR IGNORE INTO support VALUES(?,?,?)", (scope, key, evidence))
        base = current["revision"] if current else None
        if current and current["value"] == value:
            return {"status": "unchanged", "id": None}
        fingerprint = digest(scope, key, value, base, evidence)
        prior = self.one("SELECT id,status FROM proposals WHERE fingerprint=?", fingerprint)
        if prior:
            return {"status": "duplicate", "id": prior["id"]}
        pid = self.db.execute(
            """INSERT INTO proposals(scope,key,value,source,evidence,quote,base,
            created,fingerprint) VALUES(?,?,?,?,?,?,?,?,?)""",
            (scope, key, value, source, evidence, quote, base, now(), fingerprint),
        ).lastrowid
        return {"status": "pending", "id": pid}

    def propose(self, scope, key, value, source):
        with self.transaction():
            return self._propose(scope, key, value, "agent:" + clean(source, 160)[:154])

    def pending(self, scope):
        return self.all(
            """SELECT p.id,p.key,p.value,p.source,p.quote,p.base,r.value AS current,
            (p.base IS NOT l.revision) AS stale FROM proposals p
            LEFT JOIN live l ON l.scope=p.scope AND l.key=p.key
            LEFT JOIN revisions r ON l.revision=r.revision AND r.scope=p.scope AND r.key=p.key
            WHERE p.scope=? AND p.status='pending' ORDER BY p.id LIMIT 100""",
            name(scope),
        )

    def decide(self, scope, pid, approve):
        with self.transaction():
            p = self.one(
                "SELECT * FROM proposals WHERE scope=? AND id=? AND status='pending'",
                name(scope),
                pid,
            )
            if not p:
                raise ValueError("Unknown or closed proposal")
            result = {"status": "rejected", "id": pid}
            if approve:
                old = self.latest(scope, p["key"])
                if p["base"] != (old["revision"] if old else None):
                    raise ValueError("Stale proposal. Reject it and review the current decision.")
                if p["evidence"]:
                    ev = self.one(
                        "SELECT text FROM evidence WHERE scope=? AND id=?", scope, p["evidence"]
                    )
                    if not ev or not p["quote"] or p["quote"] not in ev["text"]:
                        raise ValueError("Evidence changed")
                result = self._remember(
                    scope,
                    p["key"],
                    p["value"],
                    p["source"],
                    old["kind"] if old else "fact",
                    old["expires"] if old else None,
                    pid,
                )
            self.db.execute(
                "UPDATE proposals SET status=? WHERE id=?",
                ("approved" if approve else "rejected", pid),
            )
            return result

    def _purge(self, scope, eid):
        self.db.execute("INSERT OR IGNORE INTO tombstones VALUES(?,?)", (scope, eid))
        self.db.execute("DELETE FROM evidence WHERE scope=? AND id=?", (scope, eid))
        self.db.execute("DELETE FROM support WHERE scope=? AND id=?", (scope, eid))
        self.db.execute("DELETE FROM proposals WHERE scope=? AND evidence=?", (scope, eid))

    def purge(self, scope, eid):
        with self.transaction():
            if not self.one("SELECT 1 FROM evidence WHERE scope=? AND id=?", name(scope), eid):
                raise ValueError("Unknown source")
            self._purge(scope, eid)
            return {"status": "source removed", "approved_memories_retained": True}

    def forget(self, scope, key):
        with self.transaction():
            pair = (name(scope), name(key))
            ids = [
                r["id"] for r in self.all("SELECT id FROM support WHERE scope=? AND key=?", *pair)
            ]
            for eid in ids:
                self._purge(scope, eid)
            for table in ("live", "revisions", "proposals"):
                self.db.execute(f"DELETE FROM {table} WHERE scope=? AND key=?", pair)
            return {"status": "forgotten", "linked_sources_removed": len(ids)}

    def ingest_sources(self, scope, records):
        name(scope)
        added = 0
        with self.transaction():
            for r in records:
                if r["role"] not in ("user", "note"):
                    continue
                rules = ingest.extract_rules(r["text"])
                for rule in rules:
                    clean(rule["value"])
                if self.one("SELECT 1 FROM tombstones WHERE scope=? AND id=?", scope, r["id"]):
                    continue
                added += self.db.execute(
                    """INSERT OR IGNORE INTO evidence(scope,id,text,role,source)
                    VALUES(?,?,?,?,?)""",
                    (scope, r["id"], r["text"], r["role"], r["source"]),
                ).rowcount
                for rule in rules:
                    self.db.execute(
                        "INSERT OR IGNORE INTO support VALUES(?,?,?)", (scope, rule["key"], r["id"])
                    )
        return {"added": added, "skipped": len(records) - added}
