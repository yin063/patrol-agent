"""graph 验收测试（导师写的，别改）：不开 Ollama，全部走注入的假 advise_fn。"""

from __future__ import annotations

from pathlib import Path

from patrol_agent.graph import OverAllState, build_graph
from patrol_agent.telemetry import load_devices

DEVICES_PATH = Path(__file__).resolve().parents[1] / "data" / "devices.json"


def fake_advise(ticket: dict) -> str:
    """假师傅：建议里带上设备号，方便断言它被喂了正确的工单。"""
    return f"SENTINEL:{ticket['device_id']}"


def invoke_once(devices):
    """公共小工具：建图 + 空状态跑一轮，返回最终 state。"""
    graph = build_graph(devices, fake_advise)
    return graph.invoke({})


def test_state_has_all_four_keys() -> None:
    """公共池子四把钥匙一把不能少。"""
    res = invoke_once(load_devices(DEVICES_PATH))
    for key in ("readings", "alerts", "tickets", "advice"):
        assert key in res, f"state 缺字段: {key}"


def test_readings_count_is_22() -> None:
    """18 台运行中设备的指标加起来应是 22 条读数（和第 1 关锚点一致）。"""
    res = invoke_once(load_devices(DEVICES_PATH))
    assert len(res["readings"]) == 22


def test_advice_count_matches_tickets() -> None:
    """核心不变量：每张工单恰好一条建议，一条不多一条不少。"""
    res = invoke_once(load_devices(DEVICES_PATH))
    assert len(res["advice"]) == len(res["tickets"])
    for ticket, advice in zip(res["tickets"], res["advice"]):
        assert f"SENTINEL:{ticket['device_id']}" == advice


def test_all_offline_devices_produce_empty_pipeline() -> None:
    """零分支：设备全都不在运行 → 读数/告警/工单/建议四空。"""
    offline = [
        {
            "device_id": "P-999",
            "metrics": [{"metric": "出口压力", "unit": "MPa", "min": 0.8, "max": 1.6}],
            "status": "检修中",
        }
    ]
    res = invoke_once(offline)
    assert res["readings"] == []
    assert res["alerts"] == []
    assert res["tickets"] == []
    assert res["advice"] == []


def test_overall_state_is_typeddict() -> None:
    """State 定义合法：四个字段都在。"""
    hints = OverAllState.__annotations__
    assert set(hints) == {"readings", "alerts", "tickets", "advice"}
