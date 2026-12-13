"""edge_agent 验收测试（导师写的，别改）：用假检索，不开 Ollama。"""

from __future__ import annotations

from patrol_agent.edge_agent import advise, build_query, suggest_actions
from patrol_agent.vector_store import MiniVectorStore

FAKE_CHUNKS = [
    "假片段1: 出口压力超限应检查泵入口滤网",
    "假片段2: 停泵泄压后检查出口阀",
    "假片段3: 压力持续走高时切换备用泵",
]


def alert(metric: str, level: str = "高") -> dict:
    return {
        "device_id": "P-101",
        "metric": metric,
        "unit": "MPa",
        "index": (0.8, 1.6),
        "value": 1.9,
        "timestamp": "2026-12-12 16:00:00",
        "危险等级": level,
    }


def make_ticket(alerts: list[dict]) -> dict:
    return {
        "device_id": alerts[0]["device_id"],
        "alerts": alerts,
        "timestamp": alerts[0]["timestamp"],
        "status": "待处理",
        "level": "高",
        "num": f"{alerts[0]['device_id']}_{alerts[0]['timestamp']}",
    }


def test_build_query_mentions_metric() -> None:
    """查询词必须带上出问题的指标名——手册是按指标讲的。"""
    query = build_query(make_ticket([alert("出口压力")]))
    assert "出口压力" in query


def test_build_query_uses_first_alert() -> None:
    """多条告警时，跟第 3 关 timestamp 同一约定：以第一条为准。"""
    ticket = make_ticket([alert("出口压力"), alert("轴承温度", "中")])
    query = build_query(ticket)
    assert "出口压力" in query
    assert "轴承温度" not in query


def test_suggest_actions_passes_query_to_search() -> None:
    """注入的 search 必须收到一句含指标名的查询。"""
    received: list[str] = []

    def recording_search(query: str, top_k: int = 3) -> list[str]:
        received.append(query)
        return FAKE_CHUNKS

    suggest_actions(make_ticket([alert("出口压力")]), recording_search)
    assert received and "出口压力" in received[0]


def test_suggest_actions_returns_what_search_gives() -> None:
    """search 吐什么就交什么：边端 Agent 不篡改手册。"""

    def stub_search(query: str, top_k: int = 3) -> list[str]:
        return FAKE_CHUNKS[:top_k]

    result = suggest_actions(make_ticket([alert("出口压力")]), stub_search)
    assert result == FAKE_CHUNKS


def test_suggest_actions_accepts_real_store() -> None:
    """关键兼容性：M0 的真检索（MiniVectorStore.search）也能直接塞进来。"""
    store = MiniVectorStore(embed_fn=lambda text: [float(len(text))])
    for chunk in FAKE_CHUNKS:
        store.add(chunk)
    result = suggest_actions(make_ticket([alert("出口压力")]), store.search)
    assert isinstance(result, list)
    assert result  # 捞到了东西
    assert set(result) <= set(FAKE_CHUNKS)  # 而且捞的全是库里的原文


# ---------- v2：advise（师傅开口说人话） ----------

TWO_CHUNKS = ["片段A: 停泵泄压", "片段B: 检查滤网"]


def test_advise_question_is_rich() -> None:
    """给 LLM 的问题要带全案情：设备、指标、值、级别。"""

    def fake_search(query: str, top_k: int = 3) -> list[str]:
        return TWO_CHUNKS

    received: dict[str, str] = {}

    def fake_ask(question: str, context: str) -> str:
        received["question"] = question
        return "建议：先泄压。"

    advise(make_ticket([alert("出口压力")]), fake_search, fake_ask)
    q = received["question"]
    assert "P-101" in q
    assert "出口压力" in q
    assert "1.9" in q
    assert "高" in q


def test_advise_context_joins_chunks_with_blank_line() -> None:
    """手册片段用空行拼成 context，一段一块。"""

    def fake_search(query: str, top_k: int = 3) -> list[str]:
        return TWO_CHUNKS

    received: dict[str, str] = {}

    def fake_ask(question: str, context: str) -> str:
        received["context"] = context
        return "建议：先泄压。"

    advise(make_ticket([alert("出口压力")]), fake_search, fake_ask)
    assert received["context"] == "片段A: 停泵泄压\n\n片段B: 检查滤网"


def test_advise_returns_ask_result() -> None:
    """ask_fn 吐什么建议就交什么，边端 Agent 不加戏。"""

    def fake_search(query: str, top_k: int = 3) -> list[str]:
        return TWO_CHUNKS

    assert (
        advise(make_ticket([alert("出口压力")]), fake_search,
               lambda question, context: "建议：先泄压。")
        == "建议：先泄压。"
    )
