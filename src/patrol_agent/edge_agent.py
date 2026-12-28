from collections.abc import Callable


def build_query(ticket) -> str:
    metric = ticket["alerts"][0]["metric"]
    return f"{metric}异常 处理"



def suggest_actions(ticket, search) -> list:
    query = build_query(ticket)
    return search(query,3)

def fake_search(query, top_k=3):
    print("收到查询:", query)
    return ["假片段1: 出口压力超限应检查泵入口滤网", "假片段2: ...", "假片段3: ..."]

def advise(ticket, search, ask_fn) -> str:
    actions = suggest_actions(ticket, search)
    context = "\n\n".join(actions)
    alert = ticket["alerts"][0]
    device = ticket["device_id"]
    metric = alert["metric"]
    value = alert["value"]
    level = alert["危险等级"]
    question = (
        f"设备【{device}】发生【{level}】级报警，"
        f"指标【{metric}】当前值为【{value}】，"
        f"应如何处置？"
    )
    history_count = ticket.get("history_count")
    if history_count is not None:
        question += f"该设备历史累计告警 {history_count} 条（含本次）。"

    return ask_fn(question, context)

def fallback_advice(ticket: dict) -> str:
    """模型不可用时的兜底建议：只用工单上已有的信息，不依赖任何外部服务。"""
    device = ticket.get("device_id", "未知设备")
    alerts = ticket.get("alerts") or []
    alert = alerts[0] if alerts else {}
    metric = alert.get("metric", "未知指标")
    level = alert.get("危险等级") or ticket.get("level") or "未知"
    return (
        f"[降级模式：模型服务不可用] {device} {metric}告警（{level}级），"
        "请按巡检手册对应小节检查处理，并尽快恢复模型服务"
    )

def advise_safe(ticket: dict, search: Callable, ask_fn: Callable) -> str:
    try:
        return advise(ticket, search, ask_fn)
    except Exception as exc:
        print(f"[降级触发] {type(exc).__name__}: {exc}")
        return fallback_advice(ticket)

if __name__ == "__main__":
    # ==========================================
    # 0. 构造测试用的工单数据（P-101 出口压力超限）
    # ==========================================
    ticket = {
        "device_id": "P-101",
        "alerts": [
            {
                "device_id": "P-101",
                "metric": "出口压力",
                "unit": "MPa",
                "value": 1.85,
                "危险等级": "高"
            }
        ],
        "timestamp": "2026-12-12 16:00:00",
        "status": "待处理",
        "level": "高",
        "num": "P-101_2026-12-12 16:00:00",
    }

    # ==========================================
    # 验收线 1：离线线（Mock 测试，跑通逻辑，不连大模型）
    # ==========================================
    # print("\n" + "="*20 + " 离线线 开始 " + "="*20)

    # def fake_search(query, top_k=3):
    #     print(f"[假的 Search] 收到查询: {query}，准备去知识库搜前 {top_k} 条...")
    #     return ["假片段1: 出口压力超限应检查泵入口滤网", "假片段2: 开大回流阀", "假片段3: ..."]

    # def fake_ask(question, context):
    #     print("\n[fake_ask] 收到的问题 (Question):")
    #     print(f"  -> {question}")
    #     print("\n[fake_ask] 收到的资料 (Context):")
    #     print(f"  -> {context}")
    #     return "假装的建议：请立刻停机，并清理入口滤网。"

    # # 调用你的核心函数
    # mock_answer = advise(ticket, fake_search, fake_ask)
    # print(f"\n✅ 离线线最终输出: {mock_answer}")
    # print("="*20 + " 离线线 结束 " + "="*20)


    # ==========================================
    # 验收线 2：真线（连本地 Ollama，跑通真正的 RAG）
    # ==========================================
    print("\n" + "="*20 + " 真线 开始 " + "="*20)

    # 👇 导入 rag.py 里的组件
    from patrol_agent.rag import LLM_MODEL, build_messages, build_store, make_client

    print("正在连接本地 Ollama 并加载知识库（可能需要几秒钟）...")
    client = make_client()
    store = build_store(client)

    def real_ask(question: str, context: str) -> str:
        print("\n[real_ask] 准备发给大模型，正在等待 Qwen 思考...")
        # 1. 组装 messages
        messages = build_messages(question, context)

        # 2. 发起流式或非流式请求
        response = client.chat.completions.create(
            model=LLM_MODEL,
            messages=messages,
        )
        # 3. 返回真正的文本
        return response.choices[0].message.content

    # 调用核心函数，传入真实的 store.search 和 real_ask
    real_answer = advise(ticket, store.search, real_ask)

    print("\n========= AI 专家真实处置建议 =========")
    print(real_answer)
    print("=======================================")
