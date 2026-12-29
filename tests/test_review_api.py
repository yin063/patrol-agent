"""M3 第 3 关第二步验收测试（导师写的，别改）：/round 停下等人，/round/review 唤醒。"""

from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from patrol_agent.server import create_app

ALERTING = [
    {
        "device_id": "P-101",
        "metrics": [{"metric": "出口压力", "unit": "MPa", "min": 0.8, "max": 1.6}],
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
MEDIUM = {
    "device_id": "XV-201",
    "metric": "阀位开度",
    "unit": "%",
    "value": 95.0,
    "timestamp": "2026-12-29 10:00:00",
}


def make_client(monkeypatch, readings: list) -> TestClient:
    """固定本轮读数，建一个带检查点器的服务；假师傅的建议里带设备号。"""
    monkeypatch.setattr("patrol_agent.graph.simulate_round", lambda devices: readings)
    app = create_app(
        client=None,
        store=None,
        devices=ALERTING,
        advise_fn=lambda ticket: f"SENTINEL:{ticket['device_id']}",
        checkpointer=InMemorySaver(),
    )
    return TestClient(app)


def approve_body(thread_id: str) -> dict:
    return {"thread_id": thread_id, "decisions": {"P-101": "approve"}}


def test_high_ticket_makes_round_wait_for_review(monkeypatch) -> None:
    """有「高」工单：/round 停下等人，响应里带 thread_id 和要人看的材料。"""
    client = make_client(monkeypatch, [HIGH])
    data = client.post("/round").json()
    assert data["status"] == "waiting_review"
    assert data["thread_id"]
    assert [(item["device_id"], item["advice"]) for item in data["pending"]] == [
        ("P-101", "SENTINEL:P-101")
    ]
    assert "review" not in data["tickets"][0]


def test_medium_ticket_round_keeps_the_old_response(monkeypatch) -> None:
    """只有「中」工单：不停，响应和以前一样只有四个键。"""
    client = make_client(monkeypatch, [MEDIUM])
    data = client.post("/round").json()
    assert set(data) == {"readings", "alerts", "tickets", "advice"}
    assert data["advice"] == ["SENTINEL:XV-201"]


def test_approve_resumes_the_round(monkeypatch) -> None:
    """班长确认：这一轮接着跑完，工单标「已确认」，建议原样保留。"""
    client = make_client(monkeypatch, [HIGH])
    thread_id = client.post("/round").json()["thread_id"]
    resp = client.post("/round/review", json=approve_body(thread_id))
    assert resp.status_code == 200
    data = resp.json()
    assert data["tickets"][0]["review"] == "已确认"
    assert data["advice"] == ["SENTINEL:P-101"]
    assert "status" not in data


def test_reject_resumes_the_round(monkeypatch) -> None:
    """班长驳回：这一轮接着跑完，工单标「已驳回」，建议被撤下。"""
    client = make_client(monkeypatch, [HIGH])
    thread_id = client.post("/round").json()["thread_id"]
    resp = client.post(
        "/round/review", json={"thread_id": thread_id, "decisions": {"P-101": "reject"}}
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["tickets"][0]["review"] == "已驳回"
    assert "SENTINEL" not in data["advice"][0]
    assert "驳回" in data["advice"][0]


def test_review_with_unknown_thread_id_returns_409(monkeypatch) -> None:
    """编号对不上：没有任何一轮在等这个编号，拒绝。"""
    client = make_client(monkeypatch, [HIGH])
    resp = client.post("/round/review", json=approve_body("no-such-round"))
    assert resp.status_code == 409


def test_review_twice_returns_409(monkeypatch) -> None:
    """同一轮已经确认过：再提交一次，拒绝。"""
    client = make_client(monkeypatch, [HIGH])
    thread_id = client.post("/round").json()["thread_id"]
    assert client.post("/round/review", json=approve_body(thread_id)).status_code == 200
    assert client.post("/round/review", json=approve_body(thread_id)).status_code == 409


def test_review_with_empty_decisions_returns_422(monkeypatch) -> None:
    """空的决定表会被当成「没有唤醒」，流程原地不动：在门口就拒掉。"""
    client = make_client(monkeypatch, [HIGH])
    thread_id = client.post("/round").json()["thread_id"]
    resp = client.post("/round/review", json={"thread_id": thread_id, "decisions": {}})
    assert resp.status_code == 422
