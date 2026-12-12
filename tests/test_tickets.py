"""tickets 验收测试（导师写的，别改）：纯逻辑，不联网、不读文件。"""

from __future__ import annotations

from patrol_agent.tickets import create_tickets

TICKET_FIELDS = {"device_id", "alerts", "timestamp", "status", "level", "num"}


def alert(device_id: str, level: str, timestamp: str = "2026-12-12 16:00:00") -> dict:
    """造一条七件套告警，只填工单关心的字段。"""
    return {
        "device_id": device_id,
        "metric": "出口压力",
        "unit": "MPa",
        "index": (0.8, 1.6),
        "value": 1.9,
        "timestamp": timestamp,
        "危险等级": level,
    }


def test_empty_alerts_returns_no_tickets() -> None:
    """平安无事的一轮：空进空出。"""
    assert create_tickets([]) == []


def test_same_device_alerts_merge_into_one_ticket() -> None:
    """同设备两条告警 → 一张工单、alerts 里装 2 条。"""
    tickets = create_tickets([alert("P-101", "高"), alert("P-101", "中")])
    assert len(tickets) == 1
    assert len(tickets[0]["alerts"]) == 2


def test_different_devices_get_own_tickets() -> None:
    """两台设备各一张，不混单。"""
    tickets = create_tickets([alert("P-101", "高"), alert("XV-201", "中")])
    assert len(tickets) == 2
    assert {t["device_id"] for t in tickets} == {"P-101", "XV-201"}


def test_level_high_beats_medium() -> None:
    """组里只要有一条“高”，整张工单就是“高”。"""
    tickets = create_tickets([alert("P-101", "中"), alert("P-101", "高")])
    assert tickets[0]["level"] == "高"


def test_level_medium_when_no_high() -> None:
    """全是“中” → 工单“中”。"""
    tickets = create_tickets([alert("XV-201", "中"), alert("XV-201", "中")])
    assert tickets[0]["level"] == "中"


def test_ticket_has_six_fields() -> None:
    """六件事齐全：设备 / 明细 / 时间 / 状态 / 级别 / 工单号。"""
    tickets = create_tickets([alert("P-101", "高")])
    assert set(tickets[0]) == TICKET_FIELDS
    assert tickets[0]["status"] == "待处理"


def test_ticket_timestamp_comes_from_alert() -> None:
    """发现时间用告警自带的，不许现造。"""
    tickets = create_tickets([alert("P-101", "高", "2026-12-12 20:00:00")])
    assert tickets[0]["timestamp"] == "2026-12-12 20:00:00"


def test_ticket_numbers_unique() -> None:
    """同一轮内两台设备 → 工单号不撞。"""
    tickets = create_tickets([alert("P-101", "高"), alert("XV-201", "中")])
    assert len({t["num"] for t in tickets}) == 2


def test_ticket_numbers_unique_across_rounds() -> None:
    """防撞号的灵魂：同一设备不同两轮 → 工单号不同。"""
    first = create_tickets([alert("P-101", "高", "2026-12-12 16:00:00")])
    second = create_tickets([alert("P-101", "高", "2026-12-12 17:00:00")])
    assert first[0]["num"] != second[0]["num"]
