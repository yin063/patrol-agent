"""边端师傅完整处置流程的验收测试（导师写的，别改）：手册必查由代码保证，历史交给模型。"""

from __future__ import annotations

from patrol_agent.agent_tools import advise_with_tools, run_agent

TICKET = {
    "device_id": "P-101",
    "alerts": [
        {"device_id": "P-101", "metric": "出口压力", "value": 1.9, "危险等级": "高"},
        {"device_id": "P-101", "metric": "轴承温度", "value": 68.0, "危险等级": "中"},
    ],
    "history_count": 7,
}


class Recorder:
    """记下工具被调用的参数，并返回固定的资料。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def search(self, query: str, top_k: int = 3) -> list[str]:
        self.calls.append(("search_manual", query, top_k))
        return ["手册原文片段"]

    def count_history(self, device_id: str, metric: str | None = None) -> int:
        self.calls.append(("count_history", device_id, metric))
        return 6


def make_fake_model(reply: dict):
    """只回答一次的假模型，并记下它收到的 messages。"""

    def call_model(messages: list[dict]) -> dict:
        call_model.seen = [dict(message) for message in messages]
        return reply

    return call_model


def test_run_agent_accepts_a_prefilled_question() -> None:
    """run_agent 能接收外面写好的工单说明；不传时仍用 describe_ticket 现写。"""
    with_prefill = make_fake_model({"content": "好", "tool_calls": []})
    without = make_fake_model({"content": "好", "tool_calls": []})

    run_agent(TICKET, with_prefill, {}, question="外面写好的说明")
    run_agent(TICKET, without, {})

    assert with_prefill.seen[1] == {"role": "user", "content": "外面写好的说明"}
    assert without.seen[1]["content"].startswith("设备【P-101】出现以下告警：")


def test_advise_with_tools_checks_manual_even_if_model_calls_nothing() -> None:
    """手册必查：就算模型一件工具都不点，资料也已经在它手里的工单说明里。"""
    rec = Recorder()
    model = make_fake_model({"content": "依据手册……", "tool_calls": []})

    answer = advise_with_tools(TICKET, rec.search, rec.count_history, model)

    assert answer == "依据手册……"
    search_calls = [call for call in rec.calls if call[0] == "search_manual"]
    assert len(search_calls) == 2
    assert "出口压力" in search_calls[0][1]
    assert "轴承温度" in search_calls[1][1]
    question = model.seen[1]["content"]
    assert "手册原文片段" in question


def test_advise_with_tools_leaves_history_to_the_model() -> None:
    """查不查历史由模型决定：模型没点 count_history，代码不替它查。"""
    rec = Recorder()
    model = make_fake_model({"content": "依据手册……", "tool_calls": []})

    advise_with_tools(TICKET, rec.search, rec.count_history, model)

    assert [call[0] for call in rec.calls] == ["search_manual", "search_manual"]
