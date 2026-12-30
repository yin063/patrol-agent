import os

import httpx
import streamlit as st

BASE = os.environ.get("PATROL_API_BASE", "http://localhost:8000")


def show_round(data: dict) -> None:
    """展示一轮巡检的结果：指标卡、工单、处置建议。"""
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


def show_review(thread_id: str, pending: list) -> None:
    """展示等待确认的工单，由班长逐张选择后提交给 /round/review。

    Streamlit 每次点击都会把脚本从头重跑一遍，所以这一轮的信息只能从参数里拿，
    提交的结果要写回 st.session_state，它才是页面的记事本。

    分三步：
    1. 逐张待确认的工单各放一个单选框。标签写「工单：设备号」，选项是 ["确认", "驳回"]，
       默认选中「驳回」（没人表态就不放行），并把这条建议的原文显示在单选框下面。
       单选框必须带 key，写法是 key=f"review_{thread_id}_{序号}"，否则会报重复。
    2. 把每张工单的选择折成一张决定表：选「确认」记 "approve"，选「驳回」记 "reject"。
    3. 放一个名为「提交决定」的按钮。点击后用 httpx.post 请求 f"{BASE}/round/review"，
       请求体是 {"thread_id": thread_id, "decisions": 决定表}，timeout=60。
       成功时：把响应的 json 存进 st.session_state["result"]，
       再执行 st.session_state.pop("review")，最后调用 st.rerun() 让页面按新状态重新显示。
       失败时（resp.raise_for_status() 抛出 httpx.HTTPStatusError）：同样清掉 "review"，
       用 st.error 显示后端返回的说明，它在 exc.response.json()["detail"] 里。
    """
    st.subheader("高危工单人工确认")

    choice_map = {"确认": "approve", "驳回": "reject"}
    decisions: dict[str, str] = {}

    # 1. 逐张工单放单选框 + 展示建议原文
    for i, item in enumerate(pending):
        device_id = item.get("device_id", "未知设备")
        choice = st.radio(
            f"工单：{device_id}",
            options=["确认", "驳回"],
            index=1,  # 默认选中「驳回」
            key=f"review_{thread_id}_{i}",
        )
        st.write(item.get("advice", "（无建议内容）"))
        st.divider()

        # 2. 折成决定表
        decisions[device_id] = choice_map[choice]

    # 3. 提交决定
    if st.button("提交决定", type="primary"):
        try:
            resp = httpx.post(
                f"{BASE}/round/review",
                json={"thread_id": thread_id, "decisions": decisions},
                timeout=60,
            )
            resp.raise_for_status()
        except httpx.HTTPStatusError as exc:
            # 失败：清掉 review，展示后端 detail
            st.session_state.pop("review", None)
            try:
                detail = exc.response.json().get("detail", exc.response.text)
            except Exception:
                detail = exc.response.text
            st.error(f"提交失败：{detail}")
        else:
            # 成功：保存结果，清掉 review，重跑页面
            st.session_state["result"] = resp.json()
            st.session_state.pop("review", None)
            st.rerun()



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
            # 新的一轮开始，上一轮的结果和待确认状态都作废
            st.session_state.pop("result", None)
            st.session_state.pop("review", None)
            if data.get("status") == "waiting_review":
                st.session_state["review"] = {
                    "thread_id": data["thread_id"],
                    "pending": data["pending"],
                }
            else:
                st.session_state["result"] = data

# 页面每重跑一次，都按 session_state 里记着的状态决定显示什么：
# 有等待确认的一轮，就只显示待确认的工单；否则显示上一轮的结果。
if "review" in st.session_state:
    pending = st.session_state["review"]["pending"]
    notice = f"本轮有 {len(pending)} 张高等级工单等待确认，确认前不下发处置建议。"
    st.warning(notice + "其余工单在本轮确认完成后一并显示。")
    show_review(st.session_state["review"]["thread_id"], pending)
elif "result" in st.session_state:
    show_round(st.session_state["result"])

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
