from fastapi.testclient import TestClient

from patrol_agent.history import init_db
from patrol_agent.server import create_app

OFFLINE = [
    {
        "device_id": "P-999",
        "metrics": [{"metric": "出口压力", "unit": "MPa", "min": 0.8, "max": 1.6}],
        "status": "检修中",
    }
]


def test_round_offline_device_returns_empty() -> None:
    """检修中设备 → 注册 /round，返回四空。"""
    app = create_app(
        client=None, store=None,
        devices=OFFLINE,
        advise_fn=lambda ticket: f"检修设备{ticket['device_id']}"
    )
    resp = TestClient(app).post("/round")
    assert resp.status_code == 200
    assert resp.json() == {
        "readings": [],
        "alerts": [],
        "tickets": [],
        "advice": [],
    }


def test_round_not_registered_returns_404() -> None:
    """没传 devices/advise_fn → /round 压根不存在，404。"""
    app = create_app(client=None, store=None)
    resp = TestClient(app).post("/round")
    assert resp.status_code == 404


def test_round_records_history_across_requests(tmp_path, monkeypatch) -> None:
    """连点两次巡检一轮：第二次的工单带着累计告警数。

    FastAPI 把普通 def 路由放进线程池执行，数据库连接因此会在
    另一个线程里被使用。init_db 里的 check_same_thread=False
    就是为这种情况准备的：去掉它，这条测试会抛 ProgrammingError。
    """
    monkeypatch.setattr(
        "patrol_agent.graph.simulate_round",
        lambda devices: [
            {
                "device_id": "P-101",
                "metric": "出口压力",
                "unit": "MPa",
                "value": 1.9,
                "timestamp": "2026-12-23 10:00:00",
            }
        ],
    )
    conn = init_db(tmp_path / "patrol.db")
    app = create_app(
        client=None,
        store=None,
        devices=[
            {
                "device_id": "P-101",
                "metrics": [{"metric": "出口压力", "unit": "MPa", "min": 0.8, "max": 1.6}],
                "status": "运行中",
            }
        ],
        advise_fn=lambda ticket: f"历史 {ticket['history_count']} 条",
        conn=conn,
    )
    client = TestClient(app)
    first = client.post("/round").json()
    second = client.post("/round").json()
    assert first["tickets"][0]["history_count"] == 1
    assert second["tickets"][0]["history_count"] == 2
    assert second["advice"] == ["历史 2 条"]
