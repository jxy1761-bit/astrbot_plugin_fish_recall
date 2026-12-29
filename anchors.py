"""Resolve literal speech references, without asserting actions took place."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, timedelta

from . import evidence, ledger, lineage, provenance, retrieval

QUOTES = {"我的原话", "对方原话"}
_DAYS = {
    word: delta
    for delta, words in (
        (-3, "大前天 大前晚"),
        (-2, "前天 前晚"),
        (-1, "昨天 昨日 昨晚 昨夜 昨早"),
        (0, "今天 今日 今晚 今夜 今早 今晨"),
        (1, "明天 明日 明晚 明早 明晨"),
        (2, "后天 后晚"),
        (3, "大后天 大后晚"),
    )
    for word in words.split()
}
RELATIVE = re.compile("|".join(sorted(_DAYS, key=len, reverse=True)))
_NESTED = re.compile(
    r'[“”「」『』"]|(?:转述|原话|当时说|之前说|[他她你]说|[说写问][：:])'
)
_NUM = "零一二三四五六七八九十两"
_CLOCK = re.compile(
    rf"(?<![\d{_NUM}这那])(?P<period>凌晨|清晨|早上|上午|下午|中午|傍晚|晚上|[昨今明][早晨晚夜])?"
    rf"(?P<hour>\d{{1,2}}|[{_NUM}]{{1,3}})"
    rf"(?:[:：](?P<minute>\d{{2}})|点(?P<part>半|一刻|三刻|(?:\d{{1,2}}|[{_NUM}]{{1,3}})分)?)"
    rf"(?![\d{_NUM}半]|点|儿|建议|问题|原因|要求|区别|想法|看法|注意|多|左右)"
)
_CARRY = re.compile("然后|随后|之后|接着|接下来|再去|她还|吃完|包完|顺便|另外")
_PRONOUN = re.compile(r"我|你|[他她]|用户|对方|本人|别人|谁")
_DISPUTE = re.compile(
    r"不是|并非|是[你我他她]|才是|搞错|弄错|记错|说错|认错|反了|弄反|认反|别把|哪[儿里]是"
)


def _number(token):
    if token.isdecimal():
        return int(token)
    token = token.replace("两", "二")
    if len(token) == 1:
        return _NUM.index(token)
    if len(token) == 2 and token[0] == "零" and token[1] != "十":
        return _NUM.index(token[1])
    if token.count("十") == 1:
        left, _, right = token.partition("十")
        if len(left) <= 1 and len(right) <= 1:
            return (_NUM.index(left) if left else 1) * 10 + _NUM.index(right)
    return -1


def calendar_note(text, stamp):
    """Map relative words to the source day without resolving nested quotations."""
    if _NESTED.search(text):
        return "引文或转述中的人称、日期另核"
    try:
        day = date.fromisoformat(stamp[:10])
    except ValueError:
        return "原话日期待核" if RELATIVE.search(text) else ""
    refs = {
        word: str(day + timedelta(days=_DAYS[word])) for word in RELATIVE.findall(text)
    }
    for match in _CLOCK.finditer(text):
        period, raw, minute, part = match.groups()
        hour = _number(raw)
        if not 0 <= hour <= 23:
            continue
        if not period:
            if (
                1 <= hour <= 12
                and not raw.startswith("0")
                and (hour != 1 or minute or part)
            ):
                refs[match[0]] = "上下午未明"
            continue
        if period == "中午":
            if hour in (1, 2):
                hour += 12
            elif not 11 <= hour <= 14:
                continue
        elif period == "下午":
            if 1 <= hour <= 7:
                hour += 12
            elif not 12 <= hour <= 19:
                continue
        elif period in ("晚上", "傍晚") or period[-1] in "晚夜":
            if 5 <= hour <= 11:
                hour += 12
            elif not 17 <= hour <= 23:
                refs[match[0]] = "时段待核"
                continue
        elif hour > 11:
            continue
        minutes = {None: 0, "半": 30, "一刻": 15, "三刻": 45}
        value = int(minute) if minute else minutes.get(part)
        if value is None:
            value = _number(part[:-1])
        if 0 <= value < 60:
            refs[match[0]] = f"{hour:02d}:{value:02d}"
    if refs:
        return "原话时间参考 " + "，".join(
            f"{k}={v}" for k, v in list(refs.items())[:5]
        )
    return "按发言时刻理解" if re.search("刚才|刚刚", text) else ""


def spoken_days(query, now):
    """Only scope a direct question about *speaking* on the specified day."""
    speech = re.search(
        r"谁说(?:过|的)?|谁提(?:到|过)|[你我她]说过|[你我她]提过|有谁说|说了什么|聊了什么",
        query,
    )
    if not speech:
        return set()
    prefix = query[: speech.start()]
    words = RELATIVE.findall(prefix)
    if not words or RELATIVE.sub("", prefix).strip(" ，、和或是还跟在就"):
        return set()
    today = date.fromisoformat(ledger.date(now)[:10])
    return {str(today + timedelta(days=_DAYS[word])) for word in words}


def rank(pool, query, explicit):
    """Do not discount another speaker or day when asked about prior speech."""
    ranked, repeated = lineage.rank(pool, query, explicit)
    if not repeated or not re.search(
        r"谁说|谁提|说过|提过|原话|哪天说|聊了什么", query
    ):
        return ranked, repeated
    groups = defaultdict(list)
    for entry in pool:
        _, _, at, lane, kind, *_ = entry
        key = (lane, kind, ledger.date(at)[:10]) if kind in QUOTES else None
        groups[key].append(entry)
    if len(groups) > 1:
        ranked = []
        for group in groups.values():
            ranked.extend(lineage.rank(group, query, explicit)[0])
        ranked.sort(reverse=True)
    return ranked, repeated


_FRICTION = re.compile(
    r"哪有你这样的|哪门子|嘴上不饶人|拿.{0,5}戳我|说风凉话|(?:你|我).{0,16}(?:生气|伤心|埋怨|责备|无语|失望)|"
    r"你.{0,16}(?:都没|都不|还没).{0,20}(?:却|居然|竟然|反倒)"
)
_FOLLOWUP = re.compile(
    r"我(?:刚才|刚刚)?(?:说|指)的是|我没(?:有|在)?(?:怪|责备)你|不(?:再|想)?(?:怪|埋怨)你了|"
    r"我(?:刚才|刚刚)?说错了|误会解开了|我们和好了|翻篇了"
)


def past_exchange(db, found, now, retrospective):
    """Keep a prior disagreement with its immediate, visible owner follow-up."""
    notes = {}
    for rid, at, lane, kind, label, line, expiry in found[:300]:
        if (
            lane != "owner"
            or kind not in QUOTES
            or not _FRICTION.search(line)
            or label == provenance.RETIRED
            or (expiry and expiry <= now)
        ):
            continue
        # The next owner message is a separate source, never part of the quote.
        key = (rid, line)
        if not retrospective:
            notes[key] = ""
            continue
        row = db.execute(
            """SELECT r.id,r.stamp,p.line FROM records r
               LEFT JOIN pieces p ON p.rid=r.id AND p.line=r.body AND NOT r.hidden
                 AND p.label NOT IN ('已撤销措辞','旧表述记录')
                 AND (NOT coalesce(p.expiry,0) OR p.expiry>?)
               WHERE r.lane='owner' AND r.kind='对方原话' AND r.stamp>? AND r.stamp<=?
               ORDER BY r.stamp,r.id LIMIT 1""",
            (now, at, min(now, at + 900)),
        ).fetchone()
        notes[key] = "当时的交流，不代表当前态度"
        if (
            row
            and row[2]
            and len(row[2]) <= 100
            and _FOLLOWUP.search(row[2])
            and evidence.safe(row[2])
            and not retrieval.PRIVATE.search(row[2])
            and not provenance.TEMPLATE.search(row[2])
        ):
            notes[key] += f"。后续用户原话 #{row[0]} {ledger.date(row[1])}「{row[2]}」"
    return notes


def original_clauses(db, found, now, revisions, split):
    """Recover one safe, adjacent antecedent from the same indexed utterance."""
    allowed = {}
    candidates = set()
    challenged = set().union(*(ledger.terms(claim) for claim, *_ in revisions))
    for rid, _, _, kind, label, line, exp in found:
        if (
            kind not in QUOTES
            or exp
            and exp <= now
            or label
            in {
                "旧表述记录",
                "主体更正",
                provenance.RETIRED,
                provenance.CORRECTED,
                provenance.EXTERNAL,
                provenance.PERSONAL,
            }
            or not evidence.safe(line)
        ):
            continue
        allowed.setdefault(rid, {})[line] = label
        if _CARRY.match(line):
            candidates.add(rid)
    if not candidates:
        return {}
    context = {}
    for rid, text in db.execute(
        "SELECT id,body FROM records WHERE id IN ("
        + ",".join("?" for _ in candidates)
        + ") AND NOT hidden AND length(body)<=1200",
        tuple(candidates),
    ):
        clauses = split.split(text)
        for prefix, line in zip(clauses, clauses[1:], strict=False):
            label = allowed[rid].get(prefix)
            separator = "" if prefix.endswith(("。", "！")) else "，"
            if (
                not label
                or line not in allowed[rid]
                or not _CARRY.match(line)
                or prefix == line
                or len(prefix) + len(line) > 220
                or text.count(line) != 1
                or prefix + separator + line not in text
                or challenged & ledger.terms(prefix)
            ):
                continue
            context[(rid, line)] = (prefix, label, separator)
    return context


def contextualize(row, query, receipt):
    """Restore a visible prefix only when it independently passes projection."""
    if not row.get("prefix"):
        return row
    text, label, separator = row["prefix"]
    prior = dict(row, text=text, label=label, proof=evidence.stage(text, label))
    if lineage.project(prior, query, receipt):
        return row
    combined = text + separator + row["text"]
    stage = evidence.stage(combined, label)
    return dict(
        row,
        text=combined,
        label="当时意向，履行待核" if stage == "意向" else row["label"],
        proof=stage if stage != "回忆" else row.get("proof", ""),
    )


def objection(claim, challenge, stamp, query):
    """Show an attributed objection on the disputed topic, never as a verdict."""
    if not evidence.safe(challenge) or len(challenge) > 120:
        return ""
    subject = _DISPUTE.search(challenge) and _PRONOUN.search(challenge)
    dated = RELATIVE.search(challenge) or re.search("上周|上个|[0-9]+月", challenge)
    if not (subject or dated):
        return ""
    if not dated:
        common = ledger.terms(
            "我你他她 你们 咱们 我们 她们 用户 对方 是你 是我 是她 不是"
            " 你的 我的 她的 我送 你送 送给 给你 给我 送的 做的 买的 说的 记错 说过 今天 昨天"
        )
        keys = ledger.terms(claim) & ledger.terms(query) - common
        if len(keys) < 2 and not any(
            word.lower() in query.lower() for word in re.findall(r"[a-zA-Z]{3,}", claim)
        ):
            return ""
    who = "对方"
    note = calendar_note(challenge, ledger.date(stamp))
    base = f"{who}当时质疑（原话，事实待核）{challenge}"
    return base + " · " + note if note and len(base) + len(note) <= 177 else base
