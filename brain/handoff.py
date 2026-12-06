"""인계 카드 — 받는 선생님마다 그 업무에 필요한 항목만 (v0.2 §⑥, 차별점 ④).

모든 값에 근거 발화 id가 붙는다. 선생님 화면에서 누르면 그 자막으로 간다.
요약 줄도 LLM이 아니라 템플릿 + 확인된 값으로 만든다 (요약 환각 방지).
"""
from __future__ import annotations

import re
from pathlib import Path

from . import textnorm
from .catalog import Catalog, InquiryType
from .llm import LLMClient, LLMError
from .schemas import Translation, translation_schema
from .state import CallState, IntentState, Routing

_EMPTY = "\x00"


def mmss(sec: float) -> str:
    s = int(max(sec, 0))
    return f"{s // 60:02d}:{s % 60:02d}"


def fill_template(template: str, values: dict[str, str | None]) -> str:
    """'과목({old_course}) (경로: {program} · 학기: {semester})'에서 빈 값이 든 조각을 깔끔하게 뺀다."""
    s = re.sub(r"\{(\w+)\}", lambda m: values.get(m.group(1)) or _EMPTY, template)
    s = re.sub(r"[^()·,]*:\s*" + _EMPTY, "", s)  # '라벨: (빈 값)' 조각
    s = s.replace(_EMPTY, "")
    s = re.sub(r"\(\s*(·\s*)+", "(", s)
    s = re.sub(r"(\s*·)+\s*\)", ")", s)
    s = re.sub(r"\(\s*\)", "", s)
    return re.sub(r"\s{2,}", " ", s).strip()


def render_summary(itype: InquiryType | None, state: CallState, catalog: Catalog, first_text: str) -> str:
    prefix = []
    ay = state.filled("admission_year")
    if ay and len(ay) == 4:
        prefix.append(f"{ay[2:]}학번")
    dept = state.filled("department")
    if dept:
        prefix.append(dept)
    if itype is None:
        body = f"유형 미분류 문의: \"{first_text[:40]}\""
    else:
        names = re.findall(r"\{(\w+)\}", itype.summary)
        values = {n: (catalog.display_value(n, state.filled(n)) if state.filled(n) else None) for n in names}
        body = fill_template(itype.summary, values)
    return ", ".join(prefix + [body]) if prefix else body


def build_card(
    *,
    handoff_id: str,
    state: CallState,
    intent: IntentState,
    catalog: Catalog,
    routing: Routing,
    mode: str,
    created_at: str,
) -> dict:
    itype = catalog.inquiry(intent.id)
    primary = routing.candidates[0]
    duty = catalog.duties[primary.duty_id]
    staff = catalog.staff[primary.staff_id]

    specs = itype.slots if itype else []
    confirmed, unconfirmed = [], []
    for spec in specs:
        sd = catalog.slots[spec.name]
        sv = state.slots.get(spec.name)
        if sv and sv.status == "filled" and sv.value:
            confirmed.append(
                {"slot": spec.name, "label": sd.label, "value": catalog.display_value(spec.name, sv.value), "evidence": sv.evidence, "quote": sv.quote}
            )
        elif spec.for_resolution:
            reason = "학생이 모름" if sv and sv.status == "unknown" else "묻지 않음"
            unconfirmed.append({"slot": spec.name, "label": sd.label, "reason": reason, "p_reask": spec.p_reask, "evidence": sv.evidence if sv else []})
    unconfirmed.sort(key=lambda x: -x["p_reask"])
    if unconfirmed:
        unconfirmed[0]["check_first"] = True

    ev_ids = {e for c in confirmed for e in c["evidence"]} | {e for u in unconfirmed for e in u["evidence"]}
    if intent.source_turn:
        ev_ids.add(intent.source_turn)
    student_utts = [
        {"turn": t.id, "text": t.text, "at": mmss(t.t)} for t in state.turns if t.speaker == "student" and t.id in ev_ids
    ]

    bot_said = []
    for a in state.actions:
        if a.intent == intent.id or (a.intent is None and a.action == "notify"):
            said = a.detail.get("said")
            if said:
                bot_said.append({"turn": a.detail.get("bot_turn", a.turn), "text": said})

    refs = []
    for cid in (itype.references if itype else []):
        ch = catalog.chunks[cid]
        refs.append({"id": ch.id, "title": ch.title, "source": ch.source})

    callback = None
    if mode == "callback":
        cb = state.callback_number
        callback = {"masked": textnorm.mask_phone(cb.value) if cb and cb.value else None, "evidence": cb.evidence if cb else []}

    first_text = state.turn(intent.source_turn).text if intent.source_turn and state.turn(intent.source_turn) else ""
    alternatives = [
        {
            "staff_id": c.staff_id,
            "name": catalog.staff[c.staff_id].name,
            "extension": catalog.staff[c.staff_id].extension,
            "duty_id": c.duty_id,
            "duty_name": catalog.duties[c.duty_id].name,
            "score": c.score,
        }
        for c in routing.candidates[1:]
    ]
    return {
        "id": handoff_id,
        "call_id": state.call_id,
        "lang": state.lang,
        "created_at": created_at,
        "intent": intent.id,
        "intent_name": itype.name if itype else "유형 미분류",
        "answer_class": itype.answer_class if itype else "judgment",
        "mode": mode,
        "to": {"staff_id": staff.id, "name": staff.name, "extension": staff.extension, "duty_id": duty.id, "duty_name": duty.name},
        # 애매하면 다른 후보를 보여 주고, 아니면 같은 업무의 다음 순위 담당자만 보여 준다.
        "alternatives": alternatives if routing.ambiguous else [a for a in alternatives if a["duty_id"] == duty.id],
        "ambiguous": routing.ambiguous,
        "summary": render_summary(itype, state, catalog, first_text),
        "confirmed": confirmed,
        "unconfirmed": [{k: v for k, v in u.items() if k != "p_reask"} for u in unconfirmed],
        "student_utterances": student_utts,
        "bot_said": bot_said,
        "references": refs,
        "callback": callback,
        "routing": {"score": primary.score, "reason": primary.reason, "method": routing.method},
    }


def translate_card(card: dict, llm: LLMClient) -> None:
    """중국어·영어 통화: 학생 말과 봇이 한 말에 한국어 기계 번역(`ko`)을 붙인다. 실패하면 원문만 둔다.

    서버가 학생에게 답한 뒤 따로 부른다 (번역은 수 초 걸려서 학생을 기다리게 하면 안 됨).
    """
    items = card["student_utterances"] + card["bot_said"]
    if not items:
        return
    ids = [str(i) for i in range(len(items))]
    system = (Path(__file__).parent / "prompts" / "translate_system.md").read_text(encoding="utf-8")
    msgs = [
        {"role": "system", "content": system},
        {"role": "user", "content": "\n".join(f"[{i}] {x['text']}" for i, x in zip(ids, items))},
    ]
    try:
        out = llm.chat_json(
            "translate", msgs, "translation", translation_schema(ids), Translation, context={"items": items}
        )
    except LLMError:
        card["translation_failed"] = True
        return
    ko = {t.id: t.ko.strip() for t in out.items}
    for i, x in zip(ids, items):
        if ko.get(i):
            x["ko"] = ko[i]
