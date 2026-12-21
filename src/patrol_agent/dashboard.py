import os

import httpx
import streamlit as st

BASE = os.environ.get("PATROL_API_BASE", "http://localhost:8000")

st.set_page_config(page_title="设备巡检智能体平台", layout="wide")
st.title("设备巡检智能体平台")

# =========================================================
# 1. 一键巡检一轮：POST /round
# =========================================================
st.header("一键巡检")

if st.button("巡检一轮", type="primary"):
    with st.spinner("边端 Agent 正在翻手册……约 1-2 分钟"):
        try:
            resp = httpx.post(f"{BASE}/round", timeout=600)
            resp.raise_for_status()
            data = resp.json()
        except httpx.TimeoutException:
            st.error("请求超时：后端处理超过 600 秒，请检查模型服务是否正常。")
        except httpx.ConnectError:
            st.error(f"连接失败：请确认后端已启动在 {BASE}。")
        except httpx.HTTPStatusError as exc:
            st.error(f"后端返回错误 {exc.response.status_code}：{exc.response.text}")
        except Exception as exc:
            st.error(f"发生未知错误：{exc}")
        else:
            readings = data.get("readings", [])
            alerts = data.get("alerts", [])
            tickets = data.get("tickets", [])
            advice = data.get("advice", [])

            # 三个指标卡
            col1, col2, col3 = st.columns(3)
            col1.metric("读数条数", len(readings))
            col2.metric("告警条数", len(alerts))
            col3.metric("工单数", len(tickets))

            # 工单展示
            st.subheader("工单")
            if tickets:
                for idx, ticket in enumerate(tickets, 1):
                    with st.expander(f"工单 {idx}：{ticket.get('device_id', '未知设备')}"):
                        st.json(ticket)
            else:
                st.info("本轮无告警，未生成工单。")

            # 处置建议逐条展示
            st.subheader("处置建议")
            if advice:
                for idx, item in enumerate(advice, 1):
                    st.markdown(f"**{idx}.** {item}")
            else:
                st.info("本轮无处置建议。")

# =========================================================
# 2. 手册问答：POST /ask
# =========================================================
st.divider()
st.header("手册问答")

question = st.text_input("问手册", placeholder="例如：离心泵出口压力超过上限怎么处理？")

if st.button("提问"):
    if not question.strip():
        st.warning("请先输入问题。")
    else:
        with st.spinner("正在检索手册并生成回答……"):
            try:
                resp = httpx.post(
                    f"{BASE}/ask",
                    json={"question": question.strip(), "top_k": 3},
                    timeout=600,
                )
                resp.raise_for_status()
                result = resp.json()
            except httpx.TimeoutException:
                st.error("请求超时：后端生成回答超过 600 秒。")
            except httpx.ConnectError:
                st.error(f"连接失败：请确认后端已启动在 {BASE}。")
            except httpx.HTTPStatusError as exc:
                st.error(f"后端返回错误 {exc.response.status_code}：{exc.response.text}")
            except Exception as exc:
                st.error(f"发生未知错误：{exc}")
            else:
                st.write(result.get("answer", "（后端未返回 answer 字段）"))
