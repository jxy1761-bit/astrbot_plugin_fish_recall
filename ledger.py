"""Bounded, local evidence for conversations, accounts and verified milestones."""

import hashlib
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime

ZONE = None
SCHEMA = """
CREATE TABLE IF NOT EXISTS revisions(
 scope TEXT, uid TEXT, stamp REAL, disputed TEXT, challenge TEXT, note TEXT,
 PRIMARY KEY(scope,uid));
CREATE INDEX IF NOT EXISTS disputes ON revisions(scope,stamp DESC);
"""


def scope(umo, cid, persona):
    """Bind observations to an exact channel, conversation and persona."""
    if not (umo and cid and persona):
        return None
    return hashlib.sha256(json.dumps([umo, cid, persona]).encode()).hexdigest()


def read(path):
    """Open an existing database, without creating a new one."""
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.3)


def date(at):
    """Resolve calendar references in the configured time zone."""
    return datetime.fromtimestamp(at, ZONE).strftime("%Y-%m-%d %H:%M")


def terms(text):
    """Extract terms solely for retrieval, never for deciding truth or blame."""
    return {
        s[i : i + 2]
        for s in re.findall(r"[\w]+", text.lower())
        for i in range(len(s) - 1)
    }


def revise(path, bucket, mid, at, incoming, dispute):
    """Persist an exact correction independently of the turn, once per message."""
    if (
        not bucket
        or not mid
        or len(dispute) != 2
        or not all(isinstance(s, str) and s for s in dispute)
        or dispute[1] not in incoming
    ):
        return
    uid = hashlib.sha256(str(mid).encode()).hexdigest()
    with closing(sqlite3.connect(path, timeout=2)) as db, db:
        db.executescript(SCHEMA)
        db.execute(
            """INSERT OR IGNORE INTO revisions
            SELECT ?,?,?,?,?,? WHERE EXISTS (
                SELECT 1 FROM records WHERE kind='我的原话' AND NOT hidden AND instr(body,?) > 0
            )""",
            (bucket, uid, at, *dispute, "", dispute[0]),
        )
