# patrol-agent

边端巡检智能体：本地 LLM（Ollama `qwen2.5`）+ 手册 RAG + LangGraph 流水线，面向化工 / 设备运维巡检场景。
模型全部跑在本地，不依赖云端 API，适合边端服务器离线部署。

## 工作流程

一轮巡检由 LangGraph 串联五个节点（传入检查点器时再加上 `await_review`），数据在 `OverAllState` 中逐步传递：

```
设备台账 (data/devices.json)
        │
        ▼
poll_readings ──► raise_alerts ──► create_orders ──► remember ──► handle_orders
  模拟一轮读数      按阈值判级        按设备合并工单     告警落库     工具调用给出处置建议
        │              │                │                │                │
    readings        alerts           tickets      tickets（带累计告警数）  advice
                                                                           │
                                                   没有高等级工单 ─────────┴─► 结束
                                                   有高等级工单 ─► await_review ─► 结束
                                                              （停下，等班长确认）
```

- **判级规则**（`alerts.py`）：读数 `>= max` 或 `<= min` 为「高」；落在 `0.9 × max ~ max` 区间为「中」。
- **工单合并**（`tickets.py`）：同一设备的多条告警合并为一张工单，等级取最高。
- **告警历史**（`history.py`）：`remember` 节点先把本轮告警写入 SQLite，再给每张工单加上该设备的累计告警数 `history_count`（含本次）。
- **处置建议**（`agent_tools.py`）：代码先按工单里的每个指标检索手册，把片段附在工单后面；LLM 再通过 Function Calling 自主查询该指标的历史告警次数，最后依据手册原文写出建议。检索函数、历史查询和模型调用都通过依赖注入传入，测试时可用假函数替代。
- **降级模式**（`advise_with_tools_safe`）：模型服务不可用、模型反复调用工具停不下来，或工具本身出错时，返回兜底提示，而不是让整轮巡检崩掉。
- **人工确认**（`needs_review` / `await_review`）：`handle_orders` 跑完后，条件边 `needs_review` 检查本轮是否有等级为「高」的工单。有，流程进入 `await_review` 并停在 `interrupt` 处，等班长通过 `POST /round/review` 提交决定：确认的工单标 `review: "已确认"`；驳回的工单标 `review: "已驳回"`，对应建议被撤下；决定表里没提到的工单按驳回处理。没有高等级工单时直接结束。这条分支只在传入检查点器时才会建立。

手册问答（`rag.py`）是独立于巡检流水线的 RAG 链路：`bge-m3` 嵌入 → 余弦相似度检索 Top-K → 拼进系统提示词 → `qwen2.5` 生成「只依据资料」的回答，并返回命中的片段与相关度分数。

## 功能状态

- [x] 设备台账：20 台设备（离心泵 5 / 电动阀 4 / 压力表 4 / 温度传感器 4 / 气体检测仪 3）
- [x] 巡检手册知识库：`docs/manuals/` 下 3 份 Markdown，按二级标题切块
- [x] 手写向量库 `MiniVectorStore`（内存存储、余弦相似度，不依赖第三方向量库）
- [x] 边端 Agent：告警判级、工单合并、基于手册的处置建议、模型不可用降级
- [x] LangGraph 流水线：读数 → 告警 → 工单 → 告警落库 → 建议一键执行
- [x] FastAPI 服务：`/ask`、`/ask_stream`（SSE 流式）、`/round`、`/round/review`
- [x] Streamlit 看板：一键巡检、工单与建议展示、人工确认、手册问答
- [x] 告警历史 SQLite 落库模块（`history.py`）
- [x] Docker 镜像（uv 构建，启动即运行 API 服务）
- [x] 评测集：20 题，Hit@1=90%、Hit@3=100%（bge-m3 + 余弦相似度） 
- [x] 告警历史接入主流程：每轮 `/round` 自动落库，处置建议带上该设备累计告警数
- [x] 容器数据卷：告警历史保存到宿主机目录，容器重建后保留
- [x] 工具调用模块（`agent_tools.py`）：LLM 通过 Function Calling 自主调用「查手册 / 查历史」工具，手册资料由代码保证必查，附离线验收测试与本地演示脚本
- [x] 工具调用接入 `/round` 主流程：`/round` 的处置建议改由工具调用生成，出错时降级为兜底提示
- [x] 人工确认：高等级工单的处置建议先停下等待确认，`/round/review` 提交决定后流程继续；确认、驳回、编号错误、重复提交均有接口测试
- [x] 看板支持人工确认：高等级工单逐张选择「确认」或「驳回」（默认驳回），提交后显示本轮最终结果
- [ ] 看板展示告警趋势
- [ ] 接入真实设备读数（当前为模拟）
- [ ] 云端双层图编排

## 环境要求

- Python 3.12+，包管理使用 [uv](https://docs.astral.sh/uv/)
- [Ollama](https://ollama.com/)，并拉取两个模型：

```bash
ollama pull qwen2.5     # 对话模型
ollama pull bge-m3      # 嵌入模型（1024 维）
```

> 启动时会用 `bge-m3` 对全部手册片段做嵌入，首次启动视机器性能需要几秒到几十秒。

## 快速开始

```bash
# 1. 安装依赖
uv sync

# 2. 跑测试与 lint（不连模型，全部离线）
uv run pytest -q
uv run ruff check .

# 3. 确保 Ollama 已启动，然后跑一轮完整巡检
uv run python -m patrol_agent.graph

# 4. 直接问手册（可选传问题作为参数）
uv run python -m patrol_agent.rag "离心泵轴承温度超过75度怎么处理？"
```

`graph.py` 会打印本轮读数条数、告警条数、工单数以及每张工单对应的处置建议。

## HTTP 服务

```bash
uv run uvicorn patrol_agent.server:create_default_app --factory --host 0.0.0.0 --port 8000
uv run streamlit run src/patrol_agent/dashboard.py
```

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/ask` | 手册问答，一次性返回 `question / answer / sources` |
| POST | `/ask_stream` | 手册问答，SSE 流式返回；首帧为 `sources`，随后逐段推送 `delta`，以 `[DONE]` 结束 |
| POST | `/round` | 执行一轮巡检，返回 `readings / alerts / tickets / advice`；有「高」级工单时停下等待确认，额外返回 `status / thread_id / pending` |
| POST | `/round/review` | 提交班长的决定 `{thread_id, decisions}`，唤醒等待确认的那一轮并返回最终结果；该轮不在等待中时返回 409 |

请求体示例：

```bash
# 手册问答
curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "电动阀动作迟缓怎么处理？", "top_k": 3}'

# 一轮巡检（本地模型推理较慢，耐心等待）
curl -X POST http://localhost:8000/round

# 提交班长的决定：thread_id 取自上一步的返回；approve 为确认，reject 为驳回
curl -X POST http://localhost:8000/round/review \
  -H "Content-Type: application/json" \
  -d '{"thread_id": "<thread_id>", "decisions": {"P-101": "approve"}}'
```

交互式接口文档：启动后访问 `http://localhost:8000/docs`。

## Streamlit 看板

先启动上面的 API 服务，再另开一个终端：

```bash
uv run streamlit run src/patrol_agent/dashboard.py
```

看板提供「一键巡检」（展示读数 / 告警 / 工单统计、工单详情、处置建议）和「手册问答」两个区域。后端地址默认 `http://localhost:8000`，可通过环境变量 `PATROL_API_BASE` 修改。

点「巡检一轮」后，如果本轮有「高」级工单，看板会提示等待确认，并逐张列出待确认的建议，每张可选「确认」或「驳回」，默认驳回。点「提交决定」后，决定提交到 `/round/review`，看板随即显示这一轮的最终结果。看板靠会话状态记住这一轮，中途点别的控件不会丢失待确认的工单；后端重启后再提交，会提示「这一轮不在等待确认」。

## Docker

```bash
docker build -t patrol-agent .

mkdir -p ~/patrol-data   # 告警历史在宿主机上的存放位置

# 容器内的 localhost 不是宿主机，需要显式指向宿主机的 Ollama
docker run --rm -p 8000:8000 \
  -v ~/patrol-data:/data \
  -e PATROL_DB_PATH=/data/patrol.db \
  -e OLLAMA_BASE_URL=http://host.docker.internal:11434/v1 \
  patrol-agent
```

镜像只启动 API 服务；看板在本机运行并通过 `PATROL_API_BASE` 指向容器映射的端口即可。Linux 宿主机若不支持 `host.docker.internal`，可加 `--add-host=host.docker.internal:host-gateway`。

告警历史库默认写在容器内的 `data/patrol.db`，容器删除后会随之丢失。上面的 `-v` 把宿主机目录挂到容器的 `/data`，再用 `PATROL_DB_PATH` 让服务把数据库写到那里，巡检历史在容器重建后得以保留。不要把宿主机目录挂到 `/app/data`：那里存放着镜像自带的 `devices.json`，挂载会把它挡住，服务启动时将找不到设备台账。

## 配置

| 环境变量 | 默认值 | 说明 |
| --- | --- | --- |
| `OLLAMA_BASE_URL` | `http://localhost:11434/v1` | Ollama 的 OpenAI 兼容接口地址 |
| `PATROL_API_BASE` | `http://localhost:8000` | 看板访问的后端地址 |
| `PATROL_DB_PATH` | 项目目录下的 `data/patrol.db` | 告警历史数据库文件的位置，容器中指向挂载目录 |

对话模型（`qwen2.5`）与嵌入模型（`bge-m3`）目前写死在 `rag.py` 顶部，需要更换时直接修改 `LLM_MODEL` / `EMBED_MODEL`。

## 项目结构

```
patrol-agent/
├── data/
│   ├── devices.json          设备台账（20 台，含各指标上下限）
│   └── patrol.db             告警历史库（运行时生成，不入库）
├── docs/manuals/             巡检手册（离心泵 / 电动阀 / 气体检测仪），RAG 语料
├── src/patrol_agent/
│   ├── telemetry.py          加载台账、模拟一轮读数
│   ├── alerts.py             读数判级
│   ├── tickets.py            按设备合并工单
│   ├── edge_agent.py         旧版单路处置建议与兜底文案（本地演示用）
│   ├── agent_tools.py        工具调用版处置建议（`/round` 在用），含降级
│   ├── knowledge.py          手册 Markdown 切块
│   ├── vector_store.py       MiniVectorStore（余弦相似度检索）
│   ├── rag.py                RAG 问答、Ollama 客户端、提示词
│   ├── graph.py              LangGraph 巡检流水线（含人工确认分支）
│   ├── history.py            告警历史 SQLite 落库与统计
│   ├── server.py             FastAPI 服务（`/ask`、`/round`、`/round/review`）；`make_advise_fn` 装配处置函数
│   └── dashboard.py          Streamlit 看板，含人工确认
├── tests/                    23 个测试文件，覆盖各模块（离线，不依赖模型）
├── Dockerfile
└── pyproject.toml
```

## 已知限制

- 读数由 `uniform(min, max)` 模拟生成，「高」级告警只在取整后恰好触边时出现，演示中大部分是「中」级告警；接入真实数据源后需按现场情况调整阈值。
- LLM 是否调用「查历史」工具依赖提示词约束，目前只在本地演示和少量真机运行中验证过，尚未做多次重复评测。
- 巡检手册暂缺「出口压力偏高」的处置条目，出口压力超上限时，建议只能参考相近条目。
- 向量库为内存实现，每次启动重新嵌入全部手册；语料变大后建议换成持久化向量库。
- `/round` 的耗时主要在本地模型推理，工单越多越慢，看板已将超时设为 600 秒。
- 语料仅 9 个小节，命中率数字的区分度有限。
- 等待确认的状态保存在内存检查点器（`InMemorySaver`）里，服务重启后未确认的工单会丢失，此时提交决定返回 409。