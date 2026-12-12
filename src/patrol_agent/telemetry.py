import json
from datetime import datetime
from random import uniform


def load_devices(path) ->list:
    with open(path, "r", encoding="utf-8") as f:
        devices = json.load(f)["devices"]
    return devices


def simulate_round(devices) ->list:
    readings = []
    timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for device in devices:
        if device["status"] != "运行中":
            continue
        for metric in device["metrics"]:
            reading = {
                "device_id": device["device_id"],
                "metric": metric["metric"],
                "unit": metric["unit"],
                "value": round(uniform(metric["min"], metric["max"]), 2),
                "timestamp": timestamp,
            }
            readings.append(reading)
    return readings
