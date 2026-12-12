
def check_reading(reading, device) -> dict | None:
        for metric_def in device["metrics"]:
            if metric_def["metric"] == reading["metric"]:
                if reading["value"] >= metric_def["max"] or reading["value"] <= metric_def["min"]:
                    return  {
                "device_id": reading["device_id"],
                "metric": metric_def["metric"],
                "unit": metric_def["unit"],
                "index": (metric_def["min"], metric_def["max"]),
                "value": reading["value"],
                "timestamp": reading["timestamp"],
                "危险等级": "高"
                }
                elif (
                reading["value"] < metric_def["max"]
                and reading["value"] > 0.9 * metric_def["max"]):
                    return {
                "device_id": reading["device_id"],
                "metric": metric_def["metric"],
                "unit": metric_def["unit"],
                "index": (metric_def["min"], metric_def["max"]),
                "value": reading["value"],
                "timestamp": reading["timestamp"],
                "危险等级": "中"
                }
                else:
                    return None



def check_round(readings, devices) -> list[dict]:
    alerts = []
    for reading in readings:
        device = next((d for d in devices if d["device_id"] == reading["device_id"]), None)
        if device:
            alert = check_reading(reading, device)
            if alert:
                alerts.append(alert)
    return alerts
