"""Calendar facts supplied by the administrator for this persona."""

import calendar
import re
from datetime import date, datetime

from . import ledger


def render(settings, query, now):
    """Resolve only explicit calendar questions from trusted configuration.

    Args:
        settings: Calendar fields from the plugin configuration.
        query: The current private question.
        now: Unix time used to resolve the current date.

    Returns:
        A short calendar reference, or an empty string when no date is applicable.
    """
    if settings.get("enabled") is not True or re.search(
        r"[“「『]|原话|转发|代写|转述|生日祝福|生日礼物|生日蛋糕", query
    ):
        return ""
    today = datetime.fromtimestamp(now, ledger.ZONE).date()
    lines = []
    for key, pattern in (
        (
            "birthday",
            r"你(?:自己|本人)?(?:的|是|今年|现在|已经)?(?:生日|几岁|满月|多大|哪天出生|什么时候出生)",
        ),
        (
            "met",
            r"相识纪念日|(?:我们|咱们|我和你|你和我).{0,10}(?:认识|相识|第一次见面)",
        ),
    ):
        if not re.search(pattern, query):
            continue
        try:
            day = date.fromisoformat(settings.get(key, ""))
        except (ValueError, TypeError):
            continue
        if day > today:
            continue
        if key == "birthday":
            year, month = day.year + (day.month == 12), day.month % 12 + 1
            milestone = date(
                year, month, min(day.day, calendar.monthrange(year, month)[1])
            )
            lines.append(f"角色出生于 {day}，满月日为 {milestone}。")
        else:
            lines.append(f"相识日期为 {day}。")
    if not lines:
        return ""
    return f"【管理员登记的日期，今天为 {today}】" + "".join(lines)
