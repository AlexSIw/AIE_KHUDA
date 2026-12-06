"""이해 단계 — LLM이 의도·슬롯 값·예/아니오 답을 JSON으로 뽑고, 코드가 검증한다.

학생에게 할 말(say)은 여기서 만들지 않는다. 다음에 무엇을 물을지는 slot_policy가 정한다.
그래서 판단형 문의에서 봇이 결론을 지어낼 통로가 없다 (v0.2 차별점 ①).
"""
from __future__ import annotations

from pathlib import Path

from . import textnorm
from .catalog import Catalog
from .llm import LLMClient, Meter
from .schemas import Understanding, understanding_schema
from .state import CallState

PROMPTS = Path(__file__).parent / "prompts"
HISTORY_TURNS = 14
LANG_NAMES = {"ko": "한국어", "zh": "중국어", "en": "영어"}


def load_prompt(name: str) -> str:
    return (PROMPTS / name).read_text(encoding="utf-8")


def catalog_text(catalog: Catalog) -> str:
    lines = []
    for it in catalog.inquiry_types.values():
        ex = " / ".join(it.examples[:3])
        lines.append(f"- {it.id} | {it.name} | {it.description} | 예: {ex}")
    return "\n".join(lines)


def slots_text(catalog: Catalog) -> str:
    lines = []
    for sd in catalog.slots.values():
        vals = " / ".join(sd.values) if sd.values else "-"
        lines.append(f"- {sd.name} | {sd.label} | {vals}")
    return "\n".join(lines)


class Understander:
    def __init__(self, llm: LLMClient, catalog: Catalog):
        self.llm = llm
        self.catalog = catalog
        # 시스템 프롬프트는 통화마다 같다 → 서버의 prefix caching 효과를 받는다.
        self.system = load_prompt("understand_system.md").replace("{catalog}", catalog_text(catalog)).replace("{slots}", slots_text(catalog))
        self.schema = understanding_schema(catalog)

    def user_message(self, state: CallState) -> str:
        c = self.catalog
        lines = [f"## 통화 언어: {LANG_NAMES[state.lang]}", "", "## 지금까지 파악한 것"]
        known = [i.id for i in state.intents if i.id]
        lines.append(f"문의 유형: {', '.join(known) if known else '아직 없음'}")
        filled = [f"{k}={v.value} ({','.join(v.evidence)})" for k, v in state.slots.items() if v.status == "filled"]
        lines.append("채워진 칸: " + (", ".join(filled) or "없음"))
        unknown = [k for k, v in state.slots.items() if v.status == "unknown"]
        if unknown:
            lines.append("학생이 모른다고 한 칸: " + ", ".join(unknown))
        p = state.pending
        if p.kind == "slot" and p.slot:
            lines.append(f"봇의 직전 질문: [칸 {p.slot} ({c.slots[p.slot].label})] \"{p.text}\"")
        elif p.kind == "offer":
            lines.append(f"봇의 직전 질문: [예/아니오] \"{p.text}\"")
        elif p.kind == "choice":
            opts = "; ".join(f"{i}: {lab}" for i, lab in enumerate(p.option_labels))
            lines.append(f"봇의 직전 질문: [선택지] {opts}")
        elif p.kind == "callback":
            lines.append("봇의 직전 질문: [연락처] 휴대폰 번호를 물음")
        lines += ["", "## 대화 (최근)"]
        for t in state.turns[-HISTORY_TURNS:]:
            who = "학생" if t.speaker == "student" else "봇"
            lines.append(f"{t.id} {who}: {t.text}")
        return "\n".join(lines)

    def run(self, state: CallState, meter: Meter | None = None) -> "CleanUnderstanding":
        msgs = [{"role": "system", "content": self.system}, {"role": "user", "content": self.user_message(state)}]
        latest = state.student_turns()[-1]
        u = self.llm.chat_json(
            "understand",
            msgs,
            "understanding",
            self.schema,
            Understanding,
            context={"state": state, "catalog": self.catalog, "text": latest.text, "turn_id": latest.id},
            meter=meter,
        )
        return self.clean(u, state)

    # ---- 검증 -------------------------------------------------------------
    def clean(self, u: Understanding, state: CallState) -> "CleanUnderstanding":
        c = self.catalog
        student = {t.id: t.text for t in state.student_turns()}
        latest_id = state.student_turns()[-1].id
        out = CleanUnderstanding(
            intents=[i for i in dict.fromkeys(u.intents) if i in c.inquiry_types][:2],
            offer_reply=u.offer_reply,
            option_choice=u.option_choice,
            wants_human=u.wants_human,
            wants_end=u.wants_end,
        )
        for sv in u.slot_values:
            if sv.slot not in c.slots:
                continue
            norm = c.normalize_slot(sv.slot, sv.value)
            if norm is None:
                continue
            if state.lang == "ko":
                ev, quote = self._support(sv.slot, sv.value, norm, sv.evidence_turn, student, latest_id), None
            else:
                ev, quote = self._support_quote(sv.slot, norm, sv.quote, sv.evidence_turn, student, latest_id), sv.quote.strip()
            if ev is None:
                out.dropped.append({"slot": sv.slot, "value": sv.value, "reason": "근거 발화에서 찾지 못함"})
                continue
            out.slot_values.append((sv.slot, norm, ev, quote))
        for us in u.unknown_slots:
            if us.slot in c.slots:
                ev = us.evidence_turn if us.evidence_turn in student else latest_id
                out.unknown_slots.append((us.slot, ev))
        return out

    def _support(self, slot: str, raw: str, norm: str, ev: str, student: dict[str, str], latest_id: str) -> str | None:
        """값이 실제로 학생 발화에 있는지 확인하고, 근거 발화 id를 돌려준다. 없으면 None (환각 방지)."""
        c = self.catalog
        sd = c.slots[slot]

        def supported(text: str) -> bool:
            if slot in ("admission_year", "curriculum_year"):
                return norm in text or norm[2:] in textnorm.compact(text) or textnorm.normalize_year(text) == norm
            if slot == "leave_count":
                return textnorm.first_number(text) == int(norm)
            if sd.values or sd.aliases:
                if textnorm.match_canonical(text, sd.values, sd.aliases) == norm:
                    return True
            return max(textnorm.overlap_ratio(norm, text), textnorm.overlap_ratio(raw, text)) >= 0.5

        order = ([ev] if ev in student else []) + [latest_id] + [tid for tid in reversed(list(student)) if tid not in (ev, latest_id)]
        for tid in order:
            if supported(student[tid]):
                return tid
        return None


    @staticmethod
    def _support_quote(slot: str, norm: str, quote: str, ev: str, student: dict[str, str], latest_id: str) -> str | None:
        """중국어·영어 통화: 값은 한국어로 바뀌어 있으니, 학생 말 원문(quote)이 실제 발화에 있는지 본다."""
        q = textnorm.compact(quote).lower()
        if not q:
            return None
        if slot in ("admission_year", "curriculum_year") and norm[2:] not in q:
            return None  # "22级"·"2022"처럼 연도 숫자가 원문에 있어야 한다
        order = ([ev] if ev in student else []) + [latest_id] + [tid for tid in reversed(list(student)) if tid not in (ev, latest_id)]
        for tid in order:
            if q in textnorm.compact(student[tid]).lower():
                return tid
        return None


class CleanUnderstanding:
    def __init__(self, intents, offer_reply, option_choice, wants_human, wants_end):
        self.intents: list[str] = intents
        self.slot_values: list[tuple[str, str, str, str | None]] = []  # (slot, 정규화 값, 근거 발화 id, 원문)
        self.unknown_slots: list[tuple[str, str]] = []
        self.offer_reply: str = offer_reply
        self.option_choice: int | None = option_choice
        self.wants_human: bool = wants_human
        self.wants_end: bool = wants_end
        self.dropped: list[dict] = []

    def as_dict(self) -> dict:
        return {
            "intents": self.intents,
            "slot_values": self.slot_values,
            "unknown_slots": self.unknown_slots,
            "offer_reply": self.offer_reply,
            "option_choice": self.option_choice,
            "wants_human": self.wants_human,
            "wants_end": self.wants_end,
            "dropped": self.dropped,
        }
