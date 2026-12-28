"""
tool calling 换了一种分工：
  1. 把工具清单（TOOLS）连同工单一起发给模型；
  2. 模型不直接回答，而是"点名"要调用哪个工具、参数填什么；
  3. 我们照着执行，把结果以 role="tool" 的消息追加进对话；
  4. 再问一次模型，直到它不再点工具、给出最终建议。

核心循环 run_agent 只跟纯字典打交道。OpenAI SDK 的响应对象在门口用
response_to_dict 压成字典，所以离线测试可以用假模型，不需要联网。
"""

from __future__ import annotations

import json
from collections.abc import Callable

from patrol_agent.edge_agent import fallback_advice

AGENT_SYSTEM_PROMPT = (
    "你是工厂设备巡检专家。收到工单后，先判断还需要哪些信息："
    "手册资料已随工单附上；需要更具体的段落时，再用 search_manual 查巡检手册；"
    "写建议之前，必须对工单里的每个指标各调用一次 count_history，查该指标的历史告警次数；"
    "信息足够后，依据手册原文写出处置建议，资料里没有的不要编造。"
)

# 工具清单：发给模型的"菜单"，告诉它每件工具是干什么的、要填什么参数。
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_manual",
            "description": "按关键词检索巡检手册，返回最相关的若干段原文。",
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {"type": "string", "description": "检索关键词，例如：出口压力 超限"},
                    "top_k": {"type": "integer", "description": "返回的段数，默认 3"},
                },
                "required": ["keyword"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "count_history",
            "description": "查询某台设备的累计告警条数，可以限定到单个指标。",
            "parameters": {
                "type": "object",
                "properties": {
                    "device_id": {"type": "string", "description": "设备编号，例如：P-101"},
                    "metric": {
                        "type": "string",
                        "description": "指标名称，可不填；不填则统计该设备全部告警",
                    },
                },
                "required": ["device_id"],
            },
        },
    },
]


def describe_ticket(ticket: dict) -> str:
    """把工单写成给模型看的说明：每一条告警都写到，不只写第一条。"""
    lines = [f"设备【{ticket['device_id']}】出现以下告警："]
    for alert in ticket["alerts"]:
        level = alert.get("危险等级") or alert.get("level") or "未知"
        lines.append(f"- 指标【{alert['metric']}】当前值【{alert['value']}】，{level}级")
    history_count = ticket.get("history_count")
    if history_count is not None:
        lines.append(f"该设备历史累计告警 {history_count} 条（含本次）。")
    lines.append("请给出处置建议。")
    return "\n".join(lines)


def make_tools(search: Callable, count_history: Callable) -> dict[str, Callable]:
    """工具注册表：模型点的名字 → 真正干活的函数。

    search(query, top_k) 和 count_history(device_id, metric=None) 由外面注入，
    这里只负责把工具名和参数名对上（依赖注入，和 advise 的 search/ask_fn 一个道理）。
    """
    def search_manual(keyword: str, top_k: int = 3) -> list[str]:
        return search(keyword, top_k)

    def query_history(device_id: str, metric: str | None = None) -> int:
        return count_history(device_id, metric)

    return {"search_manual": search_manual, "count_history": query_history}


def response_to_dict(response) -> dict:
    """适配器：把 OpenAI SDK 的响应对象压成纯字典。

    输出固定长这样：
        {"content": 文本或 None,
         "tool_calls": [{"id": ..., "name": ..., "arguments": {参数字典}}]}
    """
    message = response.choices[0].message
    return {
        "content": message.content,
        "tool_calls": [
            {
                "id": call.id,
                "name": call.function.name,
                "arguments": json.loads(call.function.arguments or "{}"),
            }
            for call in (message.tool_calls or [])
        ],
    }


def run_agent(
    ticket: dict, call_model: Callable, tools: dict, max_steps: int = 4, question: str | None = None
) -> str:
    """核心循环：把工单和工具清单发给模型，按它点的工具调用，直到模型不再点工具.

    question 是发给模型的第一条工单说明；不传时用 describe_ticket(ticket) 现写一份。
    外面可以先把手册资料拼好再传进来，这样资料在第一轮就在模型手里。
    """
    messages = [
        {"role": "system", "content": AGENT_SYSTEM_PROMPT},
        {"role": "user", "content": question or describe_ticket(ticket)},
    ]
    for _ in range(max_steps):
        reply = call_model(messages)
        if not reply["tool_calls"]:
            return reply["content"]
        messages.append(
            {"role": "assistant", "content": reply["content"], "tool_calls": reply["tool_calls"]}
        )
        for call in reply["tool_calls"]:
            result = tools[call["name"]](**call["arguments"])
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": json.dumps(result, ensure_ascii=False)
                }
            )

    raise RuntimeError("工具调用步数超过上限")


def messages_to_wire(messages: list[dict]) -> list[dict]:
    wire = []
    for message in messages:
        if message["role"] == "assistant" and "tool_calls" in message:
            wire.append(
                {   "role": "assistant",
                    "content": message["content"],
                    "tool_calls": [
                        {
                            "id": call["id"],
                            "type": "function",
                            "function": {
                                "name": call["name"],
                                "arguments": json.dumps(call["arguments"], ensure_ascii=False),
                            },
                        }
                        for call in message["tool_calls"]
                    ],
                }
            )
        else:
            wire.append(message)
    return wire


def make_call_model(client, model: str = "qwen2.5") -> Callable:
    def call_model(messages: list[dict]) -> dict:
        response = client.chat.completions.create(
            model=model,
            messages=messages_to_wire(messages),
            tools=TOOLS,
        )
        return response_to_dict(response)

    return call_model


def advise_with_tools(
    ticket: dict, search: Callable, count_history: Callable, call_model: Callable
) -> str:
    question = describe_ticket(ticket)
    for alert in ticket["alerts"]:
        hits = search(f"{alert['metric']}异常 处理", 3)
        context = "\n\n".join(f"[资料{i}] {text}" for i, text in enumerate(hits, 1))
        question += f"\n\n指标【{alert['metric']}】的手册资料：\n{context}"
    tools = make_tools(search, count_history)
    return run_agent(ticket, call_model, tools, question=question)


def advise_with_tools_safe(
    ticket: dict, search: Callable, count_history: Callable, call_model: Callable
) -> str:
    try:
        return advise_with_tools(ticket, search, count_history, call_model)
    except Exception as exc:
        print(f"[降级触发] {type(exc).__name__}: {exc}")
        return fallback_advice(ticket)





if __name__ == "__main__":
    """真线演示：手册由代码必查，本地 qwen2.5 自己决定要不要查历史。"""
    from patrol_agent.history import count_alerts, init_db, record_round
    from patrol_agent.rag import build_store, make_client

    client = make_client()
    store = build_store(client)
    conn = init_db(":memory:")

    alerts = [
        {"device_id": "P-101", "metric": "出口压力", "unit": "MPa", "value": 1.9,
         "危险等级": "高", "timestamp": "2026-12-25 10:00:00"},
        {"device_id": "P-101", "metric": "轴承温度", "unit": "℃", "value": 68.0,
         "危险等级": "中", "timestamp": "2026-12-25 10:00:00"},
    ]
    old_alerts = [
        {
            "device_id": "P-101",
            "metric":"出口压力",
            "unit": "MPa",
            "value": 1.9,
            "危险等级": "高",
            "timestamp": f"2026-12-{day} 09:00:00",
        }
        for day in ("18", "19", "20", "21", "22")
    ]
    record_round(conn, old_alerts)
    record_round(conn, alerts)
    ticket = {
        "device_id": "P-101",
        "alerts": alerts,
        "history_count": count_alerts(conn, "P-101"),
    }

    print("出口压力历史告警：", count_alerts(conn, "P-101", "出口压力"))

    attached: list[tuple[str, list[str]]] = []

    def traced_search(keyword: str, top_k: int = 3) -> list[str]:
        hits = [text for text, _ in store.search_with_scores(keyword, top_k=top_k)]
        attached.append((keyword, hits))
        return hits

    def count_history(device_id: str, metric: str | None = None) -> int:
        return count_alerts(conn, device_id, metric)

    chosen: list[tuple[str, dict]] = []
    call_model = make_call_model(client)

    def tracing_call_model(messages):
        reply = call_model(messages)
        for call in reply["tool_calls"]:
            chosen.append((call["name"], call["arguments"]))
        return reply

    advice = advise_with_tools(ticket, traced_search, count_history, tracing_call_model)
    for keyword, hits in attached:
        print(f"附上的手册资料【{keyword}】：")
        for text in hits:
            print(f"  - {text}")
    print("模型自己选的工具：", chosen)
    print("最终建议：", advice)
