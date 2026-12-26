"""真实模型适配层的验收测试（导师写的，别改）：用假 client，不联网。"""

from __future__ import annotations

import json
from types import SimpleNamespace

from patrol_agent.agent_tools import (
    TOOLS,
    make_call_model,
    messages_to_wire,
    run_agent,
)

TICKET = {
    "device_id": "P-101",
    "alerts": [
        {"metric": "出口压力", "value": 1.9, "危险等级": "高"},
    ],
    "history_count": 7,
}


def test_messages_to_wire_converts_tool_calls() -> None:
    """只有 assistant 的 tool_calls 要改格式，其余消息原样保留，原列表不被改写。"""
    messages = [
        {"role": "system", "content": "你是巡检专家"},
        {"role": "user", "content": "P-101 出口压力超限"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_1",
                    "name": "count_history",
                    "arguments": {"device_id": "P-101", "metric": "出口压力"},
                }
            ],
        },
        {"role": "tool", "tool_call_id": "call_1", "content": "7"},
    ]

    wire = messages_to_wire(messages)

    assert wire[0] == messages[0]
    assert wire[1] == messages[1]
    assert wire[3] == messages[3]
    call = wire[2]["tool_calls"][0]
    assert call["id"] == "call_1"
    assert call["type"] == "function"
    assert call["function"]["name"] == "count_history"
    assert json.loads(call["function"]["arguments"]) == {
        "device_id": "P-101",
        "metric": "出口压力",
    }
    assert messages[2]["tool_calls"][0]["arguments"] == {
        "device_id": "P-101",
        "metric": "出口压力",
    }


def test_make_call_model_passes_wire_messages_and_tools() -> None:
    """适配器要把 model、messages、tools 三样都交给接口，并把响应压回纯字典。"""
    recorded = {}
    message = SimpleNamespace(content="建议：检查入口滤网。", tool_calls=None)
    response = SimpleNamespace(choices=[SimpleNamespace(message=message)])

    class FakeCompletions:
        def create(self, **kwargs):
            recorded.update(kwargs)
            return response

    client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))
    result = make_call_model(client)([{"role": "user", "content": "你好"}])

    assert recorded["model"] == "qwen2.5"
    assert recorded["tools"] is TOOLS
    assert recorded["messages"] == [{"role": "user", "content": "你好"}]
    assert result == {"content": "建议：检查入口滤网。", "tool_calls": []}


def test_make_call_model_with_run_agent_sends_wire_format_on_second_ask() -> None:
    """串起来跑一轮：第二轮发给接口的对话里，assistant 点工具那条必须是 wire 格式。"""
    script = [
        SimpleNamespace(
            content=None,
            tool_calls=[
                SimpleNamespace(
                    id="call_1",
                    function=SimpleNamespace(
                        name="count_history",
                        arguments='{"device_id": "P-101"}',
                    ),
                )
            ],
        ),
        SimpleNamespace(content="反复超限，检查回流阀。", tool_calls=None),
    ]
    seen = []

    class FakeCompletions:
        def create(self, **kwargs):
            seen.append(kwargs["messages"])
            return SimpleNamespace(choices=[SimpleNamespace(message=script.pop(0))])

    client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))
    calls = []

    def count_history(device_id: str) -> int:
        calls.append(device_id)
        return 7

    answer = run_agent(TICKET, make_call_model(client), {"count_history": count_history})

    assert answer == "反复超限，检查回流阀。"
    assert calls == ["P-101"]
    second = seen[1]
    assistant = [m for m in second if m["role"] == "assistant"][0]
    assert assistant["tool_calls"][0]["type"] == "function"
    assert json.loads(assistant["tool_calls"][0]["function"]["arguments"]) == {
        "device_id": "P-101"
    }
    assert second[-1] == {"role": "tool", "tool_call_id": "call_1", "content": "7"}
