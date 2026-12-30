"""One bounded replay per invocation. No model or network by default."""

import fcntl
import json
import re
from datetime import datetime

from . import ingest
from .store import now


def run(store, path, model=None, daily=False, after="00:00"):
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", after):
        raise ValueError("Use HH:MM for local time")
    local = datetime.now()
    if daily and local.strftime("%H:%M") < after:
        return {"status": "too early"}
    slot = local.date().isoformat() if daily else None
    with open(str(path) + ".lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"status": "busy"}
        with store.transaction():
            # An exclusive file lock makes any earlier running entry an interrupted attempt.
            store.db.execute(
                "UPDATE runs SET status='interrupted', slot=NULL WHERE status='running'"
            )
            if slot and store.one("SELECT 1 FROM runs WHERE slot=?", slot):
                return {"status": "already completed", "day": slot}
            rid = store.db.execute(
                "INSERT INTO runs(started,slot,status) VALUES(?,?,'running')", (now(), slot)
            ).lastrowid
        try:
            report = _batch(store, model, rid)
        except Exception:
            with store.transaction():
                store.db.execute("UPDATE runs SET status='failed',slot=NULL WHERE id=?", (rid,))
            raise
        return report


def _batch(store, model, rid):
    column = "model_done" if model else "rules_done"
    where = f"{column}=0 AND role IN ('user','note')"
    batch, size = [], 0
    for ev in store.all(f"SELECT * FROM evidence WHERE {where} ORDER BY rowid LIMIT 20"):
        if len(ev["text"]) + size > 16000:
            break
        size += len(ev["text"])
        items = ingest.extract(ev["text"], model) if model else ingest.extract_rules(ev["text"])
        batch.append((ev, items))

    with store.transaction():
        rules = sum(
            store._verify(row["scope"])
            for row in store.all("SELECT scope FROM revisions UNION SELECT scope FROM live")
        )
        added = conflicts = 0
        for ev, items in batch:
            pair = (ev["scope"], ev["id"])
            current = store.one("SELECT * FROM evidence WHERE scope=? AND id=?", *pair)
            if not current or dict(current) != ev:
                raise ValueError("Source changed during consolidation")
            for item in items:
                if not item["quote"] or item["quote"] not in ev["text"]:
                    raise ValueError("Missing or invalid supporting quote")
                result = store._propose(
                    ev["scope"],
                    item["key"],
                    item["value"],
                    ("model:" if model else "rule:") + ev["source"],
                    ev["id"],
                    item["quote"],
                )
                if result["status"] == "pending":
                    added += 1
                    conflicts += int(store.latest(ev["scope"], item["key"]) is not None)
            store.db.execute(f"UPDATE evidence SET {column}=1 WHERE scope=? AND id=?", pair)
        # A later human correction can make an older suggestion redundant. Close
        # exact matches only, retaining provenance and leaving disagreements open.
        reconciled = store.db.execute(
            """UPDATE proposals SET status='matched'
               WHERE status='pending' AND EXISTS (
                 SELECT 1 FROM live l JOIN revisions r ON r.revision=l.revision
                 WHERE l.scope=proposals.scope AND l.key=proposals.key
                   AND r.value=proposals.value AND (r.expires IS NULL OR r.expires>?)
               )""",
            (now(),),
        ).rowcount
        report = {
            "matched": reconciled,
            "run": rid,
            "status": "complete",
            "method": "model" if model else "rules",
            "processed": len(batch),
            "proposed": added,
            "conflicts_with_confirmed": conflicts,
            "verified": rules,
            "remaining": store.one(f"SELECT count(*) FROM evidence WHERE {where}")[0],
        }
        store.db.execute(
            "UPDATE runs SET status='complete',report=? WHERE id=?", (json.dumps(report), rid)
        )
        return report
