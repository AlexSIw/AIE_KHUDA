"""BM25 검색 — 형태소 분석기 없이 어절 + 글자 2-gram으로 한국어를 다룬다.

bge-m3 같은 벡터 검색은 나중에 이 인터페이스(search)를 그대로 두고 붙인다.
"""
from __future__ import annotations

import math
import re
from collections import Counter


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[0-9A-Za-z]+|[가-힣]+", (text or "").lower())
    toks: list[str] = []
    for w in words:
        toks.append(w)
        if re.fullmatch(r"[가-힣]+", w) and len(w) >= 2:
            toks.extend(w[i : i + 2] for i in range(len(w) - 1))
    return toks


class BM25Index:
    def __init__(self, docs: list[tuple[str, str]], k1: float = 1.2, b: float = 0.75):
        self.ids = [d[0] for d in docs]
        self.k1, self.b = k1, b
        self.tfs = [Counter(tokenize(t)) for _, t in docs]
        self.lens = [sum(tf.values()) for tf in self.tfs]
        self.avg = (sum(self.lens) / len(self.lens)) if self.lens else 1.0
        df: Counter = Counter()
        for tf in self.tfs:
            df.update(tf.keys())
        n = len(docs)
        self.idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}

    def scores(self, query: str) -> dict[str, float]:
        q = Counter(tokenize(query))
        out: dict[str, float] = {}
        for i, tf in enumerate(self.tfs):
            s = 0.0
            for t in q:
                if t not in tf:
                    continue
                f = tf[t]
                s += self.idf.get(t, 0.0) * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.lens[i] / self.avg))
            out[self.ids[i]] = s
        return out

    def search(self, query: str, k: int = 5) -> list[tuple[str, float]]:
        s = self.scores(query)
        return sorted(s.items(), key=lambda kv: kv[1], reverse=True)[:k]
