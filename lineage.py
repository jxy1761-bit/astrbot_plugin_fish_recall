"""Keep repeated testimony distinct from independent event evidence."""

from __future__ import annotations

import re
from collections import defaultdict

from . import certainty, retrieval

_ORIGIN = re.compile(
    r"提过|说过|原话|转述|听说|据说|你说|你写|我说|你提|听你|记得你|印象里|手记|日记|笔记|记忆里"
)
_CONFIRM = re.compile(
    r"属实|当真|亲眼|亲身|确实|真的|真假|可信|真有|证实|确认|核实|确信|肯定|发生过|亲口|亲历|编的|凭什么|有依据|独立证据|当时|真去|到底|凭据|细节|记错|还原"
)
_IMAGINE = re.compile(
    r"假如|想象|要是|如果|假设|虚构|编个|写个|讲个故事|设想|接着编|继续编|脑补"
)
_NEG = re.compile(r"没|不曾|不对|并非|不是|从未|否认|不记得|记错|未能|取消|没有|纠正")
_ASK = re.compile(r"[?？]|是不是|有没|是否|会不会|对吧|对吗|谁说|哪天|真的么")
_DATES = re.compile(
    r"\d{1,4}(?:年|月|日|号|点|时|分|贝|次|个|元)|昨[天晚]|今[天晚]|明[天早]|上周|次日"
)
_PAST = re.compile(
    r"当初|原先|起初|那时|后来|当时|怎么(?:学会|认识|找到)|曾[经否]|真.{0,8}(?:过|了)|记不起来|想不起来|那[次天会晚年]|"
    r"你.{0,12}(?:[买拿给捡写做借寄换交送]的[么吗嘛]|过[什么谁啥哪吗呢]|是怎么|怎么.{0,9}的)|(?:之前|以前|上回|上次).{0,16}[？?]"
)
_QUOTE = re.compile(
    r"原话|怎么(?:跟我|和我)?说|(?:说|提|讲|写|谈|聊|问|答)过.{0,8}(?:吗|么|没|什么|啥|哪)|"
    r"当时.{0,7}(?:怎么说|说了什么)|日记.{0,8}(?:内容|写|记)|怎么记的|说法|谁说|谁提|怎么形容|翻翻|查原文"
)
_VERIFY = re.compile(
    r"真[去有在拿]|真.{0,5}了[吗没]|当真|确实|亲[身眼手]|到底|属实|证据|可信|发生|核实|凭据|能确认"
)
_NOTE = (
    "先区分谈话和经历。自己前面讲过的细节即使被对方复述、记成手记或日记，仍不能给自己作证。"
    "只认独立证据支持的那一步，其余经过、原因和后续保留为未知，包括随口补充的细节。"
    "提问不是见证。没有依据时，肯定和否定一样可能出错。"
)


def reminder(query):
    """Protect factual follow-ups even when recent messages bypass retrieval."""
    if _IMAGINE.search(query):
        return ""
    return (
        _NOTE
        if _PAST.search(query)
        or _VERIFY.search(query)
        or (_CONFIRM.search(query) and _ASK.search(query))
        or certainty.question(query)
        or (_ORIGIN.search(query) and _ASK.search(query))
        or re.search(
            "我记得.{0,8}你|[你我]好像说|印象里.{0,6}你|记得好像|听你说过", query
        )
        else ""
    )


def origin(lane, kind, label, text):
    """Identify the source of a statement, without deciding whether it is true."""
    if label == "主体更正":
        return "校正"
    if kind in ("我的原话", "日记", "手记", "旧经历"):
        return "自述"
    if kind == "摘要":
        return "摘要"
    if kind != "对方原话":
        return ""
    if _ASK.search(text):
        return "提问"
    if _ORIGIN.search(text):
        return "复述"
    return "用户"


def rank(pool, query, explicit):
    """Select representatives from eligible results without searching hidden rows.

    Matching is deliberately conservative. Related wording is a reason to avoid
    double counting, never evidence that two events are identical.
    """
    if not pool:
        return [], set()
    active = explicit or bool(reminder(query)) or certainty.question(query)
    if not active:
        return sorted(pool, reverse=True), set()
    result = []
    postings = defaultdict(list)
    repeated = set()
    for score, i, at, lane, kind, label, line in sorted(pool, reverse=True):
        role = origin(lane, kind, label, line)
        if active and role in ("复述", "提问"):
            score *= 0.68
        if active and role == "自述" and kind != "我的原话":
            score *= 0.90
        if role in ("用户", "校正", ""):
            result.append((score, i, at, lane, kind, label, line))
            continue
        norm = retrieval.compact(line)
        if len(norm) >= 5:
            grams = {norm[k : k + 3] for k in range(len(norm) - 2)}
            candidates = set()
            for word in grams:
                candidates.update(postings[word][-16:])
            related = False
            for pos in sorted(candidates)[:48]:
                other = result[pos]
                prev = retrieval.compact(other[-1])
                matches = sum(prev[j : j + 3] in grams for j in range(len(prev) - 2))
                if min(len(norm), len(prev)) < 5 or matches < max(
                    3, 0.53 * (min(len(norm), len(prev)) - 2)
                ):
                    continue
                if not compatible(prev, norm):
                    continue
                repeated.add((other[1], other[-1]))
                repeated.add((i, line))
                related = True
                break
            if related and active:
                score *= 0.55
            for word in grams:
                postings[word].append(len(result))
        result.append((score, i, at, lane, kind, label, line))
    return sorted(result, reverse=True), repeated


def describe(row):
    """Bound narrative authority while preserving the original voice and dates."""
    role = origin(row["lane"], row["kind"], row["label"], row["text"])
    if role == "校正" or row["kind"] == "核验补注":
        return ""
    if row.get("repeated") and role not in ("用户", ""):
        return "疑似同源说法，重复不作旁证"
    if role == "自述":
        return "自述可追溯，不能自证外部细节"
    if role == "复述":
        return "转述，未必有独立见证"
    if role == "提问":
        return "提问不确认前提"
    if role == "摘要":
        return "摘要不能给原话作旁证"
    return ""


def compatible(left, right):
    """Do not collapse conflicting dates, amounts, questions or denials."""
    return (
        _DATES.findall(left) == _DATES.findall(right)
        and bool(_NEG.search(left)) == bool(_NEG.search(right))
        and bool(_ASK.search(left)) == bool(_ASK.search(right))
    )


def project(row, query, receipt):
    """Expose a citation instead of relaying uncorroborated event details.

    Retain original quotations on speech requests. The bank, indexes and
    subsequent recall of feelings or plans are unaffected.
    """
    if (
        not query
        or _IMAGINE.search(query)
        or (_QUOTE.search(query) and not _VERIFY.search(query))
        or re.search(
            "聊聊|给我讲|感觉如何|感受|打算|喜欢什么|想象|想不想|你觉得|想不起来", query
        )
        and not _VERIFY.search(query)
        or re.search(
            r"谁说|谁提|哪天说|回忆里|我说过什么|还记得我说|你曾经说|有没有提", query
        )
    ):
        return False
    if not (
        receipt
        or _VERIFY.search(query)
        or _PAST.search(query)
        or certainty.question(query)
        or _ASK.search(query)
    ):
        return False
    if row["kind"] == "对方原话" and _IMAGINE.search(row["text"]):
        return False
    role = origin(row["lane"], row["kind"], row["label"], row["text"])
    if role not in {"自述", "摘要", "复述", "提问"}:
        return False
    if role == "自述" and row.get("proof", "").startswith("否定或受阻") and not receipt:
        return True
    if role == "自述" and certainty.gap(row["text"]):
        return True
    if row.get("proof", "").startswith(
        ("已按对应原话更正", "否定或受阻", "感受", "意向", "缺少依据", "推测")
    ):
        return False
    if row["label"] in {"曾表达偏好", "感受", "当时意向，履行待核", "主体更正"}:
        return False
    return True


UNKNOWN = (
    "【核对范围】仅针对缺少独立依据的部分，事实状态为未知。"
    "发生和未发生都没有得到证实。回答时从自己的记忆把握程度出发，别替过去下结论，"
    "尤其是具体见闻、感官印象和对白；未经证实的细节，即使加上模糊语气也不能变成记得的事。"
)


def followup(query, contexts):
    """Carry the evidentiary boundary through a short elliptical follow-up.

    Only inspect the nearest user turn in the caller's current context.
    No transcript or inferred claim is persisted.
    """
    if not query or _IMAGINE.search(query) or not _ASK.search(query):
        return False
    if not re.search(
        r"那|这|它|当|他|她|后来|之前|过了|时候|之后|怎么|多[大远久近]|[一-鿿]不[一-鿿]",
        query,
    ):
        return False
    for turn in reversed((contexts or [])[-6:]):
        if not isinstance(turn, dict) or turn.get("role") != "user":
            continue
        raw = turn.get("content")
        if isinstance(raw, list):
            raw = " ".join(
                str(p.get("text", ""))
                for p in raw
                if isinstance(p, dict) and p.get("type") == "text"
            )
        if not isinstance(raw, str):
            return False
        prior = raw[:600].split("<fish_recall>", 1)[0].split("<system_reminder>", 1)[0]
        return bool(_QUOTE.search(prior) or reminder(prior)) and not _IMAGINE.search(
            prior
        )
    return False


UNRESOLVED = (
    "【本次事实核对】有相关说法。独立证实发生的材料 0 条；独立证实未发生的材料也为 0 条。"
    "事件状态＝未知，细节状态＝未知。若问是否亲历，亲历状态也为未知。"
    "肯定或否定都超出了证据。区分没有印象与没有经历，不能凭过去的回答给任何一边作证。"
)


def no_match(contexts):
    """Mark unsupported prior answers as statements, including previous denials."""
    head = (
        "【本轮未查到相关材料】事件是否发生＝未知。既不能确认发生，也不能确认未发生。"
    )
    recent = next(
        (
            turn.get("content")
            for turn in reversed((contexts or [])[-5:])
            if isinstance(turn, dict) and turn.get("role") == "assistant"
        ),
        None,
    )
    if recent:
        head += "前一轮你自己的回答不算独立证据。"
        if isinstance(recent, str) and _NEG.search(recent[:300]):
            head += "特别注意，先前的否定没有得到印证。不能为了前后一致坚持那个否定。"
    return (
        head
        + "关于过去只知道自己现在想不起来。用户添加的细节也不能证明或否定原先的事。"
    )
