"""知识库切块加载的验收标准（导师写的，别改）。

用仓库里真实的三本手册做测试——不联网。
"""

from __future__ import annotations

from pathlib import Path

from patrol_agent.knowledge import load_chunks

MANUALS_DIR = Path(__file__).resolve().parents[1] / "docs" / "manuals"


def test_chunks_cover_all_manuals() -> None:
    """三本手册的内容都要进来，一本都不能少。"""
    text = "\n".join(load_chunks(MANUALS_DIR))
    for manual in ("离心泵", "电动阀", "气体检测仪"):
        assert manual in text


def test_chunk_count_matches_sections() -> None:
    """3 本手册 × 每本 3 个 ## 小节 = 9 块。"""
    assert len(load_chunks(MANUALS_DIR)) == 9


def test_every_chunk_carries_manual_name() -> None:
    """单独捞出一块也必须知道它出自哪本手册（不然检索结果没法用）。"""
    chunks = load_chunks(MANUALS_DIR)
    assert chunks
    for chunk in chunks:
        assert "手册" in chunk, f"这块不知道出自哪本手册: {chunk[:30]}..."
        assert "\n" in chunk, f"这块缺正文: {chunk[:30]}..."


def test_chunk_size_is_reasonable() -> None:
    """每块要有实际内容，也要够小（检索粒度）。"""
    for chunk in load_chunks(MANUALS_DIR):
        assert len(chunk) >= 30, "空壳块"
        assert len(chunk) <= 600, "块太大，检索没有针对性"


def test_manual_without_sections_becomes_one_chunk(tmp_path) -> None:
    """没有 ## 小节的手册：整本算 1 块，同样要带手册名。"""
    md = tmp_path / "测试手册.md"
    md.write_text("# 测试手册\n- 只有要点一\n- 只有要点二\n", encoding="utf-8")
    chunks = load_chunks(tmp_path)
    assert len(chunks) == 1
    assert "测试手册" in chunks[0]
    assert "要点一" in chunks[0]
