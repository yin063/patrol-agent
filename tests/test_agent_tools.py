"""边端师傅工具调用的验收测试（导师写的，别改）：用按剧本回答的假模型，不联网。"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from patrol_agent.agent_tools import (
    TOOLS,
    describe_ticket,
    make_tools,
    response_to_dict,
    run_agent,
)

TICKET = {
    "device_id": "P-101",
    "alerts": [
        {"device_id": "P-101", "metric": "出口压力", "unit": "MPa", "value": 1.9, "危险等级": "高"},
        {"device_id": "P-101", "metric": "轴承温度", "unit": "℃", "value": 68.0, "危险等级": "中"},
    ],
    "history_count": 7,
}


class Recorder:
    """记下工具被调用时的参数，并返回固定的结果。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def search(self, query: str, top_k: int = 3) -> list[str]:
        self.calls.append(("search_manual", query, top_k))
        return ["出口压力超限：检查入口滤网"]

    def count_history(self, device_id: str, metric: str | None = None) -> int:
        self.calls.append(("count_history", device_id, metric))
        return 7


def make_fake_model(script: list[dict]):
    """按剧本依次回答的假模型，并记下每次被问时收到的 messages。"""

    seen: list[list[dict]] = []

    def fake_call_model(messages: list[dict]) -> dict:
        seen.append([dict(message) for message in messages])
        return script.pop(0)

    fake_call_model.seen = seen
    return fake_call_model


def test_make_tools_names_match_tool_list() -> None:
    """工具清单上写的名字，注册表里必须有：模型只能点我们执行得了的工具。"""
    rec = Recorder()
    tools = make_tools(rec.search, rec.count_history)
    assert {tool["function"]["name"] for tool in TOOLS} == set(tools)


def test_make_tools_forwards_arguments() -> None:
    """注册表把工具名和参数原样转交给注入的函数。"""
    rec = Recorder()
    tools = make_tools(rec.search, rec.count_history)
    manual = tools["search_manual"](keyword="出口压力 超限", top_k=2)
    assert manual == ["出口压力超限：检查入口滤网"]
    assert tools["count_history"](device_id="P-101", metric="出口压力") == 7
    assert rec.calls == [
        ("search_manual", "出口压力 超限", 2),
        ("count_history", "P-101", "出口压力"),
    ]


def test_describe_ticket_mentions_every_alert_and_history() -> None:
    """工单说明要写全：两条告警都提到，历史累计数也带上。"""
    text = describe_ticket(TICKET)
    assert "出口压力" in text
    assert "轴承温度" in text
    assert "历史累计告警 7 条" in text


def test_run_agent_executes_tool_then_returns_final_answer() -> None:
    """主线：模型点了工具 → 真的去查 → 结果回填 → 模型给出最终建议。"""
    rec = Recorder()
    tools = make_tools(rec.search, rec.count_history)
    model = make_fake_model(
        [
            {
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_1",
                        "name": "count_history",
                        "arguments": {"device_id": "P-101", "metric": "出口压力"},
                    }
                ],
            },
            {"content": "该指标反复超限，请检查回流阀。", "tool_calls": []},
        ]
    )

    answer = run_agent(TICKET, model, tools)

    assert answer == "该指标反复超限，请检查回流阀。"
    assert rec.calls == [("count_history", "P-101", "出口压力")]
    second_ask = model.seen[1]
    tool_messages = [message for message in second_ask if message["role"] == "tool"]
    assert len(tool_messages) == 1
    assert tool_messages[0]["tool_call_id"] == "call_1"
    assert json.loads(tool_messages[0]["content"]) == 7


def test_run_agent_first_ask_carries_system_and_ticket() -> None:
    """第一次问模型时，它手里就该有身份说明和工单内容。"""
    rec = Recorder()
    model = make_fake_model([{"content": "直接给建议。", "tool_calls": []}])

    answer = run_agent(TICKET, model, make_tools(rec.search, rec.count_history))

    assert answer == "直接给建议。"
    first_ask = model.seen[0]
    assert first_ask[0]["role"] == "system"
    assert first_ask[1]["role"] == "user"
    assert "P-101" in first_ask[1]["content"]
    assert rec.calls == []


def test_run_agent_runs_every_tool_call_in_one_turn() -> None:
    """模型一次点了两件工具：两件都执行，结果按顺序各回填一条。"""
    rec = Recorder()
    tools = make_tools(rec.search, rec.count_history)
    model = make_fake_model(
        [
            {
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_1",
                        "name": "search_manual",
                        "arguments": {"keyword": "出口压力 超限", "top_k": 2},
                    },
                    {"id": "call_2", "name": "count_history", "arguments": {"device_id": "P-101"}},
                ],
            },
            {"content": "建议……", "tool_calls": []},
        ]
    )

    answer = run_agent(TICKET, model, tools)

    assert answer == "建议……"
    assert rec.calls == [
        ("search_manual", "出口压力 超限", 2),
        ("count_history", "P-101", None),
    ]
    second_ask = model.seen[1]
    tool_ids = [message["tool_call_id"] for message in second_ask if message["role"] == "tool"]
    assert tool_ids == ["call_1", "call_2"]
    # 模型点名工具的那条回复也要留在对话里，下一轮它才知道自己查过什么
    assistant_messages = [
        message for message in second_ask if message["role"] == "assistant"
    ]
    assert len(assistant_messages) == 1
    assert assistant_messages[0]["tool_calls"][0]["name"] == "search_manual"


def test_run_agent_gives_up_after_max_steps() -> None:
    """模型一直点工具、从不收尾：到步数上限就抛错，不能无限循环。"""
    rec = Recorder()
    tools = make_tools(rec.search, rec.count_history)
    never_finishes = {
        "content": None,
        "tool_calls": [
            {"id": "call_x", "name": "count_history", "arguments": {"device_id": "P-101"}}
        ],
    }
    model = make_fake_model([never_finishes, never_finishes, never_finishes])

    with pytest.raises(RuntimeError):
        run_agent(TICKET, model, tools, max_steps=3)

    assert len(model.seen) == 3


def test_response_to_dict_normalizes_openai_response() -> None:
    """适配器：把 OpenAI SDK 的响应对象压成纯字典，参数从 JSON 文本还原成字典。"""
    message = SimpleNamespace(
        content=None,
        tool_calls=[
            SimpleNamespace(
                id="call_1",
                function=SimpleNamespace(name="count_history", arguments='{"device_id": "P-101"}'),
            )
        ],
    )
    response = SimpleNamespace(choices=[SimpleNamespace(message=message)])

    assert response_to_dict(response) == {
        "content": None,
        "tool_calls": [
            {"id": "call_1", "name": "count_history", "arguments": {"device_id": "P-101"}}
        ],
    }
