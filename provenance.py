"""Assign broad source labels to individual statements."""

import re

EXTERNAL = "社区见闻"
PERSONAL = "社区互动"
RETIRED = "已撤销措辞"
CORRECTED = "社区转述已校正"
TOPIC = re.compile(
    r"贴吧|吧里|吧友|贴子|帖子|发帖|回帖|楼主|楼中楼|评论区|梗图|刷吧|网帖|刷帖|隔壁吧|在.{1,9}吧(?:上|里|看|逛|学)|tieba",
    re.I,
)
INTERACTION = re.compile(
    r"我.{0,10}(?:回了|回帖|发帖|跟帖|发了|评论|删帖|发过)|我的帖子|我那条|我回[了过]|我在.{0,9}吧.{0,4}说|我发的"
)
SOURCE = re.compile(
    r"楼主|网友|评论者|层主|吧友|我[看刷]到.{0,10}(?:帖|评论)|看到.{0,8}帖子"
)
ABOUT = re.compile(
    r"转述|哪来的|谁说|在网上|谁写|玩梗|接梗|网上看到|原帖|见闻|那个梗|社区|楼层|吧发|逛吧|删套话"
)
TEMPLATE = re.compile(
    r"(?:口癖|句首|口头禅|回帖|说话|发言).{0,14}(?:一律|必须|禁用|务必|得带|规矩|固定|只能|每句|不许|别说|不得|用语避讳)|(?:只准|强制|记住|规定|必须|要求).{0,10}(?:开头|口癖|句话|句式|语气词)|.{0,6}用语避讳"
)


def label_for(line, label):
    """Attribute the clause rather than the whole day or entire conversation."""
    if label in (RETIRED, CORRECTED, EXTERNAL, PERSONAL):
        return label
    if TEMPLATE.search(line):
        return "旧表述记录"
    if label == "旧表述记录":
        return label
    if TOPIC.search(line) or SOURCE.search(line):
        return (
            PERSONAL
            if INTERACTION.search(line) and not SOURCE.search(line)
            else EXTERNAL
        )
    return label


def relevant(label, query):
    """Community accounts cannot establish real-world events for the owner."""
    if label == RETIRED:
        return False
    return label not in (EXTERNAL, CORRECTED, PERSONAL) or bool(
        TOPIC.search(query) or ABOUT.search(query)
    )
