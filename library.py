"""Local evidence storage and optional AstrBot embedding integration."""

import asyncio
import contextvars
import math
import sqlite3
import time
from array import array
from contextlib import closing

from astrbot.api import logger

from . import book, evidence, experience, ledger, retrieval


def bounded(value, low, high, fallback):
    """Restrict numeric settings, including values provided outside WebUI."""
    if type(value) not in (int, float) or not low <= value <= high:
        return fallback
    return type(fallback)(value)


class Library:
    """Maintain one independent evidence database per scope."""

    def __init__(self, path, scope, config, provider, valid_scope):
        self.valid_scope = valid_scope
        self.path = path
        self.scope = scope
        self.memory = config.get("memory", {})
        self.embedding = config.get("embedding", {})
        self.provider = provider
        self.failed = 0
        self.skipped = 0
        self.error = ""
        self.next_probe = 0
        self.sync = None
        self.encoding = asyncio.Lock()
        self.wake = asyncio.Event()
        self.retention = bounded(self.memory.get("metrics_days"), 1, 365, 30) * 86400
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=2)) as db, db:
            db.executescript(book.DDL + ledger.SCHEMA + evidence.LIVE_SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            settings = dict(db.execute("SELECT key,value FROM binding"))
            if settings.get("identity", scope) != scope:
                raise ValueError("Unexpected memory binding")
            db.execute("INSERT OR IGNORE INTO binding VALUES('identity',?)", (scope,))
            if provider:
                provider_config = getattr(provider, "provider_config", {}) or {}
                model = provider_config.get("embedding_model") or getattr(
                    provider, "model_name", ""
                )
                dimensions = provider_config.get(
                    "embedding_dim"
                ) or provider_config.get("dimensions")
                encoder = book.digest(
                    f"{self.embedding['provider']}\0{model}\0{dimensions}"
                )
                if settings.get("encoder") != encoder:
                    db.execute("UPDATE dense SET pending=1,vec=NULL")
                    db.execute(
                        "INSERT OR REPLACE INTO binding VALUES('encoder',?)", (encoder,)
                    )
            db.execute("DELETE FROM scans WHERE at<?", (time.time() - self.retention,))

    def start(self):
        """Start the optional embedding queue only for an explicitly selected provider."""
        if self.provider is not None and self.sync is None:
            self.sync = asyncio.create_task(
                self.worker(), name="fish-recall-index", context=contextvars.Context()
            )

    async def stop(self):
        """Cancel outstanding provider work and leave pending entries on disk."""
        if self.sync:
            self.sync.cancel()
            await asyncio.gather(self.sync, return_exceptions=True)
            self.sync = None

    async def _encode(self, texts):
        async with self.encoding:
            if not await self.valid_scope(self.scope):
                raise ValueError("Embedding binding inactive")
            rows = await asyncio.wait_for(
                self.provider.get_embeddings(texts),
                timeout=bounded(self.embedding.get("timeout"), 1, 60, 5),
            )
        if len(rows) != len(texts):
            raise ValueError("Unexpected vector count")
        result = []
        for row in rows:
            if not 1 <= len(row) <= 32768:
                raise ValueError("Unexpected vector dimension")
            norm = math.sqrt(math.sumprod(row, row))
            if not math.isfinite(norm) or norm < 1e-8:
                raise ValueError("Invalid embedding")
            if result and len(row) != len(result[0]):
                raise ValueError("Inconsistent embedding dimensions")
            result.append(array("f", (value / norm for value in row)))
        self.error = ""
        return result

    async def worker(self):
        """Index bounded batches, pausing on failures while literal search remains usable."""

        def batch():
            with closing(ledger.read(self.path)) as db:
                return db.execute(
                    """SELECT d.rid,substr(group_concat(p.line,'。'),1,560) FROM dense d
                    JOIN pieces p ON d.rid=p.rid JOIN records r ON r.id=d.rid
                    WHERE d.pending=1 AND NOT r.hidden AND r.stamp<=? AND r.lane='owner' AND p.label NOT IN ('旧表述记录','已撤销措辞')
                    AND (p.expiry IS NULL OR p.expiry=0 OR p.expiry>?)
                    GROUP BY d.rid ORDER BY d.rid DESC LIMIT ?""",
                    (
                        time.time(),
                        time.time(),
                        bounded(self.embedding.get("batch_size"), 1, 32, 4),
                    ),
                ).fetchall()

        def save(rows, vectors):
            with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
                db.executemany(
                    """UPDATE dense SET vec=?,pending=0 WHERE rid=? AND pending=1
                    AND EXISTS (SELECT 1 FROM records WHERE id=dense.rid AND NOT hidden)""",
                    [
                        (v.tobytes(), rid)
                        for (rid, _), v in zip(rows, vectors, strict=True)
                    ],
                )

        while True:
            self.wake.clear()
            try:
                rows = await asyncio.to_thread(batch)
                if not rows:
                    await self.wake.wait()
                    continue
                vectors = await self._encode([text for _, text in rows])
                await asyncio.to_thread(save, rows, vectors)
                delay = bounded(self.embedding.get("interval"), 1, 300, 6)
            except Exception as exc:
                self.failed += 1
                self.error = "storage" if isinstance(exc, sqlite3.Error) else "encoder"
                delay = 120
                self.next_probe = time.monotonic() + delay
                logger.warning("Recall indexing deferred: %s", type(exc).__name__)
            await asyncio.sleep(delay)

    async def search(self, query, mid, receipts=(), days=7, explicit=False):
        """Rank active fragments, applying corrections and linked evidence.

        Args:
            query: Current private search text.
            mid: Message ID used for idempotent metrics.
            receipts: Authorized same-conversation outcomes.
            days: Upper bound on the age of receipts.
            explicit: Whether this is a direct tool request.

        Returns:
            Evidence text and locally visible IDs eligible for archiving.
        """
        start = time.monotonic()
        vec = None
        if (
            not query.strip()
            or retrieval.PRIVATE.search(query)
            or book.UNSAFE.search(query)
        ):
            return "", []
        if (
            self.provider is not None
            and start >= self.next_probe
            and not self.encoding.locked()
            and set(retrieval.terms(query)) - book.NOISE
        ):
            try:
                vec = (await self._encode([query]))[0]
            except Exception:
                self.failed += 1
                self.next_probe = time.monotonic() + 90
                self.error = "encoder"

        def collect():
            limit = (
                bounded(self.memory.get("tool_limit"), 1, 20, 6)
                if explicit
                else bounded(self.memory.get("automatic_limit"), 1, 12, 4)
            )
            local_query = query
            if not explicit and self.memory.get("continuity") is True:
                with closing(ledger.read(self.path)) as db:
                    db.execute("BEGIN")
                    local_query = experience.continue_query(
                        db, self.scope, query, time.time()
                    )
                    if book.UNSAFE.search(local_query):
                        local_query = query
            matches = book.reference(
                self.path,
                self.scope,
                local_query,
                vec if local_query == query else None,
                limit,
                explicit,
                threshold=bounded(self.embedding.get("threshold"), 0, 1, 0.64),
                cooldown=bounded(self.memory.get("cooldown"), 0, 86400, 120),
                followups=self.memory.get("followups") is True,
                details=self.memory.get("properties") is True,
                deep=self.embedding.get("deep") is True,
                accelerated=self.embedding.get("accelerated") is True,
            )
            originals = list(matches["timeline"])
            if receipts:
                try:
                    evidence.attach(
                        self.path, self.scope, matches, receipts, query, days
                    )
                except (sqlite3.Error, ValueError, TypeError) as exc:
                    self.failed += 1
                    logger.warning("Recall receipt unavailable: %s", type(exc).__name__)
            matches["timeline"].sort(key=lambda item: item["at"])
            text = book.render(
                matches,
                local_query,
                explicit,
                bounded(self.memory.get("budget"), 500, 6000, 1450),
            )
            stamp = time.time()
            values = (
                book.digest(self.scope + str(mid) + query + str(explicit)),
                stamp,
                "owner",
                matches["candidates"],
                len(originals),
                len(matches["timeline"]) - len(originals),
                matches["blocked"],
                len(matches["corrections"]),
                len(matches["timeline"]),
                int(vec is not None),
                round((time.monotonic() - start) * 1000),
                min((x["at"][:10] for x in matches["timeline"]), default=""),
                sum(x["verified"] for x in originals),
            )
            try:
                with closing(sqlite3.connect(self.path, timeout=0.5)) as db, db:
                    db.execute(
                        "INSERT OR IGNORE INTO scans VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        values,
                    )
                    db.execute(
                        "DELETE FROM scans WHERE at<? OR uid IN (SELECT uid FROM scans ORDER BY at DESC LIMIT -1 OFFSET 1000)",
                        (stamp - self.retention,),
                    )
            except sqlite3.Error:
                self.skipped += 1
            ids = [
                x["source"]
                for x in originals
                if any(
                    line.startswith(f"#{x['source']} ") for line in text.splitlines()
                )
            ]
            return text, ids

        return await asyncio.to_thread(collect)

    def snapshot(self):
        """Read numeric and timestamp metrics without loading message bodies."""
        with closing(ledger.read(self.path)) as db:
            counts = {
                "pending": db.execute(
                    "SELECT count(*) FROM dense d JOIN records r ON r.id=d.rid WHERE d.pending AND NOT r.hidden"
                ).fetchone()[0]
                if self.provider
                else 0,
                "new": db.execute(
                    "SELECT count(*) FROM records WHERE NOT hidden"
                ).fetchone()[0],
                "archived": db.execute("SELECT count(*) FROM archived").fetchone()[0],
                "revisions": db.execute("SELECT count(*) FROM revisions").fetchone()[0],
            }
            labels = dict(
                db.execute(
                    """SELECT label,count(*) FROM pieces p JOIN records r ON r.id=p.rid
                WHERE NOT hidden AND (expiry IS NULL OR expiry=0 OR expiry>?) GROUP BY label""",
                    (time.time(),),
                )
            )
            counts.update(
                fragments=sum(
                    v
                    for k, v in labels.items()
                    if k not in ("旧表述记录", "已撤销措辞")
                ),
                community=labels.get("社区见闻", 0) + labels.get("社区转述已校正", 0),
                exchanges=labels.get("社区互动", 0),
                retired=labels.get("旧表述记录", 0) + labels.get("已撤销措辞", 0),
            )
            claims = dict(
                db.execute("""SELECT CASE WHEN kind='手记' THEN 'note' ELSE 'quote' END AS basis,count(*)
                FROM records WHERE NOT hidden GROUP BY basis""")
            )
            proof = {
                "receipts": db.execute(
                    "SELECT count(*) FROM evidence_receipt"
                ).fetchone()[0],
                "edges": db.execute("""SELECT count(*) FROM evidence_edge e
                JOIN pieces p ON p.id=e.pid JOIN records r ON r.id=p.rid WHERE NOT r.hidden""").fetchone()[
                    0
                ],
                "claims": claims,
                "jobs": {},
            }
            db.row_factory = sqlite3.Row
            rows = [
                dict(r)
                for r in db.execute(
                    """SELECT at,channel,candidates,hits,external,blocked,corrections,steps,hybrid,ms,oldest,quotes
                FROM scans WHERE at>=? ORDER BY at DESC LIMIT 1000""",
                    (time.time() - self.retention,),
                )
            ]
        metrics = {
            key: sum(r[key] for r in rows)
            for key in ("candidates", "hits", "external", "blocked", "hybrid", "quotes")
        }
        metrics.update(
            total=len(rows),
            owner=len(rows),
            corrected=sum(r["corrections"] > 0 for r in rows),
            with_timeline=sum(r["steps"] >= 2 for r in rows),
            failed=self.failed,
            dropped=self.skipped,
        )
        return {
            "counts": counts,
            "metrics": metrics,
            "evidence": proof,
            "recent": rows[:20],
            "last_run": rows[0]["at"] if rows else 0,
            "last_error": self.error,
            "embedding_enabled": self.provider is not None,
        }
