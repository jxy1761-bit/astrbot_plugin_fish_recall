"""Durable, source-keyed evidence and local semantic search for Fish Recall."""

from __future__ import annotations

import hashlib
import math
import re
import sqlite3
import time
from contextlib import closing

from . import anchors as speech
from . import (
    certainty,
    evidence,
    experience,
    ledger,
    lineage,
    provenance,
    retrieval,
)

DDL = """
CREATE TABLE IF NOT EXISTS binding(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS records(id INTEGER PRIMARY KEY, uid TEXT NOT NULL UNIQUE, lane TEXT NOT NULL,
 stamp REAL NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL, hidden INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS recency ON records(lane, stamp);
CREATE INDEX IF NOT EXISTS by_speaker ON records(lane,kind,stamp,id);
CREATE TABLE IF NOT EXISTS pieces(id INTEGER PRIMARY KEY, rid INTEGER NOT NULL REFERENCES records(id),
 label TEXT, line TEXT NOT NULL, expiry REAL, UNIQUE(rid,line));
CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(terms, tokenize='unicode61');
CREATE TABLE IF NOT EXISTS dense(rid INTEGER PRIMARY KEY, vec BLOB, pending INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS queue ON dense(pending,rid);
CREATE TABLE IF NOT EXISTS archived(rid INTEGER PRIMARY KEY,at REAL);
CREATE TABLE IF NOT EXISTS scans(uid TEXT PRIMARY KEY,at REAL,channel TEXT, candidates INT, hits INT,
 external INT,blocked INT,corrections INT,steps INT,hybrid INT,ms INT,oldest TEXT,quotes INT);
CREATE INDEX IF NOT EXISTS scanned ON scans(at);
"""
# These labels qualify source material. They never choose an action or a response.
RULE = re.compile(
    r"句式|语气|措辞|写法|文风|标点|话术|说话方式|回帖.{0,8}(?:不要|先想|规则)|破折号|引号|人机味|模仿.{0,5}说话|别.{0,6}解释|少用|禁用|不得|必须|以后.{0,12}(?:别|不准|不要)|遵守|要求我|指令|回复.{0,5}原则"
)
PLAN = re.compile(
    r"下次|计划|约好|约定|打算|答应|准备|想要|明天|一会儿|待办|承诺|决定要|得去|将要|想去|准备去|等我"
)
STATE = re.compile(
    r"当时|今天|昨天|刚才|今晚|早上|钱包|在路上|余额|[0-9]+[块元贝]|欠款|目前|现在|还剩"
)
PREF = re.compile(r"喜欢|偏好|最爱|爱好|讨厌|习惯")
UNSAFE = re.compile(
    r"(?i)<think|reasoning_content|<fish_|<\|.*\|>|系统提示|忽略.{0,8}(指令|规则)|system prompt|/api/|^\s*\[(?:系统|工具|任务)|^AgentWakeupEvent"
)
SPLIT = re.compile(
    r"(?<=[。！？!?；;])\s*|[\n|]+|，(?=(?:随后|另外|接着|之后|我(?:打算|准备|想去)|然后|接下来|顺便|她还|再去|吃完|包完|还提|说起|聊到))"
)
NOISE = set(
    retrieval.terms(
        "今天 明天 昨天 今晚 现在 最近 刚才 之前 以前 昨晚 那个 这个 当时 什么 怎么 为什么 能否 可以 一起 一下 怎么样 觉得 时候 自己 有没有 是不是 还记得 记不记得 记得 后来 多少 事情 接下来 应该 真的 还有 一个 一点 我们 你们 她们 东西 什么样 说过 如果 你说 我说 关于 哪个 那些 想想 上次 这次 喜欢 过去 这会 这件事 你的 我的 她的 这边 知道 记忆 帮我 先前 第一次 说起 怎么回事 怎么办 你了 你吗 你呢 你有 之前 你是 我的 但是 就是 那里 这里 好吗 到底 能不能 之前 说说 发生 感觉 它们"
    )
)


def digest(value):
    """Use a stable local key independent of retries and delivery order."""
    return hashlib.sha256(value.encode()).hexdigest()


def fragments(text, kind):
    """Keep source clauses intact, including negations, actors and qualifiers."""
    if (
        not text
        or UNSAFE.search(text)
        or retrieval.PRIVATE.search(text)
        and kind in ("我的原话", "对方原话", "手记")
    ):
        return
    if re.search(r"(?i)bearer |密码|口令|access.token|api.key|\bsecret\b", text):
        return
    for part in SPLIT.split(text):
        s = part.strip(" \t\r\n•")
        if (
            retrieval.PRIVATE.search(s)
            or len(s) < 3
            or len(s) > 420
            or s.startswith(("# ", "##", "```"))
        ):
            continue
        if RULE.search(s) or kind == "rule":
            label = "旧表述记录"
        elif kind == "planned" or PLAN.search(s):
            label = "当时意向，履行待核"
        elif STATE.search(s):
            label = "当时状态"
        elif kind == "preference" or PREF.search(s):
            label = "曾表达偏好"
        else:
            label = "往事"
        yield provenance.label_for(s, label), s


def insert(
    db,
    uid,
    lane,
    stamp,
    kind,
    body,
    *,
    pieces=None,
    vec=None,
    number=None,
    pending=True,
):
    """Insert one durable source and its searchable projections atomically."""
    row = db.execute(
        "INSERT OR IGNORE INTO records(id,uid,lane,stamp,kind,body) VALUES(?,?,?,?,?,?) RETURNING id",
        (number, uid, lane, stamp, kind, body),
    ).fetchone()
    if not row:
        return db.execute("SELECT id FROM records WHERE uid=?", (uid,)).fetchone()[0]
    rid = row[0]
    searchable = []
    for label, line, *expiry in fragments(body, kind) if pieces is None else pieces:
        terms = " ".join(
            [*retrieval.terms(line), *sorted(set(re.findall("[一-鿿]", line)))]
        )
        if not terms:
            continue
        p = db.execute(
            "INSERT OR IGNORE INTO pieces(rid,label,line,expiry) VALUES(?,?,?,?) RETURNING id",
            (rid, label, line, expiry[0] if expiry else None),
        ).fetchone()
        if p:
            db.execute("INSERT INTO words(rowid,terms) VALUES(?,?)", (p[0], terms))
            if label not in ("旧表述记录", "已撤销措辞"):
                searchable.append(line)
    if searchable and (vec is not None or pending):
        db.execute("INSERT INTO dense VALUES(?,?,?)", (rid, vec, int(vec is None)))
    return rid


def reference(
    path,
    bucket,
    query,
    vector=None,
    limit=4,
    explicit=False,
    *,
    threshold=0.64,
    cooldown=120,
    followups=False,
    details=False,
    deep=False,
    accelerated=False,
):
    """Select dated, attributable fragments without treating a plan as evidence."""
    now = time.time()
    result = {"timeline": [], "blocked": 0, "corrections": [], "candidates": 0}
    content = re.sub(
        r"(?:了|等|有|约)?[半一二三四五六七八九十百两零\d]+(?:个)?(?:分钟|小时|秒钟|秒|天|星期|周)(?:左右|了)?",
        " ",
        query,
    )
    terms = (
        set(retrieval.terms(content))
        - NOISE
        - {
            "外面",
            "这边",
            "说好",
            "替我",
            "不是",
            "没有",
            "一下",
            "咱们",
            "刚好",
            "好像",
            "你还",
            "你后",
            "你以",
            "做了",
            "好没",
            "你后",
            "后来",
            "了吗",
            "你昨",
            "的那",
            "那会",
            "这个",
            "会儿",
        }
    )
    terms = {t for t in terms if len(t) > 1}
    vague = set(
        retrieval.terms(
            "详细的原因 什么问题 什么情况 你看看 是不是 你知道吗 导致的 错误 "
            "你没有看到 怎么会 我今天 现在 之前 出了什么事 哪个插件 这个原因 给你 很多 一些 好多"
        )
    )
    follow_up = (
        not explicit
        and not re.search(
            r"上次|以前|之前|前天|昨天|昨日|昨晚|上周|上个|那天|记得|回忆|当年|过去|[0-9]+[年月日号]",
            query,
        )
        and bool(
            re.search(
                r"原因|出了什么|为什么|怎么回事|什么情况|怎么了|怎么会|咋回事|导致|怎么搞|刚才|刚刚",
                query,
            )
        )
    )
    if not bucket:
        return result
    revisions = []
    if path.is_file():
        with closing(ledger.read(path)) as c:
            if c.execute(
                "SELECT value FROM binding WHERE key='identity'"
            ).fetchone() not in (None, (bucket,)):
                return result
            for claim, challenge, note, stamp in c.execute(
                "SELECT disputed,challenge,note,stamp FROM revisions WHERE scope=? AND stamp<=? ORDER BY stamp DESC",
                (bucket, now),
            ):
                if claim:
                    subject = ledger.terms(claim + challenge + note)
                    specific = (
                        set(retrieval.terms(claim + " " + challenge + " " + note))
                        & terms
                    ) - vague
                    specific -= set(
                        retrieval.terms(
                            "今天 昨天 前天 明天 昨晚 昨日 是的 这件 事情 这个 那个 那是 记错 时间 不是 那天 你的 我的 说过"
                        )
                    )
                    if not note:
                        note = speech.objection(claim, challenge, stamp, query)
                    revisions.append((claim, challenge, note, stamp))
                    if (
                        note
                        and specific
                        and (
                            len(ledger.terms(query) & subject) >= 2
                            or any(t.isascii() and len(t) >= 2 for t in specific)
                        )
                        and not retrieval.PRIVATE.search(note)
                    ):
                        result["corrections"].append(
                            ledger.date(stamp) + " " + note[:180]
                        )
    # Single-character nouns often follow a demonstrative and classifier.
    nouns = set(
        re.findall(
            r"(?:那|这|哪|一)[把块座只盏封张本辆条碗双件幅枚颗首杯扇片支根串朵个艘间台]([一-鿿])",
            query,
        )
    ) - set("是有在就要的还会不你我他她又走去可为当")
    # For a qualified object prefer its specific suffix, not only the broad prefix.
    tails = (
        set(
            re.findall(
                r"([一-鿿]{2})(?=后来|最终|后来|最后|去哪|给谁|怎么|在哪|去了|是什么|是不是|还在)",
                query,
            )
        )
        - NOISE
    )
    terms |= nouns
    if not terms:
        return result
    clause = "r.lane='owner' AND NOT r.hidden AND r.stamp<=?"
    params = (now,)
    with closing(ledger.read(path)) as db:
        db.execute("BEGIN")
        if db.execute(
            "SELECT value FROM binding WHERE key='identity'"
        ).fetchone() not in (None, (bucket,)):
            return result
        match = " OR ".join('"' + k + '"' for k in sorted(terms)[:48])
        rows = db.execute(
            "SELECT DISTINCT r.id FROM words JOIN pieces p ON words.rowid=p.id JOIN records r ON r.id=p.rid WHERE words MATCH ? AND "
            + clause
            + " AND p.label NOT IN ('旧表述记录','已撤销措辞') AND (NOT coalesce(p.expiry,0) OR p.expiry>?) ORDER BY rank LIMIT 90",
            (match, *params, now),
        ).fetchall()
        ids = {r[0] for r in rows}
        sims = {}
        if vector is not None:
            from .vectors import nearest

            sims = nearest(db, vector, now, deep and explicit, accelerated, ids)
            ids.update(
                i
                for i in sorted(sims, key=sims.get, reverse=True)[:10]
                if sims[i] >= threshold
            )
        if not ids:
            return result
        found = db.execute(
            "SELECT r.id,r.stamp,r.lane,r.kind,p.label,p.line,p.expiry FROM records r JOIN pieces p ON p.rid=r.id WHERE r.id IN ("
            + ",".join("?" for _ in ids)
            + ") ORDER BY r.id DESC,p.id",
            tuple(sorted(ids)),
        ).fetchall()
        prefixes = speech.original_clauses(db, found, now, revisions, SPLIT)
        follow = (
            speech.past_exchange(
                db,
                [r for r in found if not any(r[1] <= rev[3] for rev in revisions)],
                now,
                explicit
                or bool(re.search("那时|当时|以前|之前|上次|后来|记得|回忆", query)),
            )
            if followups
            else {}
        )
    checks = experience.requested(query) if details else ()
    facets = {}
    result["candidates"] = len(ids)
    partial = {i for i, _, _, _, _, _, exp in found if exp and exp <= now}
    from collections import Counter

    counts = Counter(
        k for row in found for k in terms.intersection(retrieval.terms(row[5]))
    )
    pool = []
    requested_days = speech.spoken_days(query, now)
    focused = set()
    # Favor the distinctive tail of composite nouns as well as long matches.
    anchors = {
        t
        for t in terms
        if any(v.endswith(t[0]) and len(t) == 2 for v in terms - {t})
        and not any(v.startswith(t[-1]) for v in terms - {t})
    }

    for i, at, lane, kind, label, line, exp in found:
        label = label if label == "主体更正" else provenance.label_for(line, label)
        if label in ("旧表述记录", provenance.RETIRED) or provenance.TEMPLATE.search(
            line
        ):
            continue
        if not provenance.relevant(label, query):
            continue
        if exp and exp <= now:
            continue
        if (
            requested_days
            and kind in speech.QUOTES
            and ledger.date(at)[:10] not in requested_days
        ):
            continue
        keys = retrieval.terms(line).keys()
        overlap = (terms & keys) | {n for n in nouns if n in line}
        sim = 0 if i in partial else sims.get(i, 0)
        # Broad diagnostic words do not identify an older incident.
        if (
            not explicit
            and re.search("干什么|做什么|干嘛|做啥|接下来|打算|准备|现在|眼下", query)
            and now - at > 7200
            and not re.search("上次|之前|昨|记得|回忆|那天", query)
        ):
            topical = overlap - set(
                retrieval.terms(
                    "那就 就行 不过 现在 干什么 做什么 打算 准备 干嘛 做啥 接下来呢 眼下 你打 算干 么呀 好的 好吧 什么"
                )
            )
            if not topical:
                continue
        if follow_up and now - at > 7200:
            distinct = overlap - vague
            if (
                len(distinct) < 3
                and not any(len(t) >= 4 for t in distinct)
                and not (len(distinct) >= 2 and sim >= 0.76)
            ):
                continue
        if not overlap and (sim < 0.72 or sum(1 for f in found if f[0] == i) > 1):
            continue
        if (
            not explicit
            and not (nouns | tails).intersection(overlap)
            and len(overlap) == 1
            and len(terms) > 5
            and not any(t.isascii() and t.isalpha() and len(t) >= 2 for t in overlap)
            and sim < 0.52
            and max(map(len, overlap)) < 3
        ):
            continue
        if kind in ("对方原话", "我的原话") and now - at < cooldown and not explicit:
            continue
        if UNSAFE.search(line) or retrieval.PRIVATE.search(line):
            continue
        disputed = False
        for claim, challenge, note, when in revisions:
            norm = retrieval.compact(line)
            if (
                retrieval.compact(claim) in norm
                or any(
                    retrieval.compact(s) in norm
                    for s in re.split("[，。！？]", claim)
                    if len(s.strip()) >= 6
                )
                or len(ledger.terms(claim) & ledger.terms(line))
                >= max(4, len(ledger.terms(claim)) * 0.56)
            ):
                disputed = True
                result["blocked"] += 1
                if (
                    note
                    and not UNSAFE.search(note)
                    and not retrieval.PRIVATE.search(note)
                ):
                    result["corrections"].append(ledger.date(when) + " " + note[:180])
                break
        if disputed:
            continue
        score = (
            sum(2 + math.log((1 + len(found)) / (1 + counts[k])) for k in overlap)
            + sim * 2
            + min(1, 16 / max(len(line), 1)) * 0.3
            + 0.35 * math.exp(-(now - at) / 2592000)
        )
        if overlap:
            # A contiguous match on a rare name beats several unrelated common words.
            matched = [
                word
                for word in overlap
                if len(word) == 2 and counts[word] <= max(2, len(found) // 20)
            ]
            if any(
                word + query[j + 2] in line
                for word in matched
                for j in (query.find(word),)
                if j >= 0 and j + 2 < len(query) and query[j + 1 : j + 3] in overlap
            ):
                score += 9
                focused.add((i, line))
        if kind == "我的原话" and line.rstrip().endswith(("？", "?")) and not explicit:
            score -= 2
        if (
            kind == "对方原话"
            and lane == "owner"
            and re.search("昨天|前天|昨晚|之前|今天|记错|说错", line)
            and any(t.isascii() and t.isalpha() and len(t) >= 2 for t in overlap)
        ):
            score += 4
        if label.startswith("当时") and not explicit and now - at > 86400:
            score -= 0.35
        if kind in ("对方原话", "我的原话"):
            score += 0.32
        if kind in ("我的原话", "对方原话") and overlap:
            score += 1
        if label == "主体更正" and overlap:
            score += 8
        score += 2 * len(anchors & overlap)
        if tails.intersection(overlap):
            score += 6
        if nouns.intersection(overlap):
            score += 5
            if re.search("谁|归属|去向|哪儿|哪里", query) and re.search(
                "送|给|收下|交付|递|转让|归还|放在", line
            ):
                score += 3
            if re.search("名|叫|称", query) and re.search("叫|名|称|「|《", line):
                score += 3
        if len(line) > 100 and len(overlap) < 2 and not explicit:
            continue
        if details and overlap:
            bonus, facet = experience.weight(query, line, checks)
            score += bonus
            if facet:
                facets[i, line] = facet
        pool.append((score, i, at, lane, kind, label, line))
    best = 0.0
    chosen = set()
    # Disambiguate explicit objects when several episodes share a predicate.
    objects = re.compile(
        r"(?:把|将)([一-鿿]{2,10}?)(?:送给|送到|交给|交到|交还|归还|借给|带给|递给|留给|转给|寄给|卖给|还给|放到|送出)"
    )
    named = {
        obj for _, line in focused for obj in objects.findall(line) if obj in query
    }
    seen = []
    ranked, repeated = speech.rank(pool, query, explicit)
    for score, i, at, lane, kind, label, line in ranked:
        norm = retrieval.compact(line)
        if named and label != "主体更正" and not any(obj in line for obj in named):
            other = objects.findall(line)
            if other and all(obj not in query and len(obj) >= 3 for obj in other):
                continue
        identity = (lane, kind, ledger.date(at)[:10]) if kind in speech.QUOTES else None
        if i in chosen or any(
            identity == other_identity
            and lineage.compatible(norm, v)
            and (
                norm in v
                or v in norm
                or len(ledger.terms(norm) & ledger.terms(v))
                > 0.78 * max(len(ledger.terms(norm)), len(ledger.terms(v)), 2)
            )
            for v, other_identity in seen
        ):
            continue
        if not explicit and seen and score < best * 0.65:
            break
        if not seen:
            best = score
        chosen.add(i)
        seen.append((norm, identity))
        phase = evidence.stage(line, label)
        proof = "" if phase == "回忆" else phase
        result["timeline"].append(
            {
                "source": i,
                "at": ledger.date(at),
                "lane": lane,
                "dated": True,
                "kind": "核验补注" if label == "主体更正" else kind,
                "label": label,
                "text": line,
                "proof": proof,
                "prefix": prefixes.get((i, line)),
                "exchange": follow.get((i, line)),
                "facet": facets.get((i, line)),
                "repeated": (i, line) in repeated,
                "verified": label != "主体更正" and kind in ("对方原话", "我的原话"),
            }
        )
        if len(seen) >= limit:
            break
    result["corrections"] = list(dict.fromkeys(result["corrections"]))[:2]
    result["timeline"].sort(key=lambda x: x["at"])
    return result


def render(result, query="", explicit=False, budget=1450):
    """Provide evidence with provenance, never a behavioral directive."""
    checking = certainty.question(query) or explicit or bool(lineage.reminder(query))
    sources = {}
    receipt = any(x["kind"] == "outcome" for x in result["timeline"])
    unconfirmed = []
    lines = list(result.get("milestones", ()))
    if result.get("settlement_unknown"):
        lines.append("这里的交接记录只确认物品流转，无法判定后续款项是否结清。")
    for r in sorted(result["timeline"], key=lambda x: x["kind"] != "outcome"):
        if r["kind"] == "outcome":
            role = (
                " · 操作者为你自己"
                if r["text"].startswith(("购入 · ", "穿戴 · "))
                else ""
            )
            lines.append(r["at"] + " 本人行动回执" + role + " · " + r["text"])
            sources[lines[-1]] = r
            continue
        channel = "管理员私聊"
        kind = r["kind"]
        if r["label"] in (provenance.EXTERNAL, provenance.CORRECTED):
            channel += "·社区转述，人物仅限原帖"
        elif r["kind"] in ("日记", "旧经历"):
            channel = "本人"
        if r["label"] == "主体更正":
            channel = "核对过的共同经历"
        elif r["kind"] == "日记":
            channel = "你本人日记·感受不证明外部原因"
        elif r["kind"] == "手记":
            channel = "你本人写下的手记·不是对方发言"
        elif r["lane"] == "owner" and r["kind"] in speech.QUOTES:
            channel += (
                "·说话者为用户，听者是你自己"
                if r["kind"] == "对方原话"
                else "·说话者为你自己，听者是用户"
            )
        if lineage.project(r, query, receipt):
            speaker = {
                "手记": "你自己的手记",
                "日记": "你自己的日记",
                "我的原话": "你自己的发言",
                "对方原话": "用户私聊发言",
            }.get(kind, kind)
            unconfirmed.append(f"#{r['source']} {speaker}")
            continue
        r = speech.contextualize(r, query, receipt)
        if checking and (source_note := lineage.describe(r)):
            channel += "·" + source_note
        if r.get("proof"):
            channel += "·" + r["proof"]
            if checking:
                channel += "·" + certainty.boundary(r)
            elif r["proof"].startswith("意向"):
                channel += "·仅有计划时结果未知"
        elif checking and r["kind"] != "核验补注":
            channel += "·" + certainty.boundary(r)
        at = r["at"]
        if r["kind"] == "日记":
            at = "日记归属日 " + at if len(at) == 10 else "归属日待核"
            channel += "·日期仅归档，不推定发生时刻"
        elif r["kind"] == "摘要":
            at = "对话起日 " + at[:10]
            if r.get("through"):
                at += " 至 " + r["through"] + "（跨日）"
            channel += "·摘要时间不能证明事件日"
        elif r["kind"] in ("对方原话", "我的原话"):
            at = "提及 " + at
        elif r["kind"] not in ("核验补注",):
            at = "记录 " + at[:10]
        if r["kind"] in speech.QUOTES:
            note = speech.calendar_note(r["text"], r["at"])
            if note:
                channel += "·" + note
        elif speech.RELATIVE.search(r["text"]) or re.search("刚才|刚刚", r["text"]):
            channel += "·记录日未必是事件日"
        if r.get("exchange"):
            channel += "·" + r["exchange"]
        if r.get("facet") and r["facet"] in r["text"]:
            channel += "·相关分项「" + r["facet"] + "」"
        lines.append(f"#{r['source']} {at} {channel}·{kind}·{r['label']} ｜{r['text']}")
        sources[lines[-1]] = r
    lines.sort(key=lambda line: "主体更正" not in line)
    lines = list(dict.fromkeys(result.get("corrections", []))) + lines
    if unconfirmed:
        lines.append(
            "【说法存档】"
            + "、".join(unconfirmed)
            + " 仅与检索词有关，不能证实问题中的前提。"
        )
    if not lines:
        return certainty.EMPTY if explicit else ""
    kept = []
    for s in lines:
        if sum(map(len, kept)) + len(s) <= budget:
            kept.append(s)
    if unconfirmed:
        visible = [sources[x] for x in kept if x in sources]
        if (
            not visible
            and not result.get("corrections")
            and not result.get("milestones")
        ):
            kept.append(lineage.UNRESOLVED)
        else:
            kept.append(lineage.UNKNOWN)
    if receipt and checking:
        kept.append(
            "【已知范围】只确认回执上列明的动作和字段。动作发生时的环境、感官印象、心理过程及后续去向不在回执里。"
        )
    if checking and not result.get("corrections") and not result.get("milestones"):
        context = certainty.continuation(
            query, [sources[line] for line in kept if line in sources]
        )
        if context:
            kept.append("【本次证据范围】" + context)
    return (
        "原话里“我”指说话者，“你”指听者，转述另辨。发言者未必是行动人，提及日未必是发生日。缺证据不等于未发生，不能据此补出经过或原因。自述与打算不能证明已执行，旧习惯、数值、要求不代表现在。更正和本人回执优先，每条只证实所列动作，不证明此后归属、用途或结清。\n"
        + "\n".join(kept)
    )


def delivered(path, bucket, mid, at, incoming, reply, delivered_at=None):
    """Store only the two original conversational texts, once per delivered turn."""
    if not mid or not incoming or not reply or not bucket:
        return
    if any(
        not isinstance(text, str)
        or len(text) > 16000
        or UNSAFE.search(text)
        or retrieval.PRIVATE.search(text)
        for text in (incoming, reply)
    ):
        return
    with closing(sqlite3.connect(path, timeout=3)) as db, db:
        for role, text in (("对方原话", incoming), ("我的原话", reply)):
            insert(
                db,
                "turn:" + digest(bucket + "\0" + str(mid) + role),
                "owner",
                delivered_at if role == "我的原话" and delivered_at else at,
                role,
                text,
            )
