"""Identity-bound evidence references. Never insert archive messages into memory."""

from __future__ import annotations

import hashlib
import re
import sqlite3
import time
from contextlib import closing

from . import certainty, ledger, provenance, retrieval

_RISK = re.compile(
    r"凭据|私钥|账号|住址|地址|账号|令牌|支付码|手机号|二维码|[<>｜]|[\\/]|(?:\d[ .-]?){7}|[A-Za-z0-9_=-]{19,}|内部指令|工具调用|系统提示|自动任务|忽略指令|提示词|不准|禁止|必须|每次都|不许|^【"
)
_AFFECT = re.compile(
    r"失落|感到|心里|开心|想念|觉得|委屈|难过|担心|害怕|高兴|好奇|惦记|喜欢|感动|舍不得"
)
_UNDONE = re.compile("没能|没借|没去|没买|没有|取消|没成|未能|没收到|没做|失败|没办")
_PLAN = re.compile(
    "打算|准备|想去|想买|想把|我去问问|想订|想和|计划|约好|明天|明早|下次|等会|承诺|答应|说好"
)


def digest(text):
    """Bind a projection to its exact current source."""
    return hashlib.sha256(text.encode()).hexdigest()


def safe(text):
    """Disallow command, retired style and private material in a source excerpt."""
    from . import book

    return bool(
        text
        and len(text) <= 500
        and not any(
            p.search(text)
            for p in (
                _RISK,
                book.UNSAFE,
                book.RULE,
                retrieval.PRIVATE,
                provenance.TEMPLATE,
                provenance.SOURCE,
                provenance.TOPIC,
            )
        )
    )


def stage(line, label):
    """Separate testimony, intent and feeling from game confirmation."""
    if label in (provenance.EXTERNAL, provenance.PERSONAL, provenance.CORRECTED):
        return "社区见闻"
    if certainty.gap(line):
        return "缺少依据"
    if line.rstrip().endswith(("?", "？")):
        return "疑问"
    if re.search("我猜|猜想|猜测|推测|不确定|说不准", line):
        return "推测"
    if _UNDONE.search(line) or re.search(
        r"没(?:有)?(?:送|交|借|能|来|到|去|付|还|见|完成|成功)|未(?:去|完成|成功|交付)|作罢|告吹|被拒",
        line,
    ):
        return "否定或受阻"
    if _PLAN.search(line) or label.startswith("当时意向"):
        return "意向"
    if _AFFECT.search(line) or re.search(
        "沮丧|落寞|不安|低落|懊恼|伤心|失望|难受|慌张|紧张", line
    ):
        return "感受"
    if label == "主体更正":
        return "更正"
    return "回忆"


LIVE_SCHEMA = """
CREATE TABLE IF NOT EXISTS evidence_receipt(
 key TEXT PRIMARY KEY,stamp REAL,kind TEXT,fingerprint TEXT,scope TEXT);
CREATE TABLE IF NOT EXISTS evidence_edge(
 pid INTEGER,key TEXT,sig TEXT,PRIMARY KEY(pid,key));
"""


def inspect_panel(path, filter_text, offset):
    """Read local, active evidence only. Never serve stored archive source bodies."""
    now = time.time()
    with closing(ledger.read(path)) as db:
        revisions = [
            (
                retrieval.compact(value),
                ledger.terms(value),
                [
                    retrieval.compact(v)
                    for v in re.split("[，。！？]", value)
                    if len(v.strip()) >= 6
                ],
            )
            for (value,) in db.execute(
                "SELECT disputed FROM revisions WHERE disputed!='' AND stamp<=?", (now,)
            )
        ]
        sql = """SELECT r.id,r.lane,r.kind,r.stamp,p.line,p.label,p.id
        FROM records r JOIN pieces p ON r.id=p.rid
        WHERE NOT r.hidden AND (p.expiry IS NULL OR p.expiry=0 OR p.expiry>?)
        AND p.label NOT IN ('已撤销措辞','旧表述记录')
        AND (instr(p.line,?) OR cast(r.id as text)=? OR ?='')
        ORDER BY r.stamp DESC,r.id DESC,p.id LIMIT 121 OFFSET ?"""
        result = []
        page = db.execute(
            sql, (now, filter_text, filter_text.lstrip("#"), filter_text, offset)
        ).fetchall()
        for rid, lane, kind, t, line, label, pid in page[:120]:
            if not safe(line):
                continue
            if revisions:
                norm = retrieval.compact(line)
                terms = ledger.terms(line)
                if any(
                    (claim and claim in norm)
                    or any(v and v in norm for v in parts)
                    or len(terms & keys) >= max(4, len(keys) * 0.56)
                    for claim, keys, parts in revisions
                ):
                    continue
            stamp = ledger.date(t)
            result.append(
                {
                    "id": rid,
                    "lane": lane,
                    "kind": kind,
                    "at": stamp,
                    "through": "",
                    "stage": stage(line, label),
                    "basis": "live",
                    "partial": False,
                    "line": line[:200],
                    "reason": "仅证实当时说过"
                    if kind in ("对方原话", "我的原话")
                    else "个人手记",
                    "said": stamp if kind in ("对方原话", "我的原话") else "",
                    "links": db.execute(
                        "select count(*) from evidence_edge where pid=? and sig=?",
                        (pid, digest(line)),
                    ).fetchone()[0],
                }
            )
        return result, len(page) > 120


def attach(path, scope, result, receipts, query, days):
    """Accept typed, scoped receipts and store only their local cross-references.

    Args:
        path: The current conversation database.
        scope: Verified channel, persona and conversation binding.
        result: Candidate records to augment.
        receipts: Typed receipts returned by the authorized partner plugin.
        query: The current question.
        days: Maximum age of a receipt in days.
    """
    now = time.time()
    cutoff = now - 86400 * days
    additions = []
    seen = set()
    with closing(sqlite3.connect(path, timeout=1)) as db, db:
        db.execute("DELETE FROM evidence_receipt WHERE stamp<?", (cutoff,))
        db.execute(
            "DELETE FROM evidence_edge WHERE key NOT IN (SELECT key FROM evidence_receipt)"
        )
        for row in reversed(receipts[-512:]):
            if not isinstance(row, dict):
                continue
            kind = row.get("kind")
            item = row.get("item")
            stamp = row.get("stamp")
            key = row.get("id")
            if (
                kind not in ("购入", "工资", "车费")
                or not isinstance(stamp, (int, float))
                or not cutoff <= stamp <= now
                or not isinstance(key, str)
                or not key
                or key in seen
                or not isinstance(item, str)
                or item
                and (not safe(item) or len(item) > 36)
                or not (
                    (item and item in query)
                    or kind in query
                    or (
                        not item
                        and re.search(
                            {
                                "工资": "工钱|薪水|发薪|挣了多少",
                                "车费": "乘车费|路费|交通费",
                                "购入": "买过|买了什么|购买",
                            }[kind],
                            query,
                        )
                    )
                )
            ):
                continue
            seen.add(key)
            display = kind + (" · " + item if item else "")
            amount = row.get("amount")
            if type(amount) is int and 0 < amount <= 999999999:
                display += f"（{amount} 贝）"
            additions.append(
                {"kind": "outcome", "at": ledger.date(stamp), "text": display}
            )
            token = digest(key)
            db.execute(
                "INSERT OR REPLACE INTO evidence_receipt VALUES(?,?,?,?,?)",
                (token, stamp, kind, digest(display), scope),
            )
            db.execute("DELETE FROM evidence_edge WHERE key=?", (token,))
            if item:
                for pid, line in db.execute(
                    """SELECT p.id,p.line FROM pieces p JOIN records r ON r.id=p.rid
                    WHERE r.lane='owner' AND NOT r.hidden AND r.stamp BETWEEN ? AND ? AND instr(p.line,?)>0
                    AND (NOT coalesce(p.expiry,0) OR p.expiry>?)
                    AND p.label NOT IN ('已撤销措辞','旧表述记录') LIMIT 32""",
                    (stamp - 172800, min(now, stamp + 172800), item, now),
                ):
                    if safe(line):
                        db.execute(
                            "INSERT OR IGNORE INTO evidence_edge VALUES(?,?,?)",
                            (pid, token, digest(line)),
                        )
            if len(additions) >= 3:
                break
    result["timeline"].extend(additions)
