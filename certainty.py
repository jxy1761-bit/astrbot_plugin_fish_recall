"""Bound historical claims to their actual subject, time and evidentiary scope."""

import re

# These patterns describe the type of a statement, never the underlying outcome.
_GAP = re.compile(
    r"(?:没(?:有)?|未|无|缺(?:少)?|找不到|没有找到|查不到|看不到|不见|翻不到)"
    r"(?:能|法|再)?(?:找到|翻到|查到|看到|收到|留下|相应的?|相关的?|明确的?|任何|新的?|后续的?|足够的?|对应的?|这笔|那次|可靠的?){0,5}"
    r"(?:消息|记录|回音|证据|依据|回执|下文|后续|线索|凭证|凭据|记载|印象|更新|答复|结果|记忆|进展记录)"
    r"|(?:证据|记录|线索|依据).{0,4}(?:不够|不足|缺失)"
    r"|(?:没(?:有)?|未|无从|无法)(?:能)?(?:检索到|翻出|找到|看到|查到|收到|搜到|留下|查出|获取到)[^，。！？、；\n]{0,28}(?:证据|凭证|凭据|消息|记录|回音|回执|下文|线索|回复|答复|结果|依据|反馈|进展)"
    r"|没查到|没找到记录|记不清|不记得|没印象|不清楚|不知道|未核实|无法确认|不能确定|未确认|尚待确认|无法判断|无从得知|说不准"
)
_CHECK = re.compile(
    r"记得.{0,12}(?:吗|么|谁|哪|什么)|(?:以前|从前|早先|曾经|以往|从来|当年|之前|上次|昨[晚天]|当时|后来|那[次天晚会]|前天|刚才|至今|一直|从来|最后|到底|结果|事后|之后).{0,42}(?:吗|呢|没|过|如何|怎么|为何|为什么|[,]?谁|哪|什么|是否|[？?])"
    r"|(?:有没有|是不是|难道|是否|当真|确定|真的|能确认|究竟|记错|查得到|有证据).{0,30}(?:了|过|没|吗|谁|是|[？?])"
    r"|(?:哪[天年次]|几[月号点]|什么时候|谁.{0,10}(?:的|说|做|写)|有过|为什么会|因为.{0,25}(?:吗|才)|过[吗么]|(?:了|成|到|过)没|一直没|从没|从来没|后来呢|之后呢|上回.{0,20}[？?]|是吗|对吧|是吧|了吧|的吧|过吧|有印象吗|记不记得|是不是)"
)
_CREATIVE = re.compile(
    r"(?:要是|如果|假如|想象|假设|脑补|虚构|编个|编一|写个故事|做个梦)"
)
_DETAIL = re.compile(
    r"您?还记得|以前|从前|早先|曾经|以往|当年|回忆|回想|翻翻|原话|哪天|后来|上次|那次|之前|当时|到底|过吗|凭据|证据|核实|查查"
)
_CONTEXT = (
    "回忆时先分清谁说的、说到哪一步。问句里的前提不能充当证据。"
    "没记载的事，承认和否认都可能说错。单次结果只到当时为止。"
    "过去的场景、地点、动机和对白也需要依据，包括随口附加的细节。此刻的感受和想象可以自由表达。"
)
EMPTY = (
    "本次检索未命中，事实状态未知。不能由此推出从未发生，也不能用人设推断自己的历史。"
)


def question(text):
    """Detect retrospective checks while leaving creative conversation alone."""
    return bool(text and _CHECK.search(text) and not _CREATIVE.search(text))


def gap(text):
    """Classify a lack of knowledge, including negative statements about evidence."""
    return bool(_GAP.search(text))


def boundary(row):
    """Annotate one source. Never infer an action from a phrase or a nearby entry."""
    text = row["text"]
    phase = row.get("proof", "").split("·", 1)[0]
    if gap(text):
        return "资料缺口，不能据此肯定或否定事件"
    if text.rstrip().endswith(("?", "？")):
        return "只问过，问题的前提待核"
    if phase == "推测":
        return "只有猜测，是否目击及真实归属均未知"
    if phase == "意向":
        return "此句只说明打算，履行和落空均待另证"
    if phase == "否定或受阻":
        return "只及当次，不能推出除此之外做了什么、身在何处或后来是否重试"
    if phase == "感受" or row["kind"] == "日记":
        return "仅当时感受，未写明的原因和他人言行未知"
    if row["kind"] in ("我的原话", "对方原话"):
        return "只证实当时这样说，未记录的细节和后续未知"
    if row["kind"] == "摘要":
        return "不可据转述补出原始情节"
    return "仅以此处记载为限"


def reminder(query, has_material):
    """Apply a narrow constraint only on an authorized recall turn."""
    if not question(query) or not (has_material or _DETAIL.search(query)):
        return ""
    return _CONTEXT if has_material else EMPTY + _CONTEXT


_LATER = re.compile(
    r"后来|以后|之后|再也|一直|再没|到现在|从那|还是|最终|结果|最后|从此|有没有再|又试|再试|放弃|如今|到头来|至今"
)


def continuation(query, selected):
    """Limit a negative statement to its own attempt, after final context packing.

    Args:
        query: Current search, never persisted here.
        selected: Source rows actually visible within this request's budget.

    Returns:
        A bounded interpretation of the supplied evidence, never a generated reply.
    """
    if not selected or not _LATER.search(query) or _CREATIVE.search(query):
        return ""
    if any(row["kind"] == "outcome" for row in selected):
        return "回执只补足对应对象和动作，不能把之前某次结果延伸到回执之后。"
    stages = {r.get("proof", "").split("·", 1)[0] for r in selected}
    limited = {"否定或受阻", "意向", "缺少依据", "推测", "疑问"}
    if stages & limited and not stages <= limited:
        return (
            "分项核对后续。只有同一件事的明确后文才算进展，否则放弃、继续、搁置都未知。"
        )
    if stages <= limited:
        return (
            "后续状态＝未知。材料没有覆盖后续，既不支持后来做了，也不支持后来没做。"
            "搁置、放弃、维持原状也是需要新证据的后续事件。"
        )
    return ""
