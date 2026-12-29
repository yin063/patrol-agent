"""M3 第 3 关验收测试（导师写的，别改）：等级为「高」的工单要等人确认，全程离线。"""

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from patrol_agent.graph import build_graph

# P-101 出口压力上限 1.6：读到 1.9 是「高」。
# P-102 轴承温度上限 70：读到 80 是「高」。
# XV-201 阀位开度上限 100：读到 95 落在 90~100 之间，是「中」。
ALERTING = [
    {
        "device_id": "P-101",
        "metrics": [{"metric": "出口压力", "unit": "MPa", "min": 0.8, "max": 1.6}],
        "status": "运行中",
    },
    {
        "device_id": "P-102",
        "metrics": [{"metric": "轴承温度", "unit": "℃", "min": 20, "max": 70}],
        "status": "运行中",
    },
    {
        "device_id": "XV-201",
        "metrics": [{"metric": "阀位开度", "unit": "%", "min": 0, "max": 100}],
        "status": "运行中",
    },
]

HIGH = {
    "device_id": "P-101",
    "metric": "出口压力",
    "unit": "MPa",
    "value": 1.9,
    "timestamp": "2026-12-29 10:00:00",
}
HIGH_2 = {
    "device_id": "P-102",
    "metric": "轴承温度",
    "unit": "℃",
    "value": 80.0,
    "timestamp": "2026-12-29 10:00:00",
}
MEDIUM = {
    "device_id": "XV-201",
    "metric": "阀位开度",
    "unit": "%",
    "value": 95.0,
    "timestamp": "2026-12-29 10:00:00",
}

# 每个测试各建一张新图，所以 thread_id 用同一个名字也不会互相串台。
CONFIG = {"configurable": {"thread_id": "round-1"}}


def fake_advise(ticket: dict) -> str:
    """假师傅：建议里带上设备号，方便看出哪条建议属于哪张工单。"""
    return f"SENTINEL:{ticket['device_id']}"


def run_until_paused(readings: list, monkeypatch):
    """把随机读数换成固定读数，跑到流程停下的地方，返回图和那一刻的快照。"""
    monkeypatch.setattr("patrol_agent.graph.simulate_round", lambda devices: readings)
    graph = build_graph(ALERTING, fake_advise, checkpointer=InMemorySaver())
    graph.invoke({}, CONFIG)
    return graph, graph.get_state(CONFIG)


def test_high_ticket_pauses_and_hands_over_material(monkeypatch) -> None:
    """有「高」工单：流程停在 await_review，交出去的材料里有设备号和模型给的建议。"""
    _graph, snapshot = run_until_paused([HIGH], monkeypatch)
    assert snapshot.next == ("await_review",)
    pending = snapshot.tasks[0].interrupts[0].value
    assert [item["device_id"] for item in pending] == ["P-101"]
    assert pending[0]["advice"] == "SENTINEL:P-101"


def test_approve_keeps_advice_and_marks_ticket(monkeypatch) -> None:
    """人确认：工单标「已确认」，模型那条建议原样保留，流程走到头。"""
    graph, _snapshot = run_until_paused([HIGH], monkeypatch)
    res = graph.invoke(Command(resume={"P-101": "approve"}), CONFIG)
    assert res["tickets"][0]["review"] == "已确认"
    assert res["advice"] == ["SENTINEL:P-101"]
    assert graph.get_state(CONFIG).next == ()


def test_reject_withdraws_advice(monkeypatch) -> None:
    """人驳回：工单标「已驳回」，模型那条建议被撤下，换成带「驳回」字样的提示。"""
    graph, _snapshot = run_until_paused([HIGH], monkeypatch)
    res = graph.invoke(Command(resume={"P-101": "reject"}), CONFIG)
    assert res["tickets"][0]["review"] == "已驳回"
    assert "SENTINEL" not in res["advice"][0]
    assert "驳回" in res["advice"][0]


def test_unmentioned_ticket_is_rejected(monkeypatch) -> None:
    """没人确认就不放行：两张「高」工单，人只回了一张，另一张按驳回处理。"""
    graph, snapshot = run_until_paused([HIGH, HIGH_2], monkeypatch)
    pending = snapshot.tasks[0].interrupts[0].value
    assert [item["device_id"] for item in pending] == ["P-101", "P-102"]
    res = graph.invoke(Command(resume={"P-101": "approve"}), CONFIG)
    by_device = {ticket["device_id"]: ticket for ticket in res["tickets"]}
    assert by_device["P-101"]["review"] == "已确认"
    assert by_device["P-102"]["review"] == "已驳回"
    assert res["advice"][0] == "SENTINEL:P-101"
    assert "SENTINEL" not in res["advice"][1]
    assert "驳回" in res["advice"][1]


def test_medium_ticket_finishes_without_pausing(monkeypatch) -> None:
    """只有「中」工单：不停，直接跑完，工单上没有 review 字段。"""
    monkeypatch.setattr("patrol_agent.graph.simulate_round", lambda devices: [MEDIUM])
    graph = build_graph(ALERTING, fake_advise, checkpointer=InMemorySaver())
    res = graph.invoke({}, CONFIG)
    assert graph.get_state(CONFIG).next == ()
    assert [ticket["device_id"] for ticket in res["tickets"]] == ["XV-201"]
    assert "review" not in res["tickets"][0]
    assert res["advice"] == ["SENTINEL:XV-201"]


def test_only_high_tickets_are_reviewed(monkeypatch) -> None:
    """一轮里既有「高」又有「中」：只有「高」的那张等人确认，另一张原样放行。"""
    graph, snapshot = run_until_paused([HIGH, MEDIUM], monkeypatch)
    pending = snapshot.tasks[0].interrupts[0].value
    assert [item["device_id"] for item in pending] == ["P-101"]
    res = graph.invoke(Command(resume={"P-101": "approve"}), CONFIG)
    by_device = {ticket["device_id"]: ticket for ticket in res["tickets"]}
    assert by_device["P-101"]["review"] == "已确认"
    assert "review" not in by_device["XV-201"]
    assert res["advice"] == ["SENTINEL:P-101", "SENTINEL:XV-201"]


def test_resume_does_not_rerun_earlier_nodes(monkeypatch) -> None:
    """唤醒只重跑停下的那个节点：前面算好的建议不会再调用一次模型。"""
    calls: list[str] = []

    def counting_advise(ticket: dict) -> str:
        calls.append(ticket["device_id"])
        return f"SENTINEL:{ticket['device_id']}"

    monkeypatch.setattr("patrol_agent.graph.simulate_round", lambda devices: [HIGH])
    graph = build_graph(ALERTING, counting_advise, checkpointer=InMemorySaver())
    graph.invoke({}, CONFIG)
    assert calls == ["P-101"]
    graph.invoke(Command(resume={"P-101": "approve"}), CONFIG)
    assert calls == ["P-101"]


def test_without_checkpointer_graph_takes_the_old_path(monkeypatch) -> None:
    """回归：不传 checkpointer 时走老路，不停、不报错，工单上没有 review 字段。"""
    monkeypatch.setattr("patrol_agent.graph.simulate_round", lambda devices: [HIGH])
    res = build_graph(ALERTING, fake_advise).invoke({})
    assert res["tickets"][0]["device_id"] == "P-101"
    assert "review" not in res["tickets"][0]
    assert "__interrupt__" not in res
