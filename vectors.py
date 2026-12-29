"""Bounded, streaming similarity search over the current local library."""

import heapq
import math
from array import array


def nearest(db, query, now, deep, accelerated, literal):
    """Keep exact top candidates and literal scores without retaining the vector index.

    Args:
        db: Current conversation database with a stable read snapshot.
        query: Normalized float32 vector.
        now: Upper bound on visible records.
        deep: Scan older records on a direct lookup.
        accelerated: Use NumPy if the host already has it.
        literal: Existing candidates for lexical reranking.
    """
    if not query or len(query) > 32768 or not all(map(math.isfinite, query)):
        return {}
    np = None
    if accelerated:
        try:
            import numpy as np
        except (ImportError, OSError):
            np = None
    cursor = db.execute(
        """SELECT d.rid,d.vec FROM dense d JOIN records r ON r.id=d.rid
        WHERE NOT d.pending AND r.lane='owner' AND NOT r.hidden AND r.stamp<=?
        AND length(d.vec)=? AND typeof(d.vec)='blob'
        AND NOT EXISTS (SELECT 1 FROM pieces p WHERE p.rid=r.id
        AND (p.label IN ('旧表述记录','已撤销措辞') OR (p.expiry>0 AND p.expiry<=?)))
        ORDER BY d.rid DESC LIMIT ?""",
        (now, len(query) * 4, now, -1 if deep else 12000),
    )
    result = {}
    best = []
    while rows := cursor.fetchmany(max(4, min(128, 262144 // len(query)))):
        if np is not None:
            batch = np.frombuffer(
                b"".join(x[1] for x in rows), dtype=np.float32
            ).reshape(len(rows), -1)
            with np.errstate(invalid="ignore", over="ignore"):
                values = np.einsum("ij,j->i", batch, query, dtype=np.float64).tolist()
        else:
            values = (math.sumprod(array("f", blob), query) for _, blob in rows)
        for (rid, _), score in zip(rows, values, strict=True):
            if not math.isfinite(score) or abs(score) > 1.00001:
                continue
            if rid in literal:
                result[rid] = score
            if len(best) < 10:
                heapq.heappush(best, (score, rid))
            else:
                heapq.heappushpop(best, (score, rid))
    result.update((rid, value) for value, rid in sorted(best, reverse=True))
    return result
