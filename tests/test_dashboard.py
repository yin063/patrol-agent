"""M3 第 3 关第三步验收测试（导师写的，别改）：看板支持人工确认。

用 Streamlit 自带的 AppTest 不开浏览器地运行看板脚本，
httpx.post 换成按剧本回答的假函数，全程不连后端。
"""

import json
from pathlib import Path

import httpx
from streamlit.testing.v1 import AppTest

DASHBOARD = Path(__file__).resolve().parents[1] / "src" / "patrol_agent" / "dashboard.py"

ROUND_DONE = {
    "readings": [{"device_id": "XV-201"}],
    "alerts": [{"device_id": "XV-201"}],
    "tickets": [{"device_id": "XV-201", "level": "中"}],
    "advice": ["SENTINEL:XV-201"],
}
ROUND_WAITING = {
    **ROUND_DONE,
    "status": "waiting_review",
    "thread_id": "round-1",
    "pending": [
        {"device_id": "P-101", "advice": "SENTINEL:P-101"},
        {"device_id": "P-103", "advice": "SENTINEL:P-103"},
    ],
}
ROUND_FINAL = {
    "readings": [],
    "alerts": [],
    "tickets": [{"device_id": "P-101", "review": "已确认"}],
    "advice": ["SENTINEL:P-101"],
}


def ok(url: str, data: dict) -> httpx.Response:
    return httpx.Response(200, json=data, request=httpx.Request("POST", url))


def run_round(monkeypatch, replies: list) -> tuple[AppTest, list]:
    """把 httpx.post 换成假的，按顺序吐出 replies；按下「巡检一轮」后返回页面和调用记录。"""
    calls: list = []
    queue = list(replies)

    def fake_post(url, **kwargs):
        calls.append((url, kwargs.get("json")))
        return queue.pop(0)(url)

    monkeypatch.setattr(httpx, "post", fake_post)
    app = AppTest.from_file(str(DASHBOARD), default_timeout=20)
    app.run()  # 先跑一遍，页面上才有按钮可点
    next(b for b in app.button if b.label == "巡检一轮").click().run()
    return app, calls


def click_submit(app: AppTest) -> None:
    next(b for b in app.button if b.label == "提交决定").click().run()


def test_round_without_high_tickets_shows_the_result(monkeypatch) -> None:
    """没有高等级工单：和以前一样，直接显示指标、工单和处置建议。"""
    app, _ = run_round(monkeypatch, [lambda url: ok(url, ROUND_DONE)])
    assert not app.exception
    assert [m.value for m in app.metric] == ["1", "1", "1"]
    assert app.markdown[-1].value == "**1.** SENTINEL:XV-201"
    assert not app.radio


def test_paused_round_asks_for_review_instead_of_showing_advice(monkeypatch) -> None:
    """有高等级工单：提示等待确认，逐张列出待确认的工单，不把建议当成结论显示。"""
    app, _ = run_round(monkeypatch, [lambda url: ok(url, ROUND_WAITING)])
    assert not app.exception
    assert "等待确认" in app.warning[0].value
    assert [r.label for r in app.radio] == ["工单：P-101", "工单：P-103"]
    # 没人表态就不放行：默认选中的是「驳回」
    assert [r.value for r in app.radio] == ["驳回", "驳回"]
    assert "处置建议" not in [h.value for h in app.subheader]


def test_pending_review_survives_a_rerun(monkeypatch) -> None:
    """看板每点一下都会从头重跑脚本：待确认的工单要靠 session_state 留住。"""
    app, _ = run_round(monkeypatch, [lambda url: ok(url, ROUND_WAITING)])
    app.run()  # 用户做了任何会触发重跑的操作
    assert [r.label for r in app.radio] == ["工单：P-101", "工单：P-103"]


def test_submit_sends_one_decision_per_ticket(monkeypatch) -> None:
    """逐张选好后提交：决定表里每张待确认工单各有一条，值是 approve 或 reject。"""
    app, calls = run_round(
        monkeypatch, [lambda url: ok(url, ROUND_WAITING), lambda url: ok(url, ROUND_FINAL)]
    )
    app.radio[0].set_value("确认").run()
    click_submit(app)
    assert calls[1] == (
        "http://localhost:8000/round/review",
        {"thread_id": "round-1", "decisions": {"P-101": "approve", "P-103": "reject"}},
    )
    assert not app.exception
    assert not app.radio
    assert "处置建议" in [h.value for h in app.subheader]
    # st.json 元素的值是 ASCII 转义后的字符串，先解析回字典再看
    assert [json.loads(item.value).get("review") for item in app.json] == ["已确认"]


def test_conflict_clears_the_pending_review(monkeypatch) -> None:
    """这一轮已经不在等待（比如服务重启过）：显示后端的说明，并清掉待确认状态。"""
    app, _ = run_round(
        monkeypatch,
        [
            lambda url: ok(url, ROUND_WAITING),
            lambda url: httpx.Response(
                409,
                json={"detail": "这一轮不在等待确认"},
                request=httpx.Request("POST", url),
            ),
        ],
    )
    click_submit(app)
    assert not app.exception
    assert any("不在等待确认" in item.value for item in app.error)
    assert "review" not in app.session_state
