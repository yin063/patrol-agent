def create_tickets(alerts) -> list[dict]:
    groups={}
    for alert in alerts:
        if alert["device_id"] in groups:
            groups[alert["device_id"]].append(alert)
        else:
            groups[alert["device_id"]] = [alert]
    tickets = []
    for device_id, device_alerts in groups.items():
            ticket = {
                "device_id": device_id,
                "alerts": device_alerts,
                "timestamp": device_alerts[0]["timestamp"],
                "status":"待处理",
                "level": "高" if any(a["危险等级"] == "高" for a in device_alerts) else "中",
                "num":f"{device_id}_{device_alerts[0]['timestamp']}"

            }
            tickets.append(ticket)
    return tickets



if __name__ == "__main__":
    alerts1 = [
        {"device_id": "P-101", "metric": "出口压力", "unit": "MPa", "index": (0.8, 1.6),
         "value": 1.9, "timestamp": "2026-12-12 16:00:00", "危险等级": "高"},
        {"device_id": "P-101", "metric": "轴承温度", "unit": "℃", "index": (20, 70),
         "value": 68.0, "timestamp": "2026-12-12 16:00:00", "危险等级": "中"},
        {"device_id": "XV-201", "metric": "阀位开度", "unit": "%", "index": (0, 100),
         "value": 95.0, "timestamp": "2026-12-12 16:00:00", "危险等级": "中"},
    ]
    print(create_tickets(alerts1))
