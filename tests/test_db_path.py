"""数据库路径配置的验收测试（导师写的，别改）：不联网、不开模型。"""

from __future__ import annotations

from pathlib import Path

from patrol_agent import server


def test_db_path_follows_env_var(tmp_path, monkeypatch) -> None:
    """设了 PATROL_DB_PATH：数据库就放到指定的位置（容器里指向挂载目录）。"""
    custom = tmp_path / "mounted" / "patrol.db"
    monkeypatch.setenv("PATROL_DB_PATH", str(custom))
    assert server.db_path() == custom


def test_db_path_defaults_to_project_data_dir(monkeypatch) -> None:
    """没设环境变量：老行为不变，仍是项目目录下的 data/patrol.db。"""
    monkeypatch.delenv("PATROL_DB_PATH", raising=False)
    expected = Path(server.__file__).resolve().parents[2] / "data" / "patrol.db"
    assert server.db_path() == expected
