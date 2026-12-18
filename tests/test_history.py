"""history 验收测试（导师写的，别改）：全部用临时库，不碰 data/ 下的真库。"""

from __future__ import annotations

from pathlib import Path

from patrol_agent.history import count_alerts, init_db, record_round


def alert(device_id: str, metric: str, level: str = "高") -> dict:
    """造一条七件套形状的告警。"""
    return {
        "device_id": device_id,
        "metric": metric,
        "unit": "MPa",
        "index": (0.8, 1.6),
        "value": 1.9,
        "timestamp": "2026-12-19 00:00:00",
        "危险等级": level,
    }


def test_init_db_creates_empty_table(tmp_path: Path) -> None:
    """建表成功：空库能查，COUNT 为 0。"""
    conn = init_db(tmp_path / "t.db")
    cur = conn.execute("SELECT COUNT(*) FROM alerts")
    assert cur.fetchone()[0] == 0
    conn.close()


def test_record_and_count(tmp_path: Path) -> None:
    """记账+数数：P-101 两条不同指标 + PT-304 一条。"""
    conn = init_db(tmp_path / "t.db")
    record_round(
        conn,
        [
            alert("P-101", "出口压力"),
            alert("P-101", "轴承温度", "中"),
            alert("PT-304", "表压"),
        ],
    )
    assert count_alerts(conn, "P-101") == 2
    assert count_alerts(conn, "P-101", metric="出口压力") == 1
    assert count_alerts(conn, "XV-201") == 0
    conn.close()


def test_record_round_twice_accumulates(tmp_path: Path) -> None:
    """两轮各记一次 → 历史累加。这就是"记账"的意义。"""
    conn = init_db(tmp_path / "t.db")
    record_round(conn, [alert("P-101", "出口压力")])
    record_round(conn, [alert("P-101", "出口压力")])
    assert count_alerts(conn, "P-101") == 2
    conn.close()


def test_record_round_empty_is_noop(tmp_path: Path) -> None:
    """空告警轮 → 一条不记，也不报错（空进空出的老规矩）。"""
    conn = init_db(tmp_path / "t.db")
    record_round(conn, [])
    assert count_alerts(conn, "P-101") == 0
    conn.close()


def test_init_db_respects_path(tmp_path: Path) -> None:
    """防"参数被骗"复发：传哪个路径就建哪个库，不自作主张。"""
    db_file = tmp_path / "demo.db"
    conn = init_db(db_file)
    record_round(conn, [alert("P-101", "出口压力")])
    conn.close()
    assert db_file.exists()
    assert (tmp_path / "t.db").exists() is False
