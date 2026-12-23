"""graph 验收测试（导师写的，别改）：不开 Ollama，全部走注入的假 advise_fn。"""

from __future__ import annotations

from pathlib import Path

from patrol_agent.graph import OverAllState, build_graph
from patrol_agent.history import count_alerts, init_db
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

def test_remember_adds_history_count(tmp_path):
    from patrol_agent.history import init_db
    conn = init_db(tmp_path / "test.db")
    graph = build_graph(load_devices(DEVICES_PATH), fake_advise, conn=conn)
    res = graph.invoke({})
    for ticket in res["tickets"]:
        assert "history_count" in ticket


# ---- M3 第 1 关：师傅看历史（导师补的验收测试）----

ALERTING = [
    {
        "device_id": "P-101",
        "metrics": [
            {"metric": "出口压力", "unit": "MPa", "min": 0.8, "max": 1.6},
            {"metric": "轴承温度", "unit": "℃", "min": 20, "max": 70},
        ],
        "status": "运行中",
    }
]


def reading(metric: str, unit: str, value: float) -> dict:
    """手造一条读数，绕开随机模拟，让每轮告警完全确定。"""
    return {
        "device_id": "P-101",
        "metric": metric,
        "unit": unit,
        "value": value,
        "timestamp": "2026-12-23 10:00:00",
    }


def force_readings(monkeypatch, readings: list) -> None:
    """把图里的随机模拟换成固定读数。"""
    monkeypatch.setattr("patrol_agent.graph.simulate_round", lambda devices: readings)


def test_history_count_includes_current_round(tmp_path, monkeypatch) -> None:
    """数字的含义：该设备累计告警条数，含本次。

    新库第一轮，它正好等于这张工单本轮的告警条数。
    """
    force_readings(
        monkeypatch,
        [reading("出口压力", "MPa", 1.9), reading("轴承温度", "℃", 68.0)],
    )
    conn = init_db(tmp_path / "history.db")
    res = build_graph(ALERTING, fake_advise, conn=conn).invoke({})
    assert len(res["tickets"]) == 1
    assert res["tickets"][0]["history_count"] == 2


def test_history_count_grows_across_rounds(tmp_path, monkeypatch) -> None:
    """同一设备下一轮再告警，数字必须变大，库里也多一条。"""
    force_readings(monkeypatch, [reading("出口压力", "MPa", 1.9)])
    conn = init_db(tmp_path / "history.db")
    graph = build_graph(ALERTING, fake_advise, conn=conn)
    first = graph.invoke({})["tickets"][0]["history_count"]
    second = graph.invoke({})["tickets"][0]["history_count"]
    assert (first, second) == (1, 2)
    assert count_alerts(conn, "P-101") == 2


def test_without_conn_tickets_have_no_history_count(monkeypatch) -> None:
    """回归：不传 conn 时，老行为一个字节都不变。"""
    force_readings(monkeypatch, [reading("出口压力", "MPa", 1.9)])
    res = build_graph(ALERTING, fake_advise).invoke({})
    assert "history_count" not in res["tickets"][0]
