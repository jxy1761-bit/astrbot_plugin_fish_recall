"""Protect likely credentials and contact information before indexing."""

import re
import unicodedata
from collections import Counter

PRIVATE = re.compile(
    r"(?i)密码|口令|密钥|验证码|身份证|银行卡|手机号|账号|账号名|token|cookie|bearer\s+|secret|"
    r"私钥|令牌|住址|地址|支付码|二维码|(?:\d[ .-]?){7,}|api[_ -]?key|access[_ -]?token|passw|friendmessage:|groupmessage:|"
    r"(?:\d{1,3}\.){3}\d{1,3}|\d{10,}|[a-z0-9+/=_-]{24,}|https?://|[A-Z]:\\|(?:/[^/\s]{1,40}){3,}|[\w.-]+@[\w.-]+\.\w+|"
    r"<[\w/｜]|DSML|tool_call|\[CQ:|\[At:|\[NO_REPLY\]"
)


def terms(text):
    """Index normalized Latin words and CJK bigrams without a network tokenizer."""
    tokens = []
    for run in re.findall(
        r"[\u3400-\u9fff]+|[a-z0-9_]+", unicodedata.normalize("NFKC", text).casefold()
    ):
        if not run.isascii() and len(run) > 1:
            tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
        else:
            tokens.append(run)
    return Counter(tokens)


def compact(value):
    """Normalize phrases solely for evidence comparison."""
    return re.sub(r"[^\w]", "", unicodedata.normalize("NFKC", value).casefold())
