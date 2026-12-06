"""공지형·절차형 답변 — 근거 문서가 있을 때만 답한다 (v0.2 §③ 안전장치).

LLM이 grounded=false거나 개인 판단이 필요하다고 하면 답하지 않는다.
LLM이 문서에 없는 날짜·숫자를 말하면 코드가 잡아서 답하지 않는다.
"""
from __future__ import annotations

import re
from pathlib import Path

from . import textnorm
from .catalog import Catalog, Chunk, InquiryType
from .llm import LLMClient, Meter
from .schemas import AnswerDraft, answer_schema
from .state import CallState, IntentState


ANSWER_LANG = {"ko": "한국어", "zh": "중국어 (간체)", "en": "영어"}
_MONTHS = "january february march april may june july august september october november december".split()
_DATE = r"(\d{1,2})\s*[월月]\s*(\d{1,2})\s*[일日号]"
_EN_DATE = r"\b(" + "|".join(_MONTHS) + r")\s+(\d{1,2})(?:st|nd|rd|th)?\b"


def unsupported_numbers(say: str, chunks: list[Chunk]) -> list[str]:
    """say에 나온 날짜·숫자 중 근거 문서에 없는 것. 근거 문서는 한국어("3월 4일")라 날짜를 그 꼴로 맞춰 본다."""
    src = textnorm.compact(" ".join(c.text for c in chunks))
    dates = [(m, d) for m, d in re.findall(_DATE, say)]
    dates += [(str(_MONTHS.index(mon.lower()) + 1), d) for mon, d in re.findall(_EN_DATE, say, re.I)]
    bad = [f"{m}월 {d}일" for m, d in dates if f"{m}월{d}일" not in src]
    no_dates = re.sub(_EN_DATE, " ", re.sub(_DATE, " ", say), flags=re.I)
    for n in re.findall(r"\d[\d,]*", no_dates):
        n = n.replace(",", "")
        if len(n) >= 2 and n not in src:
            bad.append(n)
    return bad


class Answerer:
    def __init__(self, llm: LLMClient, catalog: Catalog):
        self.llm = llm
        self.catalog = catalog
        self.system = (Path(__file__).parent / "prompts" / "answer_system.md").read_text(encoding="utf-8")

    def question_text(self, intent: IntentState, state: CallState) -> str:
        turns = state.student_turns()
        ids = [t.id for t in turns]
        if intent.source_turn in ids:
            turns = turns[ids.index(intent.source_turn) :]
        return "\n".join(f"{t.id}: {t.text}" for t in turns[-3:])

    def answer(self, itype: InquiryType, intent: IntentState, state: CallState, meter: Meter | None = None) -> tuple[AnswerDraft | None, str]:
        """(초안, 거절 사유). 초안이 None이거나 grounded=False면 답하지 않는다."""
        chunks = [self.catalog.chunks[c] for c in itype.answer_docs]
        if not chunks:
            return None, "근거 문서 없음"
        question = self.question_text(intent, state)
        docs = "\n\n".join(f"[{c.id}] {c.title}\n{c.text}" for c in chunks)
        msgs = [
            {"role": "system", "content": self.system},
            {
                "role": "user",
                "content": f"## 답변 언어\n{ANSWER_LANG[state.lang]}\n\n## 근거 문서\n{docs}\n\n## 학생 질문 (최근 발화)\n{question}",
            },
        ]
        ids = [c.id for c in chunks]
        draft = self.llm.chat_json(
            "answer",
            msgs,
            "answer",
            answer_schema(ids),
            AnswerDraft,
            context={"chunks": chunks, "question": question, "itype": itype, "lang": state.lang},
            meter=meter,
        )
        draft.used = [u for u in draft.used if u in ids] or (ids[:1] if draft.grounded else [])
        if not draft.grounded:
            return draft, "LLM: 근거 문서에 답 없음"
        if draft.needs_personal_judgment:
            return draft, "LLM: 개인 판단 필요"
        if not draft.say.strip():
            return draft, "빈 답변"
        bad = unsupported_numbers(draft.say, chunks)
        if bad:
            draft.grounded = False
            return draft, f"문서에 없는 숫자: {', '.join(bad)}"
        return draft, ""
