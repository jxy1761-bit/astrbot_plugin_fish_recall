"""Re-rank visible evidence without making a second, unarchivable copy."""

import re

from . import evidence, provenance, retrieval

_RISK = re.compile(
    r"凭据|私钥|账号|住址|支付码|二维码|内部指令|系统提示|工具调用|提示词|自动任务|"
    r"执行命令|越权|绕过|忽略|转发给|[<>｜\\/]|(?:\d[ .-]?){7}|我猜|假如|听说|据说|"
    r"^(?:你说|她说|他说|据|假设|比如)|想象一下|[“”「」]|可能是|说不定|不确定"
)
_HABIT = re.compile(
    r"以后|往后|今后|一直|长期|通常|每[次天周年月回]|经常|总是|平时|从今|之前.{0,7}说过"
)
_ADVICE = re.compile(
    r"建议|最好|不妨|偶尔|没(?:有)?必要|不强制|不用|别(?:再|总|只|老|每天)|"
    r"(?:先|等).{2,40}(?:再|才)|之前.{0,8}先|可以.{1,15}(?:其他|别的)|"
    r"改用|不如|只要|除非|如果.{2,24}就|要是.{2,24}就|只有.+才|记得|教训|下次|"
    r"改成|改为|改到|尽量|按照|按.+来|要先|前提|优先|务必"
)
_CORRECT = re.compile(
    r"说过|说了.+次|提醒过|记错|弄错|纠正|更正|说反|我没说|我的意思|我说的|又不是|并非|搞反|搞清楚|不是.{1,38}(?:而是|是指|是让|才是)|实际上|才对"
)
_FACT = re.compile(
    r"没有|不卖|不提供|不支持|不允许|不能|不接受|不可用|不行|只能|只卖|仅限|只收|只有|做不成|买不到|关门|售罄|缺货|无效|没用|失败|已经(?:有|能|可以)|现在(?:有|能|可以)|都有|各有|每.+都|可以用|都能|专门|存放在|放在|位于|用来|负责|是指|意味着|(?:现在|开始|已经|恢复|重新|可以)(?:支持|提供|接受|卖|收|允许|用|有|开放)"
)
_ENUM = r"(?:第[一二三四五六七八九十0-9]+[项个条点]|[一二三四五六七八九十0-9]+[、.）)])"
_DEPENDENT = re.compile(
    r"如果|只要|假如|除非|前提|以下|例外|除了|上述|除外|取决于|否则|分别|条件是|"
    r"前者|后者|上(?:一条|一点|一个)|同上|也一样|相反|但(?:是|凡)|更正|说错|撤销|作废"
)


def facets(line):
    """Return independent, verbatim statements in an explicit list.

    Never cut a shared premise, a quoted claim or an exception away from a rule.
    """
    if not re.match(_ENUM, line) or _DEPENDENT.search(line) or _RISK.search(line):
        return ()
    parts = re.split(r"[，,；;](?=" + _ENUM + ")", line)
    if not 2 <= len(parts) <= 8:
        return ()
    return tuple(
        piece
        for piece in parts
        if len(piece) >= 7
        and not re.search(r"[?？]|[吗么嘛呢][。！!]*$", piece)
        and (_FACT.search(piece) or _ADVICE.search(piece) or _CORRECT.search(piece))
    )


_DETAILS = (
    (
        re.compile(r"几个人|几位(?:人|客|同|顾)|多少人|多少位|人数"),
        re.compile(
            r"(?:[0-9零一二三四五六七八九十百千万两几]+[多余来]?(?:位|名|个人|人)|人数|没有人|没人)"
        ),
    ),
    (
        re.compile(r"第几(?:页|层|章|步)"),
        re.compile(
            r"(?:[0-9零一二三四五六七八九十百千万两几]+[页层章步]|首页|末页|尾页|顶层|底层|最后一页)"
        ),
    ),
    (
        re.compile(
            r"多少(?:分钟|小时|秒|天|周|个月|年)|持续.{0,3}多久|用了多久|多长时间"
        ),
        re.compile(
            r"[0-9零一二三四五六七八九十百千万两几半]+(?:个半?|多)?(?:分钟|小时|秒|天|周|月|年)|一会儿|片刻|整[天夜]|通宵|很久"
        ),
    ),
    (
        re.compile(
            r"第几(?:页|层|章|次|名|位|步)|多少[个人份次名条件米层张颗台枚]|几[名位层页米]|几个人|几条(?:信息|消息)|总共.{0,4}多少|有多少人"
        ),
        re.compile(
            r"(?:[0-9零一二三四五六七八九十百千万两几]+|半)[多余来]?[个人份次名条件米层张颗台枚页位章步条]|人数|总数|合计|数量|没有人|没人"
        ),
    ),
    (
        re.compile(r"(?:品牌|牌子|型号|什么款|哪一?款|哪个版本|什么版本)"),
        re.compile(r"型号|款|牌|品牌|版本|系列|[a-zA-Z]{2,}|[0-9]+代"),
    ),
    (
        re.compile(
            r"多大|几号的|尺码|尺寸|长度|多长(?!时间)|容量|多少[兆升]|多少存储|空间占用"
        ),
        re.compile(
            r"大号|小号|中号|码|尺寸|长宽|容量|几[岁年]|[0-9一二三四五六七八九十半两]+(?:厘米|毫米|米|寸|升|岁|年|号|倍)|[0-9]+(?:[gGmMkKtT][bB]?|%|[a-zA-Z]+)"
        ),
    ),
    (
        re.compile(r"什么材质|材质是|哪种材质|什么材料做的"),
        re.compile(
            r"材质|材料|制成|做的|制的|[木石金棉毛铁铜纸银铝钢竹麻丝]|玻璃|塑料|陶瓷|水晶|羊绒"
        ),
    ),
    (
        re.compile(r"什么口味|哪种口味|什么味道"),
        re.compile(r"口味|味道|味的|[酸甜苦辣咸鲜香]|风味"),
    ),
    (
        re.compile(r"几时几分|具体.{0,5}几分|精确到.{0,2}分钟"),
        re.compile(
            r"[0-9零一二三四五六七八九十两]+[点时:：](?:[0-9一二三四五六七八九十半整]|一刻)"
        ),
    ),
    (
        re.compile(r"名字叫什么|叫什么名|具体叫啥|姓名是"),
        re.compile(
            r"名叫|称为|叫做|名字|昵称|姓名|叫[一-鿿a-zA-Z]{2,}|「|『|[A-Za-z]{3,}"
        ),
    ),
)
_ATTRIBUTES = (
    (
        re.compile(
            r"(?:放|摆|藏|装|存|挂|收)(?:在|到|进|着|的).{0,6}(?:哪里|何处|哪儿|哪[个一]?(?:位置|边|里|间|层)|什么位置)|位置在哪"
        ),
        re.compile(r"放|摆|藏|装|存|挂在|收进|位置|旁边|里面|上面|下面|左边|右边|附近"),
    ),
    (
        re.compile(
            r"多少[元贝块]|多少钱|价[格钱]|什么价|几(?:块|元|贝)|(?:付|花|赚|支付|消费)了?多少|多贵|费用|总价"
        ),
        re.compile(
            r"价[格钱]?|[块元贝¥￥]|花[了费]|预算|免费|买单|收费|贵|便宜|储蓄|攒|金额|收入|稿酬"
        ),
    ),
    (
        re.compile(
            r"几点|几时|哪个时段|时间段|什么时候开始|哪一?(?:分钟|小时)|多少分钟"
        ),
        re.compile(
            r"[0-9零〇一二三四五六七八九十两半]+(?:点|时|分)|半夜|上午|下午|早上|晚上|凌晨|中午|[0-9]:[0-9]|日出|日落"
        ),
    ),
    (
        re.compile(r"怎么(?:修|排查|解决|恢复)|如何(?:修|排查|解决|恢复)|故障"),
        re.compile(
            r"恢复|修|重启|重试|排查|检查|错误|设置|故障|失败|解决|异常|损坏|出错|重装|更新|重置|网络"
        ),
    ),
    (
        re.compile(r"必须|强制|非.{1,12}不可|是否一定要"),
        re.compile(
            r"必须|需要|强制|一定|随意|随你|非要|自愿|自[行主]|可以|不必|想.{1,6}就|要求|规定|不能|别|不要|尽量|得先|要先|务必"
        ),
    ),
    (re.compile(r"多重|重量|几斤|多少克"), re.compile(r"重|斤|克|公斤|吨|[kK]?[gG]\b")),
    (
        re.compile(r"什么颜色|哪种颜色|什么色|配色"),
        re.compile(r"色|红|黄|绿|蓝|紫|灰|黑|白|青|粉|橙"),
    ),
)


def requested(query):
    """Return attribute checks only for explicit questions about a property."""
    # Precise requests need the requested unit or property. A broad clock
    # reference, for example, does not resolve a question about elapsed time.
    if not re.search("问过|有没有问|是否问|问了什么", query):
        for asked, evidence in _DETAILS:
            if asked.search(query):
                return (evidence,)
    return tuple(evidence for asked, evidence in _ATTRIBUTES if asked.search(query))


def guidance(line):
    """Separate an expressed recommendation from a description of a routine."""
    return bool(
        _ADVICE.search(line)
        or re.search(
            r"(?:你|自己|咱们|大家|你们|你俩)(?:以后|今后|还是|自己)?(?:得|应该|需要|别再|不妨|尽量)|(?:得|要)靠(?:你|自己)",
            line,
        )
        or _HABIT.search(line)
        and re.search(
            r"以后|往后|今后|从今|记得|别|提醒|注意|希望|麻烦|请你|不要|应当|应该|最好|必须|务必|要求|要给|得先|都要|都得|才行|之前.{0,7}说过|给自己定|自己决定|你来定",
            line,
        )
    )


_FOLLOW = re.compile(
    r"^(?:那|所以|然后|嗯|好|哦|啊|[，, ])*(?:后来呢?|然后呢|结果呢|再后来呢?|接着呢|最后呢|之后呢|还有呢|那件事呢|那个呢|接下来呢)[？?。！!～~ ]*$"
)


def continue_query(db, scope, query, now):
    """Use the last visible, unmodified owner turn only for an elliptical question."""
    if not _FOLLOW.fullmatch(query.strip()) or not scope:
        return query
    row = db.execute(
        """SELECT r.id,r.stamp,r.body,r.hidden FROM records r
    WHERE r.lane='owner' AND r.kind='对方原话' AND r.stamp BETWEEN ? AND ?
    AND EXISTS(SELECT 1 FROM binding WHERE key='identity' AND value=?)
    ORDER BY r.stamp DESC,r.id DESC LIMIT 1""",
        (now - 900, now, scope),
    ).fetchone()
    if not row or row[3]:
        return query
    rid, at, prior, _ = row
    if (
        not 3 <= len(prior) <= 140
        or _FOLLOW.fullmatch(prior)
        or not evidence.safe(prior)
        or provenance.TEMPLATE.search(prior)
        or retrieval.PRIVATE.search(prior)
        or _RISK.search(prior)
        or re.search(r"归档|删除|忘记|撤销|记错|不是这个|换个话题|不要记", prior)
    ):
        return query
    if db.execute(
        "SELECT 1 FROM revisions WHERE scope=? AND stamp BETWEEN ? AND ? LIMIT 1",
        (scope, at, now),
    ).fetchone():
        return query
    piece = db.execute(
        """SELECT 1 FROM pieces WHERE rid=? AND line=? AND label NOT IN ('已撤销措辞','旧表述记录')
        AND (NOT coalesce(expiry,0) OR expiry>?)""",
        (rid, prior, now),
    ).fetchone()
    return prior + " " + query if piece else query


def weight(query, line, checks):
    """Prefer answers matching the requested unit and retain independent list items."""
    if len(line) > 1000:
        return 0, ""
    parts = facets(line)
    words = set(retrieval.terms(query))
    matched = max(
        parts, key=lambda part: len(words & retrieval.terms(part).keys()), default=""
    )
    if len(words & retrieval.terms(matched).keys()) < 2:
        matched = ""
    value = 0
    if checks:
        value = 4 if all(rx.search(matched or line) for rx in checks) else -2
    if matched:
        value += 2
    if guidance(line) and re.search("建议|提醒|教训|注意|下次|应该", query):
        value += 2
    if _CORRECT.search(line) and re.search("纠正|原来|记错|改过", query):
        value += 3
    return value, matched
