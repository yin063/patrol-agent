from patrol_agent.evaluate import run_eval


class FakeStore:
    """假向量库：问题里带"泵"就返回泵的手册块，否则返回阀门的上报规则块。"""

    def search_with_scores(self, query, top_k=3):
        if "泵" in query:
            return [("离心泵巡检手册·巡检要点\n……", 0.9)]
        return [("电动阀巡检手册·上报规则\n……", 0.9)]

def test_half_hit():
    eval_set = [
        {"question": "泵的轴承受热了怎么办", "expect": "离心泵巡检手册·巡检要点"},
        {"question": "阀门不动了", "expect": "电动阀巡检手册·巡检要点"},
    ]
    result = run_eval(FakeStore(), eval_set)
    assert result["hit_rate"] == 0.5
    assert result["missed"] == [{"question": "阀门不动了", "expect": "电动阀巡检手册·巡检要点"}]

def test_all_hit():
    eval_set = [
        {"question": "泵的轴承受热了怎么办", "expect": "离心泵巡检手册·巡检要点"},
        {"question": "泵的密封件需要更换", "expect": "离心泵巡检手册·巡检要点"},
    ]
    result = run_eval(FakeStore(), eval_set)
    assert result["hit_rate"] == 1.0
    assert result["missed"] == []


class RecordingStore:
    def search_with_scores(self, query, top_k=3):
        self.last_top_k = top_k
        chunks = [
        ("离心泵巡检手册·巡检要点\n……", 0.9),
        ("电动阀巡检手册·巡检要点\n……", 0.8),
        ("气体检测仪巡检手册·巡检要点\n……", 0.7),
    ]
        return chunks[:top_k]   # 只返回前 top_k 段，模拟"只取前几名"
def test_top_k_passed():
    store = RecordingStore()
    eval_set = [
        {"question": "阀门的问题", "expect": "电动阀巡检手册·巡检要点"},
    ]
    result = run_eval(store, eval_set, top_k=1)
    assert store.last_top_k == 1
    assert result["hit_rate"] == 0.0
    assert len(result["missed"]) == 1



def test_empty():
    result = run_eval(FakeStore(), [])
    assert result["hit_rate"] == 0.0
    assert result["missed"] == []
