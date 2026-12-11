"""alerts 验收测试（导师写的，别改）：纯逻辑，不联网、不读文件。"""

from __future__ import annotations

from patrol_agent.alerts import check_reading, check_round

# 故意把「轴承温度」放在前面：一条读数只测一个指标，
# 必须找到匹配的那把尺子，而不是拿第一把尺子瞎比。
PUMP = {
    "device_id": "P-101",
    "name": "1号循环泵",
    "status": "运行中",
    "metrics": [
        {"metric": "轴承温度", "unit": "℃", "min": 20, "max": 70},
        {"metric": "出口压力", "unit": "MPa", "min": 0.8, "max": 1.6},
    ],
}

ALERT_FIELDS = {
    "device_id",
    "metric",
    "unit",
    "index",
    "value",
    "timestamp",
    "危险等级",
}


def make_reading(value: float, metric: str = "出口压力",
                 device_id: str = "P-101",
                 timestamp: str = "2026-12-11 20:00:00") -> dict:
    return {
        "device_id": device_id,
        "metric": metric,
        "unit": "MPa",
        "value": value,
        "timestamp": timestamp,
    }


def test_high_when_value_above_max() -> None:
    """1.9 超过上限 1.6 → 高。"""
    alert = check_reading(make_reading(1.9), PUMP)
    assert alert is not None
    assert alert["危险等级"] == "高"


def test_high_when_value_below_min() -> None:
    """0.5 低于下限 0.8 → 高（别忘了下限这半边）。"""
    alert = check_reading(make_reading(0.5), PUMP)
    assert alert is not None
    assert alert["危险等级"] == "高"


def test_medium_when_value_near_max() -> None:
    """1.5 超过预警线 0.9×1.6=1.44 但没破上限 → 中。"""
    alert = check_reading(make_reading(1.5), PUMP)
    assert alert is not None
    assert alert["危险等级"] == "中"


def test_none_when_value_normal() -> None:
    """1.0 在 [0.8, 1.44) 的安全区 → 不告警。"""
    assert check_reading(make_reading(1.0), PUMP) is None


def test_alert_has_seven_fields() -> None:
    """高、中两档告警都得装满七件套，中级不许缺斤短两。"""
    for value, level in [(1.9, "高"), (1.5, "中")]:
        alert = check_reading(make_reading(value), PUMP)
        assert alert is not None
        assert set(alert) == ALERT_FIELDS
        assert alert["危险等级"] == level


def test_facts_from_reading_standard_from_device() -> None:
    """事实归读数：value/timestamp 用读数自己的；
    标准归台账：unit/index 用指标定义里的。"""
    reading = make_reading(1.9, timestamp="2026-12-11 21:30:00")
    alert = check_reading(reading, PUMP)
    assert alert is not None
    assert alert["value"] == 1.9
    assert alert["timestamp"] == "2026-12-11 21:30:00"
    assert alert["unit"] == "MPa"
    assert alert["index"] == (0.8, 1.6)


def test_matching_metric_not_first_metric() -> None:
    """读数是「出口压力」：就算台账里轴承温度排在第一，
    也必须拿出口压力的量程 (0.8, 1.6) 来判，1.9 不能拿去和 20 比下限。"""
    alert = check_reading(make_reading(1.9), PUMP)
    assert alert is not None
    assert alert["metric"] == "出口压力"
    assert alert["index"] == (0.8, 1.6)
    assert alert["危险等级"] == "高"


def test_check_round_collects_only_alerts() -> None:
    """一轮里 1.9 高、1.0 正常、0.5 高 → 收 2 条，正常的必须被过滤。"""
    readings = [make_reading(1.9), make_reading(1.0), make_reading(0.5)]
    alerts = check_round(readings, [PUMP])
    assert len(alerts) == 2
    assert {a["危险等级"] for a in alerts} == {"高"}


def test_check_round_skips_unknown_device() -> None:
    """读数里的设备台账里没有 → next 找不到人、None 兜底，不崩、不告警。"""
    readings = [make_reading(1.9, device_id="P-999")]
    assert check_round(readings, [PUMP]) == []
