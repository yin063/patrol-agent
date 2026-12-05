"""RAG 提示词组装的验收标准（导师写的，别改）。

不联网、不启动 Ollama——只测"拼提示词"这个纯函数。
rag.py 顶部要 import openai 包，没装就先 skip 而不是报错。
"""

from __future__ import annotations

import pytest

pytest.importorskip("openai", reason="先执行：uv add openai")

from patrol_agent.rag import build_messages  # noqa: E402


def test_build_messages_structure() -> None:
    """两条消息：system 带资料，user 是问题。"""
    messages = build_messages("轴承温度超标怎么办", "离心泵手册 · 巡检要点\n轴承温度不得超过 75℃")
    assert [m["role"] for m in messages] == ["system", "user"]


def test_system_carries_context_and_rule() -> None:
    """资料和'不编造'的规矩都要进 system。"""
    messages = build_messages("问", "答的资料")
    assert "答的资料" in messages[0]["content"]
    assert "不要编造" in messages[0]["content"]


def test_user_is_the_question() -> None:
    """user 消息就是原问题，一个字不改。"""
    messages = build_messages("泵不上量怎么处理", "随便什么资料")
    assert messages[1]["content"] == "泵不上量怎么处理"
