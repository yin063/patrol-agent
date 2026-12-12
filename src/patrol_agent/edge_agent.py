def build_query(ticket) -> str:
    metric = ticket["alerts"][0]["metric"]
    return f"{metric}异常 处理"



def suggest_actions(ticket, search) -> list:
    query = build_query(ticket)
    return search(query,3)

def fake_search(query, top_k=3):
    print("收到查询:", query)
    return ["假片段1: 出口压力超限应检查泵入口滤网", "假片段2: ...", "假片段3: ..."]

if __name__ == "__main__":
    ticket = {
        "device_id": "P-101",
        "alerts": [ {
                "device_id": "P-101",
                "metric": "出口压力",
                "unit": "MPa",
                "index": (0.8, 1.6),
                "value": 1.85,
                "timestamp": "2026-12-12 16:00:00",
                "危险等级": "高"
            }],
        "timestamp": "2026-12-12 16:00:00",
        "status": "待处理",
        "level": "高",
        "num": "P-101_2026-12-12 16:00:00",
    }
    actions = suggest_actions(ticket, fake_search)
    print("建议操作:", actions)
