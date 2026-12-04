"""向量检索零件的验收标准（导师写的，别改）。

设计原则：**测试不联网、不启动 Ollama**。
用一个假的 embed 代替 bge-m3——假的 embed 不聪明（只认"泵"和"风机"两个词），
但 store 的"存进去、算相似度、排序、返回 top_k"这条代码路径跟真实的一模一样。
"""

from __future__ import annotations

import pytest

from patrol_agent.vector_store import MiniVectorStore, cosine_similarity

# 假 embed：提到"泵"返回 [1, 0]，提到"风机"返回 [0, 1]，方向不同 = 语义不同


def fake_embed(text: str) -> list[float]:
    if "泵" in text:
        return [1.0, 0.0]
    return [0.0, 1.0]


def _make_store() -> MiniVectorStore:
    store = MiniVectorStore(embed_fn=fake_embed)
    store.add("给料离心泵出口压力量程 0.8-1.6 MPa")
    store.add("反应釜搅拌电机振动值超过 4.5mm/s 需要停机检查")
    store.add("污油回收泵轴承温度上限 75 摄氏度")
    return store


# ===== 1. 余弦相似度：数学对不对 =====


def test_cosine_same_direction() -> None:
    """方向相同的两个向量，相似度应为 1。"""
    assert cosine_similarity([1.0, 0.0], [2.0, 0.0]) == pytest.approx(1.0)


def test_cosine_orthogonal() -> None:
    """互相垂直的两个向量，相似度应为 0。"""
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)


def test_cosine_symmetric() -> None:
    """交换参数顺序结果不变（点积满足交换律）。"""
    a, b = [1.0, 0.0], [0.6, 0.8]
    assert cosine_similarity(a, b) == pytest.approx(cosine_similarity(b, a))


# ===== 2. 向量库：检索排序对不对 =====


def test_search_returns_requested_count() -> None:
    """top_k=1 就只返回 1 条。"""
    results = _make_store().search("泵的出口压力是多少", top_k=1)
    assert len(results) == 1


def test_search_ranks_by_topic() -> None:
    """问"泵"，返回的前两条必须都是泵的资料，不能混进电机振动那条。"""
    results = _make_store().search("泵的轴承温度上限", top_k=2)
    assert len(results) == 2
    assert all("泵" in text for text in results)


def test_search_empty_store_returns_empty() -> None:
    """空库查询不报错，返回空列表。"""
    store = MiniVectorStore(embed_fn=fake_embed)
    assert store.search("随便问点什么", top_k=2) == []


# ===== 3. 需求变更（12-04）：命中结果要连同相似度分数一起返回 =====


def test_search_with_scores_returns_pairs() -> None:
    """每条结果应是 (原文, 分数) 对，长度遵守 top_k。"""
    results = _make_store().search_with_scores("泵的轴承温度上限", top_k=2)
    assert len(results) == 2
    text, score = results[0]
    assert "泵" in text
    assert isinstance(score, float)


def test_search_with_scores_top_hit_is_perfect_match() -> None:
    """问"泵"，第一名应是泵的资料；假 embed 下方向完全相同，分数应恰好为 1。"""
    results = _make_store().search_with_scores("泵的轴承温度上限", top_k=1)
    text, score = results[0]
    assert "泵" in text
    assert score == pytest.approx(1.0)


def test_search_with_scores_sorted_descending() -> None:
    """分数必须从高到低排。"""
    results = _make_store().search_with_scores("泵的轴承温度上限", top_k=3)
    scores = [score for _, score in results]
    assert scores == sorted(scores, reverse=True)
