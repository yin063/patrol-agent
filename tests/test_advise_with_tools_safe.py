"""工具调用接进 /round 的验收测试（导师写的，别改）：全程离线。

前四条测降级出口 advise_with_tools_safe，后两条测装配函数 make_advise_fn。
"""

from __future__ import annotations

import sqlite3
from types import SimpleNamespace

from patrol_agent.agent_tools import advise_with_tools_safe
from patrol_agent.history import init_db, record_round
from patrol_agent.server import make_advise_fn

FALLBACK = (
    "[降级模式：模型服务不可用] P-101 出口压力告警（高级），"
    "请按巡检手册对应小节检查处理，并尽快恢复模型服务"
)

TICKET = {
    "device_id": "P-101",
    "alerts": [{"device_id": "P-101", "metric": "出口压力", "value": 1.9, "危险等级": "高"}],
    "history_count": 6,
}


def fake_search(query: str, top_k: int = 3) -> list[str]:
    return ["离心泵巡检手册：出口压力超出范围时检查回流阀"]


def fake_count_history(device_id: str, metric: str | None = None) -> int:
    return 5


def final_answer_model(messages):
    return {"content": "出口压力反复超限，请检查回流阀。", "tool_calls": []}


def never_stops_model(messages):
    return {
        "content": None,
        "tool_calls": [
            {"id": "call_1", "name": "count_history", "arguments": {"device_id": "P-101"}}
        ],
    }


# ---------- 降级出口 ----------


def test_safe_returns_model_advice_when_everything_works() -> None:
    result = advise_with_tools_safe(TICKET, fake_search, fake_count_history, final_answer_model)
    assert result == "出口压力反复超限，请检查回流阀。"


def test_safe_falls_back_when_model_is_down() -> None:
    def broken_model(messages):
        raise ConnectionError("Ollama 挂了")

    result = advise_with_tools_safe(TICKET, fake_search, fake_count_history, broken_model)
    assert result == FALLBACK


def test_safe_falls_back_when_model_never_stops_calling_tools() -> None:
    """问满 max_steps 次还在点工具，run_agent 会抛 RuntimeError，也要兜住。"""
    result = advise_with_tools_safe(TICKET, fake_search, fake_count_history, never_stops_model)
    assert result == FALLBACK


def test_safe_falls_back_when_a_tool_raises() -> None:
    def broken_history(device_id: str, metric: str | None = None) -> int:
        raise sqlite3.OperationalError("database is locked")

    result = advise_with_tools_safe(TICKET, fake_search, broken_history, never_stops_model)
    assert result == FALLBACK


# ---------- 装配：/round 用上的处置函数 ----------


class FakeStore:
    def search_with_scores(self, query: str, top_k: int = 3) -> list[tuple[str, float]]:
        return [("离心泵巡检手册：检查回流阀", 0.9)]


def make_fake_client(script: list, seen: list):
    """仿造 OpenAI 客户端：按剧本依次回答，并记下每次收到的请求。"""

    class FakeCompletions:
        def create(self, **kwargs):
            seen.append(kwargs)
            return SimpleNamespace(choices=[SimpleNamespace(message=script.pop(0))])

    return SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))


def tool_call_message(call_id: str, name: str, arguments_json: str):
    return SimpleNamespace(
        content=None,
        tool_calls=[
            SimpleNamespace(
                id=call_id, function=SimpleNamespace(name=name, arguments=arguments_json)
            )
        ],
    )


def test_round_advise_asks_history_from_the_real_database() -> None:
    """模型点的 count_history，查的是注入的那个库，而不是工单上写的数字。"""
    conn = init_db(":memory:")
    for day in range(18, 23):
        record_round(
            conn,
            [
                {
                    "device_id": "P-101",
                    "metric": "出口压力",
                    "value": 1.9,
                    "危险等级": "高",
                    "timestamp": f"2026-12-{day} 09:00:00",
                }
            ],
        )
    seen: list = []
    ask_history = tool_call_message(
        "call_1", "count_history", '{"device_id": "P-101", "metric": "出口压力"}'
    )
    script = [
        ask_history,
        SimpleNamespace(content="该指标反复超限，请检查回流阀。", tool_calls=None),
    ]
    advise_fn = make_advise_fn(make_fake_client(script, seen), FakeStore(), conn)

    advice = advise_fn(TICKET)

    assert advice == "该指标反复超限，请检查回流阀。"
    # 第一次问模型时，工具清单和手册资料都已经在场
    first = seen[0]
    tool_names = [tool["function"]["name"] for tool in first["tools"]]
    assert tool_names == ["search_manual", "count_history"]
    assert "回流阀" in first["messages"][1]["content"]
    # 工具查到的 5 条来自上面灌进内存库的记录，而工单上写的 history_count 是 6
    tool_results = [m["content"] for m in seen[1]["messages"] if m["role"] == "tool"]
    assert tool_results == ["5"]


def test_round_advise_survives_model_outage() -> None:
    """接上工具调用后，模型连不上仍然返回兜底文案，而不是让 /round 报 500。"""

    def broken_create(**kwargs):
        raise ConnectionError("Ollama 挂了")

    client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=broken_create))
    )
    advise_fn = make_advise_fn(client, FakeStore(), init_db(":memory:"))

    assert advise_fn(TICKET) == FALLBACK
