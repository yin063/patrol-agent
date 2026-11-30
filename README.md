# patrol-agent

边端巡检智能体：本地 LLM（Ollama qwen2.5:7b）+ Function Calling，面向化工/设备运维巡检场景。

## 功能（按阶段推进）

- [x] 设备台账数据（20 台设备：泵/阀/压力表/温度传感器/气体检测仪）
- [x] 巡检手册知识库（3 份）
- [ ] 边端 Agent：工具调用（台账查询 / 仪表读数 / 工单生成）
- [ ] 服务化（FastAPI）+ 手册 RAG
- [ ] 云端编排（LangGraph 双层图）+ 评测集

## 快速开始

```bash
uv sync
uv run pytest -q
uv run ruff check .
```

## 项目结构

```
data/devices.json        设备台账（20 台）
docs/manuals/            巡检手册（RAG 语料）
src/patrol_agent/        源码
tests/                   测试
```
