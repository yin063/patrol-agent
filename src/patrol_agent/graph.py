from pathlib import Path
from typing import Callable, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from patrol_agent.alerts import check_round
from patrol_agent.edge_agent import advise
from patrol_agent.rag import LLM_MODEL, build_messages, build_store, make_client
from patrol_agent.telemetry import load_devices, simulate_round
from patrol_agent.tickets import create_tickets


class OverAllState(TypedDict):
    readings: list[dict]
    alerts: list[dict]
    tickets: list[dict]
    advice: list[str]


def build_graph(
    devices: list[dict],
    advise_fn: Callable[[dict], str],
    conn=None,
    checkpointer=None,
):
    """checkpointer：传了才具备「停下来等人确认」的能力，见下方 await_review。"""
    def poll_readings(state: OverAllState) -> dict:
        return {"readings": simulate_round(devices)}

    def raise_alerts(state: OverAllState) -> dict:
        return {"alerts": check_round(state["readings"], devices)}

    def create_orders(state: OverAllState) -> dict:
        return {"tickets": create_tickets(state["alerts"])}

    def handle_orders(state: OverAllState) -> dict:
        return {"advice": [advise_fn(ticket) for ticket in state["tickets"]]}

    def remember(state: OverAllState) -> dict:
        if conn is not None:
            from patrol_agent.history import count_alerts, record_round
            record_round(conn, state["alerts"])
            new_tickets = []
            for ticket in state["tickets"]:
                new_ticket = dict(ticket)
                new_ticket["history_count"] = count_alerts(conn, ticket["device_id"])
                new_tickets.append(new_ticket)
            return {"tickets": new_tickets}
        return {}

    def needs_review(state: OverAllState) -> str:
        for ticket in state["tickets"] :
            if ticket.get("level") == "高" or ticket.get("危险等级") == "高":
                return "await_review"
        return END


    def await_review(state: OverAllState) -> dict:
        tickets = state.get("tickets", [])
        advice = state.get("advice", [])
        high_indices = [
        i for i, t in enumerate(tickets)
        if t.get("level") == "高" or t.get("危险等级") == "高"
    ]
        review_items = [
            {"device_id": tickets[i]["device_id"],
             "advice": advice[i] if i < len(advice) else "",}
             for i in high_indices
            ]
        decisions = interrupt(review_items)
        new_tickets = [dict(t) for t in tickets]
        new_advice = list(advice)
        for i in high_indices:
            device_id = new_tickets[i]["device_id"]
            decision = decisions.get(device_id)

            if decision == "approve":
                new_tickets[i]["review"] = "已确认"
            else:
                new_tickets[i]["review"] = "已驳回"
                if i < len(new_advice):
                    new_advice[i] = "[人工已驳回] 暂不执行该处置建议"

        return {"tickets": new_tickets, "advice": new_advice}

    builder = StateGraph(state_schema=OverAllState)

    builder.add_node("poll_readings", poll_readings)
    builder.add_node("raise_alerts", raise_alerts)
    builder.add_node("create_orders", create_orders)
    builder.add_node("handle_orders", handle_orders)
    builder.add_node("remember", remember)

    builder.add_edge(START, "poll_readings")
    builder.add_edge("poll_readings", "raise_alerts")
    builder.add_edge("raise_alerts", "create_orders")
    builder.add_edge("create_orders", "remember")
    builder.add_edge("remember", "handle_orders")
    if checkpointer is not None:
        # interrupt 靠 checkpointer 记下「停在哪」。没有它，流程停住后唤不醒，
        # 所以不传 checkpointer 的图不建这条岔路，照老路直接结束。
        builder.add_node("await_review", await_review)
        builder.add_conditional_edges(
            "handle_orders",
            needs_review,
            {"await_review": "await_review", END: END},
        )
    else:
        builder.add_edge("handle_orders", END)

    return builder.compile(checkpointer=checkpointer)

def main() -> None:
    # 1. 设备台账
    PROJECT_ROOT = Path(__file__).resolve().parents[2]
    DEVICES_PATH = PROJECT_ROOT / "data" / "devices.json"
    devices = load_devices(str(DEVICES_PATH))
    # 2. 真客户端 + 真向量库
    client = make_client()
    store = build_store(client)

    # 3. 把 store 的检索包装成 advise 需要的 search(query, top_k) -> list[str]
    def real_search(query: str, top_k: int = 3) -> list[str]:
        if hasattr(store, "search_with_scores"):
            hits = store.search_with_scores(query, top_k=top_k)
            return [text for text, _score in hits]
        return store.search(query, top_k=top_k)

    # 4. 真 ask_fn：拼 messages，调 qwen2.5，返回纯 content
    def real_ask(question: str, context: str) -> str:
        messages = build_messages(question, context)
        resp = client.chat.completions.create(
            model=LLM_MODEL,
            messages=messages,
        )
        return resp.choices[0].message.content

    # 5. 适配成一参数 advise_fn(ticket)
    def real_advise_one(ticket: dict) -> str:
        return advise(ticket, real_search, real_ask)

    # 6. 组图并一键执行
    graph = build_graph(devices, real_advise_one)
    res = graph.invoke({})

    print("读数条数:", len(res.get("readings", [])))
    print("告警条数:", len(res.get("alerts", [])))
    print("工单数:", len(res.get("tickets", [])))
    print("\n真实处置建议:")
    for i, item in enumerate(res.get("advice", []), 1):
        print(f"[{i}] {item}\n")

if __name__ == "__main__":
    main()

    # # 离线假师傅：只吃一张工单，吐一句建议
    # def fake_advise(ticket: dict) -> str:
    #     return f"假建议：请检查 {ticket['device_id']}"

    # # 1. 用假师傅跑图（离线验收）

    # graph = build_graph(devices, fake_advise)
    # res = graph.invoke({})
    # print("工单数:", len(res["tickets"]))
    # print("建议数:", len(res["advice"]))
    # if res["advice"]:
    #     print("第一条建议:", res["advice"][0])
    # else:
    #     print("本轮无告警，无工单，无建议——这也是正确输出")
