
from __future__ import annotations

import math
from collections.abc import Callable


def cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(x * x for x in b)))




class MiniVectorStore:

    def __init__(self, embed_fn: Callable[[str], list[float]]) -> None:
        self.embed_fn = embed_fn
        self.texts: list[str] = []
        self.vectors: list[list[float]] = []

    def add(self, text: str) -> None:
        self.texts.append(text)
        self.vectors.append(self.embed_fn(text))

    def search(self, query: str, top_k: int = 2) -> list[str]:
        query_vector = self.embed_fn(query)
        similarities = [
            (cosine_similarity(query_vector, vector), i)
            for i, vector in enumerate(self.vectors)
        ]
        similarities.sort(key=lambda x: x[0], reverse=True)
        return [self.texts[i] for _, i in similarities[:top_k]]

    def search_with_scores(self, query: str, top_k: int = 2) -> list[tuple[str, float]]:
        query_vector = self.embed_fn(query)
        similarities = [
            (cosine_similarity(query_vector, vector), i)
            for i, vector in enumerate(self.vectors)
        ]
        similarities.sort(key=lambda x: x[0], reverse=True)
        return [(self.texts[i], score) for score, i in similarities[:top_k]]

