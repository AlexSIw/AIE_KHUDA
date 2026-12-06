"""담당 선생님 라우팅 — 업무분장표 = 라우팅 DB (v0.2 §⑤, 차별점 ③).

1. 문의 유형의 업무 범주 + 슬롯 조건(예: 학과)으로 후보를 거른다.
2. 학생 발화로 BM25 점수를 더한다.
3. 유형을 모르면(또는 설정에 따라) LLM이 후보를 재순위한다.
4. top1 ≥ 0.7 이고 격차 ≥ 0.15면 단일, 아니면 구분 질문 1개 → 그래도 애매하면 후보 2명.
"""
from __future__ import annotations

from pathlib import Path

from .catalog import Catalog, Duty
from .llm import LLMClient, LLMError, Meter
from .retrieval import BM25Index
from .schemas import Rerank, rerank_schema
from .state import CallState, IntentState, RouteCandidate, Routing

TOP1_MIN = 0.7
GAP_MIN = 0.15
BM25_NORM_FLOOR = 4.0
FALLBACK_CATEGORY = "complaint"


def _ambiguous(scored: list) -> bool:
    top1 = scored[0][1] if scored else 0.0
    top2 = scored[1][1] if len(scored) > 1 else 0.0
    return not (top1 >= TOP1_MIN and top1 - top2 >= GAP_MIN)


class Router:
    def __init__(self, catalog: Catalog, llm: LLMClient | None = None, rerank_mode: str = "off"):
        self.catalog = catalog
        self.llm = llm
        self.rerank_mode = rerank_mode
        self.index = BM25Index([(d.id, d.search_text()) for d in catalog.duties.values()])
        self.rerank_system = (Path(__file__).parent / "prompts" / "rerank_system.md").read_text(encoding="utf-8")

    def route(self, intent: IntentState, state: CallState, meter: Meter | None = None) -> Routing:
        c = self.catalog
        if intent.chosen_duty:
            d = c.duties[intent.chosen_duty]
            return Routing(candidates=self._expand([(d, 1.0, "학생이 구분 질문에서 선택")]), ambiguous=False, method="choice")

        itype = c.inquiry(intent.id)
        text = self._query_text(intent, state)
        raw = self.index.scores(text)
        mx = max(raw.values()) if raw else 0.0
        denom = max(mx, BM25_NORM_FLOOR)  # 겹치는 말이 거의 없을 때 작은 점수가 1.0으로 부풀지 않게
        scored: list[tuple[Duty, float, str]] = []
        for d in c.duties.values():
            mismatch = [k for k, allowed in d.conditions.items() if state.filled(k) and state.filled(k) not in allowed]
            if mismatch:
                continue
            bm = raw.get(d.id, 0.0) / denom
            reasons = []
            if itype:
                cat = 1.0 if d.category == itype.route_to_duty else 0.0
                score = 0.7 * cat + 0.3 * bm
                if cat:
                    reasons.append(f"문의 유형 '{itype.name}' → {d.name}")
            else:
                score = bm
                reasons.append(f"발화 검색 일치도 {bm:.2f}")
            for k in d.conditions:
                if state.filled(k):
                    reasons.append(f"{c.slots[k].label}={state.filled(k)} 일치")
            scored.append((d, score, ", ".join(reasons) or "발화 검색"))
        scored.sort(key=lambda x: x[1], reverse=True)
        method = "rule" if itype else "bm25"
        fallback = next(iter(c.duties_in(FALLBACK_CATEGORY)), None)

        use_llm = self.llm and (self.rerank_mode == "always" or (self.rerank_mode == "unknown_only" and itype is None))
        reranked = None
        if use_llm:
            pool = [x[0] for x in scored[:4]]
            if itype is None and fallback and fallback not in pool:
                pool.append(fallback)  # "맞는 업무 없음"을 고를 수 있게
            reranked = self._rerank(text, pool, meter)
            if reranked:
                scored = reranked
                method = "llm_rerank"

        if itype is None and fallback and (not reranked or _ambiguous(scored)):
            # 유형을 모르면 BM25만으로는 "신청·어디서" 같은 흔한 말에 끌려간다.
            # LLM 재순위가 확신하지 않는 한, 아무 업무나 고르지 말고 일반 민원 담당에게 넘긴다.
            scored = [(fallback, 0.75, "문의 유형을 알 수 없어 일반 민원 담당으로")] + [
                (d, min(s, 0.5), r) for d, s, r in scored if d.id != fallback.id
            ]
            method += "+fallback"

        return Routing(candidates=self._expand(scored[:3]), ambiguous=_ambiguous(scored), method=method)

    def _query_text(self, intent: IntentState, state: CallState) -> str:
        turns = state.student_turns()
        if intent.source_turn:
            ids = [t.id for t in turns]
            if intent.source_turn in ids:
                turns = turns[ids.index(intent.source_turn) :]
        return " ".join(t.text for t in turns)

    def _expand(self, duties: list[tuple[Duty, float, str]]) -> list[RouteCandidate]:
        out: list[RouteCandidate] = []
        seen: set[str] = set()
        for d, score, reason in duties:
            for rank, sid in enumerate(d.staff):
                if sid in seen:
                    continue
                seen.add(sid)
                r = reason if rank == 0 else f"{reason} (같은 업무 {rank + 1}순위 담당)"
                out.append(RouteCandidate(duty_id=d.id, staff_id=sid, score=round(score * (1 - 0.05 * rank), 3), reason=r))
        return out[:3]

    def _rerank(self, text: str, duties: list[Duty], meter: Meter | None):
        if not duties:
            return None
        lines = ["## 학생 발화", text, "", "## 후보 업무 (duty_id | 이름 | 설명)"]
        lines += [f"- {d.id} | {d.name} | {d.description}" for d in duties]
        msgs = [{"role": "system", "content": self.rerank_system}, {"role": "user", "content": "\n".join(lines)}]
        try:
            rr = self.llm.chat_json(
                "rerank",
                msgs,
                "rerank",
                rerank_schema([d.id for d in duties]),
                Rerank,
                context={"duties": duties, "text": text},
                meter=meter,
            )
        except LLMError:
            return None
        by_id = {d.id: d for d in duties}
        out = []
        for item in rr.ranking:
            if item.duty_id in by_id and item.duty_id not in [x[0].id for x in out]:
                out.append((by_id[item.duty_id], max(0.0, min(1.0, item.score)), item.reason))
        for d in duties:  # LLM이 빠뜨린 후보는 0점으로 뒤에
            if d.id not in [x[0].id for x in out]:
                out.append((d, 0.0, "재순위에서 제외"))
        out.sort(key=lambda x: x[1], reverse=True)
        return out
