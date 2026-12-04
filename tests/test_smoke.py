"""巡检数据冒烟测试：验证设备台账与手册数据完整可用。"""

import json
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
MANUALS_DIR = Path(__file__).resolve().parents[1] / "docs" / "manuals"


def load_devices() -> list[dict]:
    with open(DATA_DIR / "devices.json", encoding="utf-8") as f:
        return json.load(f)["devices"]


def test_devices_count():
    """台账应包含 20 台设备。"""
    devices = load_devices()
    assert len(devices) == 20


def test_device_fields_complete():
    """每台设备必须包含核心字段：编号、名称、类型、位置、指标、状态。"""
    required = {"device_id", "name", "type", "location", "metrics", "status"}
    for device in load_devices():
        assert required.issubset(device.keys()), f"设备 {device.get('device_id')} 字段缺失"


def test_device_id_unique_and_metrics_valid():
    """设备编号唯一，且每个指标 min < max。"""
    devices = load_devices()
    ids = [d["device_id"] for d in devices]
    assert len(ids) == len(set(ids)), "设备编号重复"
    for device in devices:
        for metric in device["metrics"]:
            assert metric["min"] < metric["max"], (
                f"{device['device_id']} 指标 {metric['metric']} 阈值非法"
            )


def test_manuals_exist():
    """三份巡检手册齐备，且内容非空。"""
    manuals = list(MANUALS_DIR.glob("*.md"))
    assert len(manuals) == 3
    for manual in manuals:
        assert manual.stat().st_size > 200, f"{manual.name} 内容过短"
