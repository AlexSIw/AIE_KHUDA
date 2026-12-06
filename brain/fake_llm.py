"""fake LLM — 키워드 규칙으로 LLM 출력을 흉내 낸다.

용도: 단위 테스트, GPU 없이 화면 확인, 평가 파이프라인이 끝까지 도는지 확인.
이 백엔드로 낸 평가 수치는 모델 성능이 아니다.
"""
from __future__ import annotations

import re
import time

from pydantic import BaseModel

from . import textnorm
from .catalog import Catalog
from .config import Settings
from .llm import CallRecord, LLMClient, LLMOutputError, Meter

FREE_TEXT_SLOTS = {
    "old_course",
    "target_course",
    "course_name",
    "scholarship_name",
    "semester",
    "expected_graduation",
    "missing_requirement",
    "target_major",
    "reason_brief",
}


# 중국어·영어 통화에서 fake가 하는 답 (근거 문서 첫 문장을 번역할 수 없으니 고정 문장)
CANNED_ANSWER = {"zh": "具体时间和方法请参考学校网站上的通知。", "en": "Please check the notice on the school website for the exact dates and steps."}


def _keyword_hit(keyword: str, text: str) -> tuple[int, int] | None:
    """키워드가 (띄어쓰기·사이 낱말을 무시하고) 순서대로 나오면 (길이, 위치)."""
    flat = textnorm.compact(text).lower()
    k = textnorm.compact(keyword).lower()
    if k in flat:
        return len(k), flat.find(k)
    parts = keyword.lower().split()
    if len(parts) < 2:
        return None
    pos, start = 0, None
    for part in parts:
        i = flat.find(part, pos)
        if i < 0 or (start is not None and i - pos > 3):
            return None
        start = i if start is None else start
        pos = i + len(part)
    return len(k), start


class FakeLLM(LLMClient):
    name = "fake"

    def __init__(self, settings: Settings, catalog: Catalog):
        super().__init__(settings)
        self.catalog = catalog
        self.fail_tasks: set[str] = set()  # 테스트에서 특정 단계 실패를 흉내 낼 때

    def chat_json(self, task, messages, schema_name, schema, model_cls, *, context=None, meter: Meter | None = None):
        t0 = time.perf_counter()
        if task in self.fail_tasks:
            if meter:
                meter.add(CallRecord(task=task, latency_ms=0.0, ok=False, attempts=2, error="forced"))
            raise LLMOutputError("forced failure")
        handler = {"understand": self._understand, "answer": self._answer, "rerank": self._rerank, "translate": self._translate}[task]
        out: BaseModel = model_cls.model_validate(handler(context or {}))
        if meter:
            meter.add(CallRecord(task=task, latency_ms=(time.perf_counter() - t0) * 1000, ok=True, attempts=1))
        return out

    # ---- understand -------------------------------------------------------
    def _understand(self, ctx: dict) -> dict:
        c = self.catalog
        text: str = ctx["text"]
        sid: str = ctx["turn_id"]
        state = ctx["state"]
        p = state.pending

        found: list[tuple[int, int, str]] = []  # (길이, 위치, id)
        for it in c.inquiry_types.values():
            hits = [h for h in (_keyword_hit(k, text) for k in it.keywords) if h]
            if hits:
                length, pos = max(hits)
                found.append((length, pos, it.id))
        top = sorted(found, key=lambda v: -v[0])[:2]  # 가장 구체적인 단서 2개
        intents = [v[2] for v in sorted(top, key=lambda v: v[1])]  # 말한 순서대로

        vals: list[dict] = []

        def add(slot: str, value: str | None) -> None:
            if value:
                vals.append({"slot": slot, "value": value, "evidence_turn": sid, "quote": text})

        dept = c.slots["department"]
        add("department", textnorm.match_canonical(text, dept.values, dept.aliases))
        m = re.search(r"(\d{2,4}|[일이삼사오육칠팔구십]+)\s*(학번|级)|class of \d{4}", text, re.I)
        if m:
            add("admission_year", textnorm.normalize_year(m.group()))
        elif p.kind == "slot" and p.slot == "admission_year":
            add("admission_year", textnorm.normalize_year(text))
        m = re.search(r"(\d{2,4})\s*년?도?\s*교육과정", text)
        if m:
            add("curriculum_year", textnorm.normalize_year(m.group(1)))
        elif p.kind == "slot" and p.slot == "curriculum_year" and not textnorm.is_dont_know(text):
            add("curriculum_year", textnorm.normalize_year(text))
        for slot in ("leave_type", "program"):
            sd = c.slots[slot]
            add(slot, textnorm.match_canonical(text, sd.values, sd.aliases))
        m = re.search(r"(\d+|한|두|세|네|다섯|여섯)\s*학기", text)
        if (p.kind == "slot" and p.slot == "leave_count") or (m and "휴학" in text):
            n = textnorm.first_number(m.group() if m else text)
            add("leave_count", str(n) if n is not None else None)
        if p.kind == "slot" and p.slot in FREE_TEXT_SLOTS and not textnorm.is_dont_know(text):
            add(p.slot, textnorm.strip_ending(text))

        unknown = []
        if p.kind == "slot" and p.slot and textnorm.is_dont_know(text):
            unknown.append({"slot": p.slot, "evidence_turn": sid})

        offer = "none"
        if p.kind == "offer":
            offer = "yes" if textnorm.YES_RE.search(text) else "no" if textnorm.NO_RE.search(text) else "none"

        choice = textnorm.best_option(text, p.option_labels) if p.kind == "choice" else None

        return {
            "intents": intents,
            "slot_values": vals,
            "unknown_slots": unknown,
            "offer_reply": offer,
            "option_choice": choice,
            "wants_human": bool(textnorm.HUMAN_RE.search(text)),
            "wants_end": bool(textnorm.END_RE.search(text)),
        }

    # ---- answer / rerank --------------------------------------------------
    def _answer(self, ctx: dict) -> dict:
        chunks = ctx["chunks"]
        first = chunks[0]
        if ctx.get("lang") in CANNED_ANSWER:
            return {"grounded": True, "used": [first.id], "needs_personal_judgment": False, "say": CANNED_ANSWER[ctx["lang"]]}
        sentences = re.split(r"(?<=다\.)\s+", first.text)
        return {"grounded": True, "used": [first.id], "needs_personal_judgment": False, "say": " ".join(sentences[:2])}

    def _translate(self, ctx: dict) -> dict:
        return {"items": [{"id": str(i), "ko": f"(번역) {x['text']}"} for i, x in enumerate(ctx["items"])]}

    def _rerank(self, ctx: dict) -> dict:
        duties = ctx["duties"]
        return {"ranking": [{"duty_id": d.id, "score": max(0.0, 0.8 - 0.3 * i), "reason": "fake: 입력 순서"} for i, d in enumerate(duties)]}
