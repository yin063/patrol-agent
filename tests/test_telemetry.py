"""telemetry 验收测试（导师写的，别改）：纯逻辑，不联网。"""

from __future__ import annotations

import pytest

from patrol_agent.telemetry import load_devices, simulate_round

DEVICES_PATH = "data/devices.json"


@pytest.fixture(scope="module")
def devices() -> list[dict]:
    return load_devices(DEVICES_PATH)


def test_load_devices_reads_20_devices(devices: list[dict]) -> None:
    """台账 20 台，每台带 device_id / status / metrics。"""
    assert len(devices) == 20
    for d in devices:
        assert d["device_id"]
        assert d["status"] in {"运行中", "备用的", "关闭"}
        assert d["metrics"]


def test_simulate_round_returns_22_readings(devices: list[dict]) -> None:
    """运行中 18 台：4 台泵 × 2 指标 + 其余 14 台 × 1 = 22 条。"""
    readings = simulate_round(devices)
    assert len(readings) == 22


def test_reading_has_five_fields(devices: list[dict]) -> None:
    """每条读数五个字段：device_id / metric / unit / value / timestamp。"""
    readings = simulate_round(devices)
    assert set(readings[0]) == {"device_id", "metric", "unit", "value", "timestamp"}


def test_values_within_range(devices: list[dict]) -> None:
    """每条 value 必须落在台账里该设备该指标的 [min, max] 内。"""
    readings = simulate_round(devices)
    ranges = {
        (d["device_id"], m["metric"]): (m["min"], m["max"])
        for d in devices
        for m in d["metrics"]
    }
    for r in readings:
        lo, hi = ranges[(r["device_id"], r["metric"])]
        assert lo <= r["value"] <= hi


def test_round_shares_one_timestamp(devices: list[dict]) -> None:
    """一轮一个时间戳：22 条读数时间完全相同。"""
    readings = simulate_round(devices)
    assert len({r["timestamp"] for r in readings}) == 1


def test_two_rounds_differ(devices: list[dict]) -> None:
    """随机性：两轮读数不会一模一样。"""
    assert simulate_round(devices) != simulate_round(devices)


def test_only_running_devices_report(devices: list[dict]) -> None:
    """备用（P-104）和关闭（XV-204）的设备不出现在读数里。"""
    readings = simulate_round(devices)
    ids = {r["device_id"] for r in readings}
    assert "P-104" not in ids
    assert "XV-204" not in ids
