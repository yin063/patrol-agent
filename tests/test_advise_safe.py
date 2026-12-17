from patrol_agent.edge_agent import advise_safe


def make_ticket():
    return {
        "device_id": "P-101",
        "alerts": [
            {
                "device_id": "P-101",
                "metric": "出口压力",
                "unit": "MPa",
                "value": 1.85,
                "危险等级": "高",
            }
        ],
        "level": "高",
    }


def fake_search(query: str, top_k: int = 3) -> list[str]:
    return ["手册片段：出口压力超限应检查入口滤网"]


def normal_ask(question: str, context: str) -> str:
    return "建议：立即检查入口滤网并开回流阀泄压。"


def broken_ask(question: str, context: str) -> str:
    raise ConnectionError("Ollama 挂了")


def test_advise_safe_normal_path():
    ticket = make_ticket()
    result = advise_safe(ticket, fake_search, normal_ask)
    assert result == "建议：立即检查入口滤网并开回流阀泄压。"


def test_advise_safe_fallback_when_model_down():
    ticket = make_ticket()
    result = advise_safe(ticket, fake_search, broken_ask)
    assert result == (
        "[降级模式：模型服务不可用] P-101 出口压力告警（高级），"
        "请按巡检手册对应小节检查处理，并尽快恢复模型服务"
    )


def test_advise_safe_fallback_when_search_down():
    ticket = make_ticket()

    def broken_search(query: str, top_k: int = 3) -> list[str]:
        raise ConnectionError("向量库/嵌入服务不可用")

    result = advise_safe(ticket, broken_search, normal_ask)
    assert result.startswith("[降级模式：模型服务不可用]")
    assert "P-101 出口压力告警（高级）" in result
