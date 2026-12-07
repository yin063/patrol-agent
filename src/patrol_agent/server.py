"""FastAPI 服务层：把 RAG 问答从终端搬上 HTTP。

两个接口：
  POST /ask        —— 一次性返回完整回答（JSON）
  POST /ask_stream —— SSE 流式，回答逐字往外推

SSE（Server-Sent Events）是服务器往浏览器单向推文本流的标准协议：
每个事件一行 `data: 内容`，事件之间空一行。
浏览器边收边渲染，用户看到的就是"逐字蹦出来"的效果。
"""

from __future__ import annotations

from collections.abc import Iterator
import json

from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from openai import OpenAI
from pydantic import BaseModel

from patrol_agent.rag import LLM_MODEL, ask, build_messages
from patrol_agent.vector_store import MiniVectorStore


class AskRequest(BaseModel):
    """请求体：{"question": "...", "top_k": 3}。"""

    question: str
    top_k: int = 3


def create_app(client: OpenAI, store: MiniVectorStore) -> FastAPI:
    """应用工厂：client/store 从外面注入——测试塞假的，生产塞真的。"""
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

    return app


def stream_answer(
    client: OpenAI, store: MiniVectorStore, question: str, top_k: int = 3
) -> Iterator[str]:
    """流式 RAG：检索 → stream=True 调 qwen2.5 → 每段文字包成 SSE 事件 yield 出去。

    SSE 事件 = 一行 data: 开头的 JSON + 两个真实换行符收尾；
    循环结束再单独发一条 data: [DONE]。
    换行在源码里写转义序列：一个反斜杠 + 字母 n（写成两个反斜杠就变成字面上的 "\\n" 文字了）。
    """
    hits = store.search_with_scores(question, top_k=top_k)
    context = "\n\n".join(f"[资料{i}] {text}" for i, (text, _score) in enumerate(hits, 1))
    response = client.chat.completions.create(
        model=LLM_MODEL,
        messages=build_messages(question, context),
        stream=True
    )
    for chunk in response:
        if chunk.choices[0].delta.content is not None:
            yield f"data: {json.dumps({'delta': chunk.choices[0].delta.content}, ensure_ascii=False)}\n\n"
    yield "data: [DONE]\n\n"


def create_default_app() -> FastAPI:
    """生产模式工厂：真连 Ollama、真灌三本手册（uvicorn 启动时才调用）。"""
    from patrol_agent.rag import build_store, make_client

    client = make_client()
    return create_app(client, build_store(client))
