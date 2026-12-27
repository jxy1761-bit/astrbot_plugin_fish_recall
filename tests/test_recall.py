"""Run with Python 3.12 and AstrBot installed in a disposable data directory."""

import asyncio
import importlib
import json
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest
from astrbot.api.message_components import Plain, Record
from astrbot.api.web import bind_request_context
from astrbot.core.agent.tool import FunctionTool, ToolSet
from astrbot.core.config import AstrBotConfig
from astrbot.core.message.message_event_result import (
    MessageEventResult,
    ResultContentType,
)
from astrbot.core.provider.entities import LLMResponse, ProviderRequest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
main = importlib.import_module(ROOT.name + ".main")
sys.path.pop(0)
OWNER = "demo:FriendMessage:owner"
PERSONA = "demo-persona"


class Host:
    """Supply the same binding as a private, administrator-owned conversation."""

    cid = "conversation-a"
    plugin = None
    provider = None

    def __init__(self):
        self.conversation_manager = self
        self.persona_manager = self
        self.persona = PERSONA

    async def resolve_selected_persona(self, **kwargs):
        return self.persona, {}, False

    async def get_curr_conversation_id(self, owner):
        assert owner == OWNER
        return self.cid

    def get_config(self, owner=None):
        return {"admins_id": ["owner"], "dashboard": {"username": "operator"}}

    def get_registered_star(self, name):
        assert name == "partner"
        return self.plugin

    def get_provider_by_id(self, name):
        assert name == "embedding"
        return self.provider

    def register_web_api(self, path, handler, methods, description):
        assert path.endswith("/recall/status") and methods == ["GET"]


def turn(
    message, mid="a", *, cid=Host.cid, persona=PERSONA, sender="owner", admin=True
):
    event = SimpleNamespace(
        unified_msg_origin=OWNER,
        event_kind="message",
        get_extra=lambda key: persona if key == "_trace_persona_id" else None,
        get_message_str=lambda: message,
        get_sender_id=lambda: sender,
        is_private_chat=lambda: True,
        is_admin=lambda: admin,
        message_obj=SimpleNamespace(message_id=mid),
    )
    tools = ToolSet(
        tools=[
            FunctionTool(name=n, description=n, parameters={})
            for n in (
                "fish_recall_search",
                "fish_recall_note",
                "fish_recall_archive",
                "other",
            )
        ]
    )
    return event, ProviderRequest(
        conversation=SimpleNamespace(cid=cid), func_tool=tools
    )


@pytest.fixture
def plugin(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "get_astrbot_plugin_data_path", lambda: str(tmp_path))
    settings = AstrBotConfig(
        str(tmp_path / "settings.json"),
        schema=json.loads((ROOT / "_conf_schema.json").read_text("utf8")),
    )
    return main.FishRecall(Host(), settings)


async def panel(plugin, username="operator", **query):
    with bind_request_context(SimpleNamespace(username=username, query=query)):
        response = await plugin.panel()
        assert "no-store" in response.headers["cache-control"]
        return response.status_code, json.loads(response.body)


@pytest.mark.asyncio
async def test_default_and_untrusted_events_do_not_open_memory(plugin):
    await plugin.initialize()
    assert (await panel(plugin))[1]["data"]["configured"] is False
    assert (await panel(plugin, username="visitor"))[0] == 403
    assert (await panel(plugin, detail="1"))[0] == 403
    event, req = turn("示例会话")
    await plugin.recall(event, req)
    assert [t.name for t in req.func_tool.tools] == ["other"]
    assert not plugin.folder.exists()
    plugin.binding.update(enabled=True, owner_session=OWNER, persona_id=PERSONA)
    plugin.memory.update(inject=True, save_turns=True)
    plugin.tools.update(notes=True, lookup=True, archive=True)
    await plugin.initialize()
    for kw in (
        {"sender": "guest"},
        {"admin": False},
        {"persona": "other"},
        {"cid": "other"},
    ):
        event, req = turn("示例会话", **kw)
        await plugin.recall(event, req)
        assert not req.extra_user_content_parts and not plugin.folder.exists()
        assert [t.name for t in req.func_tool.tools] == ["other"]
        assert "未保存" in await plugin.fish_recall_note(event, "示例手记")
    for changed in (
        {"unified_msg_origin": "demo:FriendMessage:guest"},
        {"event_kind": "agent_wakeup"},
        {"is_private_chat": lambda: False},
    ):
        event, req = turn("示例会话")
        vars(event).update(changed)
        await plugin.recall(event, req)
        assert [t.name for t in req.func_tool.tools] == ["other"]
        assert not plugin.folder.exists()
    assert not (await plugin.paired_snapshot())["online"]


@pytest.mark.asyncio
async def test_delivery_scope_and_sensitive_content(plugin):
    plugin.binding.update(enabled=True, owner_session=OWNER, persona_id=PERSONA)
    plugin.memory.update(inject=True, save_turns=True, details=True, cooldown=0)
    plugin.config["calendar"].update(enabled=True, birthday="2000-01-01")
    await plugin.initialize()
    answer = "可以在周末整理图书目录。"
    resp = LLMResponse(role="assistant", completion_text=answer)
    result = MessageEventResult(
        result_content_type=ResultContentType.LLM_RESULT
    ).message(answer)
    ctx = SimpleNamespace(run_end_reason="completed")
    for i in range(2):
        event, req = turn("我喜欢阅读天文学图书。", str(i))
        event.get_result = lambda: result
        await plugin.recall(event, req)
        assert [t.name for t in req.func_tool.tools] == ["other"]
        hooks = [plugin.completed(event, ctx, resp), plugin.sent(event)]
        if i:
            hooks.reverse()
        for hook in hooks:
            await hook
        await plugin.sent(event)
    event, req = turn("不应保存的测试消息。", "skipped")
    await plugin.recall(event, req)
    await plugin.completed(event, ctx, resp)
    assert plugin.library.snapshot()["counts"]["new"] == 4
    event, req = turn("我说过哪些天文学图书？", "next")
    req.system_prompt = "Original persona"
    await plugin.recall(event, req)
    assert req.system_prompt == "Original persona"
    assert req.extra_user_content_parts[-1]._no_save
    assert "[记忆来源]" in req.extra_user_content_parts[-1].text
    assert "天文学图书" in req.extra_user_content_parts[-1].text
    assert (await panel(plugin))[1]["data"]["calendar"]["birthday"] == "2000-01-01"
    rows = (await panel(plugin, detail="1", q="天文学"))[1]["data"]["rows"]
    assert len(rows) == 2
    plugin.context.persona = "other"
    assert not (await panel(plugin, detail="1"))[1]["data"]["rows"]
    plugin.context.persona = PERSONA
    old = plugin.library
    plugin.context.cid = "conversation-b"
    event, req = turn("我说过哪些天文学图书？", "b", cid=plugin.context.cid)
    await plugin.recall(event, req)
    assert not req.system_prompt
    assert len(req.extra_user_content_parts) == 1
    hint = req.extra_user_content_parts[0]
    assert hint._no_save and "本轮未查到相关材料" in hint.text
    assert not any(
        item in hint.text for item in ("<fish_recall>", "天文学图书", answer)
    )
    assert plugin.library.path != old.path
    main.book.delivered(
        plugin.library.path,
        plugin.library.scope,
        "s",
        time.time(),
        "地址和密钥不应写入。",
        "对话另一方的内容也要跳过。",
    )
    assert plugin.library.snapshot()["counts"]["new"] == 0


@pytest.mark.asyncio
async def test_partial_or_mixed_delivery_is_not_a_text_receipt(plugin):
    plugin.binding.update(enabled=True, owner_session=OWNER, persona_id=PERSONA)
    plugin.memory.update(save_turns=True)
    await plugin.initialize()
    for i, chain in enumerate(
        (
            [Plain("前半句"), Plain("后半句")],
            [Plain("文本部分"), Record(file="example.ogg")],
            [Record(file="example.ogg")],
        )
    ):
        event, req = turn("分段发送测试", str(i))
        result = MessageEventResult(
            chain=chain, result_content_type=ResultContentType.LLM_RESULT
        )
        event.get_result = lambda result=result: result
        await plugin.recall(event, req)
        await plugin.sent(event)
        await plugin.completed(
            event,
            SimpleNamespace(run_end_reason="completed"),
            LLMResponse(
                role="assistant", completion_text=result.get_plain_text() or "语音"
            ),
        )
    assert plugin.library.snapshot()["counts"]["new"] == 0


@pytest.mark.asyncio
async def test_embedding_and_partner_receipts_respect_explicit_permissions(plugin):
    class Encoder:
        async def get_embeddings(self, texts):
            return [[1.0, 2.0, 3.0] for _ in texts]

    class Partner:
        config = {
            "persona_id": PERSONA,
            "recall_enabled": True,
            "recall_plugin": "astrbot_plugin_fish_recall",
        }
        store = SimpleNamespace(owner=OWNER)

        async def recall_receipts(self, owner, scope, days):
            assert owner == OWNER and scope == plugin.library.scope
            return [
                dict(id="proof", kind="购入", item="铅笔", stamp=time.time(), amount=2)
            ]

    plugin.binding.update(enabled=True, owner_session=OWNER, persona_id=PERSONA)
    plugin.context.plugin = SimpleNamespace(activated=True, star_cls=Partner())
    plugin.context.provider = Encoder()
    plugin.tools.update(notes=True, lookup=True, archive=True)
    plugin.config["embedding"].update(enabled=True, provider="embedding", interval=1)
    plugin.tide.update(plugin_id="partner")
    await plugin.initialize()
    try:
        event, req = turn("请归档有关铅笔的手记。")
        await plugin.recall(event, req)
        assert "未" in await plugin.fish_recall_archive(event, [1])
        await plugin.fish_recall_note(event, "我计划购入一支铅笔。")
        async with asyncio.timeout(5):
            while plugin.library.snapshot()["counts"]["pending"]:
                await asyncio.sleep(0.05)
        with closing(sqlite3.connect(plugin.library.path)) as db:
            assert db.execute("SELECT length(vec) FROM dense").fetchone()[0] == 12
        text = await plugin.fish_recall_search(event, "铅笔")
        assert "行动回执" not in text and "意向" in text
        plugin.tide.update(enabled=True)
        text = await plugin.fish_recall_search(event, "铅笔")
        assert "行动回执" in text and "购入" in text
        plugin.peer.update(share=True, plugin_id="bridge")
        summary = await plugin.paired_snapshot()
        assert summary["counts"]["new"] == 1 and not summary["recent"]
        assert "calendar" not in summary and "display_name" not in summary
        assert "铅笔" not in json.dumps(summary, ensure_ascii=False)
        assert "已处理" in await plugin.fish_recall_archive(event, [1])
        assert plugin.library.snapshot()["counts"]["archived"] == 1
    finally:
        await plugin.terminate()
