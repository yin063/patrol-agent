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
import os
from collections.abc import Callable, Iterator
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from openai import OpenAI
from pydantic import BaseModel, Field

from patrol_agent.agent_tools import advise_with_tools_safe, make_call_model
from patrol_agent.graph import build_graph
from patrol_agent.history import count_alerts, init_db
from patrol_agent.rag import LLM_MODEL, ask, build_messages
from patrol_agent.vector_store import MiniVectorStore


class AskRequest(BaseModel):
    """请求体：{"question": "...", "top_k": 3}。"""

    question: str
    top_k: int = 3


class ReviewRequest(BaseModel):
    """请求体：{"thread_id": "...", "decisions": {"P-101": "approve"}}。

    decisions 是决定表：设备号对应 "approve"（确认）或 "reject"（驳回）。
    """

    thread_id: str
    # 空的决定表会被 LangGraph 当成「没有唤醒」，流程原地不动，所以在门口就拒掉。
    decisions: dict[str, str] = Field(min_length=1)


def create_app(client: OpenAI, store: MiniVectorStore,
               devices=None, advise_fn=None, conn=None,
               checkpointer=None) -> FastAPI:
    """checkpointer：传了，/round 才具备「停下来等人确认」的能力（见 graph.build_graph）。"""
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
        graph = build_graph(devices, advise_fn, conn=conn, checkpointer=checkpointer)

        @app.post("/round")
        def round_route() -> dict:
            """跑一轮巡检。

            有等级为「高」的工单时，流程会停下来等班长确认，响应里多出三个键：
            status、thread_id、pending。thread_id 是提交决定时要带的凭据。
            没有需要确认的工单时，响应和以前一样，只有四个键。
            """
            thread_id = uuid4().hex
            config = {"configurable": {"thread_id": thread_id}}
            state = graph.invoke({}, config)
            # 停下来等人的时候，invoke 的返回值里会多一个 __interrupt__。
            # 它是对象，不能转成 JSON，所以取出来，只把里面的材料交给班长。
            paused = state.pop("__interrupt__", None)
            if paused:
                return {
                    **state,
                    "status": "waiting_review",
                    "thread_id": thread_id,
                    "pending": paused[0].value,
                }
            return state

        @app.post("/round/review")
        def review_route(req: ReviewRequest) -> dict:
            """班长提交决定，唤醒正在等待的那一轮巡检，返回这一轮的最终结果。"""
            config = {"configurable": {"thread_id": req.thread_id}}
            # 先查这一轮的存档：没有停在 await_review 上（编号不对，或已经确认过）就拒绝。
            if graph.get_state(config).next != ("await_review",):
                raise HTTPException(status_code=409, detail="这一轮不在等待确认")
            return graph.invoke(Command(resume=req.decisions), config)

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

def db_path() -> Path:
    """返回数据库文件路径，优先使用环境变量 PATROL_DB_PATH,否则使用默认路径 data/patrol.db"""
    env_path = os.getenv("PATROL_DB_PATH")
    if env_path:
        return Path(env_path)
    return Path(__file__).resolve().parents[2] / "data" / "patrol.db"


def make_advise_fn(client: OpenAI, store: MiniVectorStore, conn) -> Callable[[dict], str]:
    """装配 /round 用的处置函数：返回的函数只收一张工单、吐一句建议。

    分工和本地演示一致：手册由代码必查，查不查历史由模型决定，出错退回兜底文案。
    client、store、conn 都由外面注入，所以测试可以传假的 client 和内存库。
    """
    def real_search(query: str, top_k: int = 3) -> list[str]:
        if hasattr(store, "search_with_scores"):
            hits = store.search_with_scores(query, top_k=top_k)
            return [text for text, _score in hits]
        return store.search(query, top_k=top_k)

    def count_history(device_id: str, metric: str | None = None) -> int:
        return count_alerts(conn, device_id, metric)

    call_model = make_call_model(client)

    def traced_call_model(messages):
        reply = call_model(messages)
        for call in reply["tool_calls"]:
            print(f"[模型点工具] {call['name']} {call['arguments']}")
        return reply

    def real_advise_one(ticket: dict) -> str:
        return advise_with_tools_safe(ticket, real_search, count_history, traced_call_model)

    return real_advise_one


def create_default_app() -> FastAPI:
    from patrol_agent.rag import build_store, make_client
    from patrol_agent.telemetry import load_devices

    PROJECT_ROOT = Path(__file__).resolve().parents[2]
    DEVICES_PATH = PROJECT_ROOT / "data" / "devices.json"
    DB_PATH = db_path()
    conn = init_db(DB_PATH)
    devices = load_devices(str(DEVICES_PATH))
    # 2. 真客户端 + 真向量库
    client = make_client()
    store = build_store(client)

    return create_app(
        client=client,
        store=store,
        devices=devices,
        advise_fn=make_advise_fn(client, store, conn),
        conn=conn,
        # 检查点只存在内存里：服务一重启，等着确认的那几轮就找不回来了。
        checkpointer=InMemorySaver(),
    )
