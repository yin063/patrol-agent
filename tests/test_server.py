"""server 验收测试（导师写的，别改）。

假 client + 假 embed，全程不联网、不启动 Ollama：
openai/fastapi 没装就 skip，装了就真跑。
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi", reason="先执行：uv add fastapi uvicorn httpx")
pytest.importorskip("openai", reason="先执行：uv add openai")

from fastapi.testclient import TestClient  # noqa: E402

from patrol_agent.server import create_app, stream_answer  # noqa: E402
from patrol_agent.vector_store import MiniVectorStore  # noqa: E402

ANSWER = "照手册处理：停机检查。"
PIECES = ["轴承", "温度", "过高", "，停机检查。"]


class FakeCompletions:
    """假模型：不联网，问什么都回固定答案；stream=True 时逐块吐。"""

    def create(self, model: str, messages: list, stream: bool = False):
        if stream:
            return [
                SimpleNamespace(
                    choices=[SimpleNamespace(delta=SimpleNamespace(content=p))]
                )
                for p in PIECES
            ]
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=ANSWER))]
        )


class FakeClient:
    def __init__(self) -> None:
        self.chat = SimpleNamespace(completions=FakeCompletions())


def make_store() -> MiniVectorStore:
    store = MiniVectorStore(embed_fn=lambda t: [1.0, 0.0] if "泵" in t else [0.0, 1.0])
    store.add("泵手册 · 维护要点：定期补润滑脂")
    store.add("阀手册 · 维护要点：检查阀位偏差")
    return store


@pytest.fixture()
def client() -> TestClient:
    return TestClient(create_app(FakeClient(), make_store()))


def test_ask_returns_answer_and_sources(client: TestClient) -> None:
    """POST /ask 一次性返回 JSON：回答 + 带分数的依据。"""
    resp = client.post("/ask", json={"question": "泵怎么维护"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["answer"] == ANSWER
    assert "泵手册" in data["sources"][0][0]


def test_stream_answer_sends_sources_first() -> None:
    """班长的需求：流的第一条事件就是检索依据（原文+分数），delta 之后才出场。"""
    events = list(stream_answer(FakeClient(), make_store(), "泵怎么维护"))
    first = events[0]
    assert first.startswith("data: ")
    assert first.endswith("\n\n")
    payload = json.loads(first.removeprefix("data: ").strip())
    sources = payload["sources"]
    assert len(sources) == 2  # 假库里就 2 块资料
    assert all("text" in s and "score" in s for s in sources)
    assert "泵手册" in sources[0]["text"]  # 假 embed 下"泵"必然排第一
    assert sources[0]["score"] == pytest.approx(1.0)
    # 之后照旧：delta 流 + [DONE] 收尾
    assert "delta" in json.loads(events[1].removeprefix("data: ").strip())
    assert events[-1] == "data: [DONE]\n\n"


def test_stream_answer_formats_sse() -> None:
    """stream_answer 产出的是合法 SSE：每事件 data: 开头、空行结尾，[DONE] 收尾。

    合同更新（12-11 班长需求）：第一条事件是 sources（依据），之后才是 delta 流。
    """
    events = list(stream_answer(FakeClient(), make_store(), "泵怎么维护"))
    assert events, "一个事件都没吐"
    for event in events[1:-1]:
        assert event.startswith("data: ")
        assert event.endswith("\n\n")
        payload = json.loads(event.removeprefix("data: ").strip())
        assert "delta" in payload
    assert events[-1] == "data: [DONE]\n\n"
    body = "".join(
        json.loads(e.removeprefix("data: ")).get("delta", "") for e in events[1:-1]
    )
    assert body == "".join(PIECES)


def test_ask_stream_endpoint_streams(client: TestClient) -> None:
    """POST /ask_stream：content-type 是 event-stream，正文逐事件、[DONE] 结尾。"""
    with client.stream("POST", "/ask_stream", json={"question": "泵怎么维护"}) as resp:
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        text = "".join(resp.iter_text())
    assert text.endswith("data: [DONE]\n\n")
    assert "轴承" in text
