from fastapi.testclient import TestClient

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
