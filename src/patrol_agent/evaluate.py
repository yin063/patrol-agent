import json
from pathlib import Path


def run_eval(store, eval_set: list[dict], top_k: int = 3) -> dict:
    missed: list[dict] = []
    hit_count = 0
    for item in eval_set:
        hits = store.search_with_scores(item["question"], top_k=top_k)
        chunks = [text for text, _score in hits]
        if any(item["expect"] in chunk for chunk in chunks):
            hit_count += 1
        else:
            missed.append({"question":item["question"], "expect": item["expect"]})
    total = len(eval_set)
    return {"hit_rate": hit_count / total if total else 0.0, "missed": missed}

if __name__ == "__main__":
    from patrol_agent.rag import build_store, make_client

    client = make_client()
    store = build_store(client)
    eval_path = Path(__file__).resolve().parents[2] / "data" / "eval_set.json"
    eval_set = json.loads(eval_path.read_text(encoding="utf-8"))
    for k in [1, 2, 3]:
        result = run_eval(store, eval_set, top_k=k)
        print(f"Hit@{k} = {result['hit_rate']:.1%}  ({len(eval_set)} 题)")
        for m in result["missed"]:
            print("  未命中:", m["question"], "| 期望:", m["expect"])
