
import sqlite3
from pathlib import Path


def init_db(path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.execute('''CREATE TABLE IF NOT EXISTS alerts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        device_id TEXT, metric TEXT, level TEXT, value REAL, timestamp TEXT
    )''')
    conn.commit()
    return conn

def record_round(conn, alerts):
    sql = """
        INSERT INTO alerts (device_id, metric, level, value, timestamp)
        VALUES (?, ?, ?, ?, ?)
    """
    for alert in alerts:
        level = alert.get("危险等级") or alert.get("level", "")
        conn.execute(
            sql,
            (
                alert["device_id"],
                alert["metric"],
                level,
                alert["value"],
                alert["timestamp"],
            ),
        )
    conn.commit()

def count_alerts(conn, device_id, metric=None) -> int:
    if metric is None:
        cur = conn.execute(
            "SELECT COUNT(*) FROM alerts WHERE device_id = ?",
            (device_id,),
        )
    else:
        cur = conn.execute(
            "SELECT COUNT(*) FROM alerts WHERE device_id = ? AND metric = ?",
            (device_id, metric),
        )
    return cur.fetchone()[0]



if __name__ == "__main__":

    demo_db = Path("data/patrol_demo.db")
    demo_db.unlink(missing_ok=True)  # 保证每次自测从干净库开始

    conn = init_db(demo_db)

    alerts = [
        {
            "device_id": "P-101",
            "metric": "出口压力",
            "value": 1.85,
            "timestamp": "2026-12-18 10:00:00",
            "危险等级": "高",
        },
        {
            "device_id": "P-101",
            "metric": "轴承温度",
            "value": 80.5,
            "timestamp": "2026-12-18 10:00:00",
            "危险等级": "中",
        },
        {
            "device_id": "PT-304",
            "metric": "表压",
            "value": 0.6,
            "timestamp": "2026-12-18 10:00:00",
            "危险等级": "高",
        },
    ]

    record_round(conn, alerts)

    assert count_alerts(conn, "P-101") == 2
    assert count_alerts(conn, "P-101", metric="出口压力") == 1
    assert count_alerts(conn, "XV-201") == 0

    print("history.py 自测通过")
    conn.close()
