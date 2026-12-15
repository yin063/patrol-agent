from typing import Callable, TypedDict

from langgraph.graph import END, START, StateGraph

from patrol_agent.alerts import check_round
from patrol_agent.telemetry import load_devices, simulate_round
from patrol_agent.tickets import create_tickets


class OverAllState(TypedDict):
    readings: list[dict]
    alerts: list[dict]
    tickets: list[dict]
    advice: list[str]


def build_graph(devices: list[dict], advise_fn: Callable[[dict], str]):
    def poll_readings(state: OverAllState) -> dict:
        return {"readings": simulate_round(devices)}

    def raise_alerts(state: OverAllState) -> dict:
        return {"alerts": check_round(state["readings"], devices)}

    def create_orders(state: OverAllState) -> dict:
        return {"tickets": create_tickets(state["alerts"])}

    def handle_orders(state: OverAllState) -> dict:
        return {"advice": [advise_fn(ticket) for ticket in state["tickets"]]}

    builder = StateGraph(state_schema=OverAllState)

    builder.add_node("poll_readings", poll_readings)
    builder.add_node("raise_alerts", raise_alerts)
    builder.add_node("create_orders", create_orders)
    builder.add_node("handle_orders", handle_orders)

    builder.add_edge(START, "poll_readings")
    builder.add_edge("poll_readings", "raise_alerts")
    builder.add_edge("raise_alerts", "create_orders")
    builder.add_edge("create_orders", "handle_orders")
    builder.add_edge("handle_orders", END)

    return builder.compile()

if __name__ == "__main__":
    # 离线假师傅：只吃一张工单，吐一句建议
    def fake_advise(ticket: dict) -> str:
        return f"假建议：请检查 {ticket['device_id']}"

    # 1. 用假师傅跑图（离线验收）
    devices = load_devices("data/devices.json")
    graph = build_graph(devices, fake_advise)
    res = graph.invoke({})
    print("工单数:", len(res["tickets"]))
    print("建议数:", len(res["advice"]))
    if res["advice"]:
        print("第一条建议:", res["advice"][0])
    else:
        print("本轮无告警，无工单，无建议——这也是正确输出")
