"""RAG 问答：检索手册知识块 → 拼提示词 → 调本地 qwen2.5 生成有依据的回答。

RAG = Retrieval-Augmented Generation（检索增强生成）：
大模型没读过你工厂的巡检手册，直接问它，它只会一本正经地编。
先从知识库检索相关资料、塞进提示词，再让它照着资料答——开卷考试。
"""

from __future__ import annotations

import os
from pathlib import Path

from openai import OpenAI

from patrol_agent.knowledge import load_chunks
from patrol_agent.vector_store import MiniVectorStore

BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1")
LLM_MODEL = "qwen2.5"
EMBED_MODEL = "bge-m3"

MANUALS_DIR = Path(__file__).resolve().parents[2] / "docs" / "manuals"

SYSTEM_PROMPT = (
    "你是工厂设备巡检助手。只依据下面提供的资料回答问题，"
    "资料里没有的不要编造：\n{context}"
)


def build_messages(question: str, context: str) -> list[dict[str, str]]:
    """把 (问题, 检索到的资料) 拼成发给大模型的 messages。"""
    return [
        {"role": "system", "content": SYSTEM_PROMPT.format(context=context)},
        {"role": "user", "content": question},
    ]


def make_client() -> OpenAI:
    """连本地 Ollama 的 OpenAI 兼容接口。"""
    return OpenAI(base_url=BASE_URL, api_key="ollama")


def embed(client: OpenAI, text: str) -> list[float]:
    """bge-m3 把文本变成 1024 维向量。"""
    resp = client.embeddings.create(model=EMBED_MODEL, input=text)
    return resp.data[0].embedding


def build_store(client: OpenAI) -> MiniVectorStore:
    """把三本手册的知识块灌进向量库（embed 注入）。"""
    store = MiniVectorStore(embed_fn=lambda text: embed(client, text))
    for chunk in load_chunks(MANUALS_DIR):
        store.add(chunk)
    return store


def ask(client: OpenAI, store: MiniVectorStore, question: str, top_k: int = 3) -> dict:
    """完整 RAG 链路：检索 → 拼提示词 → 调 qwen2.5 → 返回回答 + 依据（带相关度分数）。"""
    hits = store.search_with_scores(question, top_k=top_k)
    context = "\n\n".join(f"[资料{i}] {text}" for i, (text, _score) in enumerate(hits, 1))
    response = client.chat.completions.create(
        model=LLM_MODEL,
        messages=build_messages(question, context),
    )
    return {
        "question": question,
        "answer": response.choices[0].message.content,
        "sources": hits,
    }


if __name__ == "__main__":
    import sys

    question = sys.argv[1] if len(sys.argv) > 1 else "离心泵轴承温度超过75度怎么处理？"
    client = make_client()
    store = build_store(client)
    result = ask(client, store, question)
    print(f"问题：{result['question']}\n")
    print(f"回答：{result['answer']}\n")
    print("依据（检索命中的手册片段，含相关度）：")
    for i, (text, score) in enumerate(result["sources"], 1):
        print(f"  [{i}] 相关度 {score:.3f} | {text[:50]}...")
