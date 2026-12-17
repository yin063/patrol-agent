"""FastAPI 服务层：把 RAG 问答从终端搬上 HTTP。

两个接口：
  POST /ask        —— 一次性返回完整回答（JSON）
  POST /ask_stream —— SSE 流式，回答逐字往外推

SSE（Server-Sent Events）是服务器往浏览器单向推文本流的标准协议：
每个事件一行 `data: 内容`，事件之间空一行。
浏览器边收边渲染，用户看到的就是"逐字蹦出来"的效果。
"""

from __future__ import annotations

import json
from collections.abc import Iterator

from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from openai import OpenAI
from pydantic import BaseModel

from patrol_agent.graph import build_graph
from patrol_agent.rag import LLM_MODEL, ask, build_messages
from patrol_agent.vector_store import MiniVectorStore


class AskRequest(BaseModel):
    """请求体：{"question": "...", "top_k": 3}。"""

    question: str
    top_k: int = 3


def create_app(client: OpenAI, store: MiniVectorStore,
               devices=None, advise_fn=None) -> FastAPI:
    app = FastAPI(title="patrol-agent")

    @app.post("/ask")
    def ask_route(req: AskRequest) -> dict:
        return ask(client, store, req.question, top_k=req.top_k)

    @app.post("/ask_stream")
    def ask_stream_route(req: AskRequest) -> StreamingResponse:
        return StreamingResponse(
            stream_answer(client, store, req.question, top_k=req.top_k),
            media_type="text/event-stream",
        )
    if devices is not None and advise_fn is not None:
        graph = build_graph(devices, advise_fn)

        @app.post("/round")
        def round_route() -> dict:
            return graph.invoke({})

    return app


def format_sources_event(hits: list[tuple[str, float]]) -> str:
    sources = [{"text": text, "score": score} for text, score in hits]
    return f"data: {json.dumps({'sources': sources}, ensure_ascii=False)}\n\n"


def stream_answer(
    client: OpenAI, store: MiniVectorStore, question: str, top_k: int = 3
) -> Iterator[str]:

    hits = store.search_with_scores(question, top_k=top_k)
    yield format_sources_event(hits)
    context = "\n\n".join(f"[资料{i}] {text}" for i, (text, _score) in enumerate(hits, 1))
    response = client.chat.completions.create(
        model=LLM_MODEL,
        messages=build_messages(question, context),
        stream=True
    )
    for chunk in response:
        delta = chunk.choices[0].delta.content
        if delta is not None:
            yield f"data: {json.dumps({'delta': delta}, ensure_ascii=False)}\n\n"
    yield "data: [DONE]\n\n"


def create_default_app() -> FastAPI:
    from patrol_agent.rag import build_store, make_client

    client = make_client()
    return create_app(client, build_store(client))
