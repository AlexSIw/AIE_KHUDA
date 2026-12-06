"""대화 관리자 — 상태 머신 + LLM 판단 (v0.2 §③).

한 턴:
  1. 학생 발화 기록 → 전화번호·"선생님 연결" 같은 확실한 단서는 정규식으로 먼저 잡는다.
  2. LLM 이해 단계(JSON) → 코드가 검증해 상태에 합친다.
  3. 직전 질문(예/아니오, 선택지, 연락처)에 대한 답을 처리한다.
  4. 다음 행동을 고른다:
       유형별 답변 허용 범위(answer_class)는 LLM이 아니라 inquiry_types.yaml이 정한다.
       notice/procedure → 근거 문서로 답 (실패하면 판단형 취급)
       judgment/sensitive → 안내 1회 → 빈칸 질문(slot_policy) → 라우팅 → 인계
  5. 판단형 문의에서 봇이 하는 말은 전부 data/phrases.yaml의 고정 문장이다.

전화와 무관하다: 웹 채팅, 평가 시뮬레이터, 나중의 음성 파이프라인이 모두 handle(text)만 부른다.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Callable

from . import textnorm
from .answer import Answerer
from .catalog import Catalog
from .config import Settings
from .handoff import build_card, translate_card
from .lang import LangText, load_texts
from .llm import LLMClient, LLMError, Meter
from .router import Router
from .slot_policy import pick_slot
from .state import Action, CallState, IntentState, Pending, SlotValue, Turn
from .textnorm import END_RE, HUMAN_RE, NO_RE, YES_RE
from .understand import CleanUnderstanding, Understander

MAX_INTENTS = 3


@dataclass
class BotReply:
    call_id: str
    say: str
    closed: bool
    expecting: dict
    new_handoffs: list[dict] = field(default_factory=list)
    debug: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "call_id": self.call_id,
            "say": self.say,
            "closed": self.closed,
            "expecting": self.expecting,
            "new_handoffs": self.new_handoffs,
            "debug": self.debug,
        }


EventSink = Callable[[str, dict], None]


class DialogueManager:
    def __init__(
        self,
        settings: Settings,
        catalog: Catalog,
        llm: LLMClient,
        *,
        texts: dict[str, LangText] | None = None,
        lang: str = "ko",
        call_id: str | None = None,
        on_event: EventSink | None = None,
        clock: Callable[[], float] | None = None,
        state: CallState | None = None,
    ):
        self.settings = settings
        self.catalog = catalog
        self.llm = llm
        self.texts = texts or load_texts(settings, catalog)
        self.on_event = on_event or (lambda kind, payload: None)
        t0 = time.monotonic()
        self.clock = clock or (lambda: time.monotonic() - t0)
        self.state = state or CallState(
            call_id=call_id or uuid.uuid4().hex[:10], started_at=settings.now().isoformat(timespec="seconds"), lang=lang
        )
        self.understander = Understander(llm, catalog)
        self.router = Router(catalog, llm, settings.router_llm_rerank)
        self.answerer = Answerer(llm, catalog)
        self.meter = Meter()
        self.cards: dict[str, dict] = {}
        self._no_help = False
        self._last_understanding: dict | None = None

    @property
    def t(self) -> LangText:
        """이 통화 언어의 문장."""
        return self.texts[self.state.lang]

    @property
    def phrases(self) -> dict[str, str]:
        return self.t.phrases

    def _staff_name(self, staff_id: str) -> str:
        s = self.catalog.staff[staff_id]
        return s.name if self.state.lang == "ko" else (s.name_en or s.name)

    # ---- 공개 API ---------------------------------------------------------
    def start(self) -> BotReply:
        say = self.phrases["greet"]
        bid = self._add_turn("bot", say)
        self._act(bid, "greet", None, said=None)
        self.state.phase = "dialog"
        return self._reply(say, [])

    def handle(self, text: str) -> BotReply:
        if self.state.phase == "closed":
            return self._reply("", [])
        if self.state.phase == "greet":
            self.start()
        st = self.state
        sid = self._add_turn("student", text.strip())
        n_cards_before = len(st.handoff_ids)

        phone = textnorm.extract_phone(text)
        if phone:
            st.callback_number = SlotValue(value=phone, status="filled", evidence=[sid])
        # "선생님 연결해 주세요"가 봇의 "연결해 드릴까요?"에 대한 대답이면 예/아니오 답으로 처리하고,
        # 그 밖에서 나오면 탈출구(최소 질문 후 인계)로 처리한다.
        answering_offer = st.pending.kind == "offer"
        human_cue = bool(HUMAN_RE.search(text))
        if human_cue and not answering_offer:
            st.wants_human = True

        u: CleanUnderstanding | None = None
        try:
            u = self.understander.run(st, self.meter)
            self._last_understanding = u.as_dict()
        except LLMError as e:
            self._llm_failed(e, sid, "understand")
            self._last_understanding = {"error": str(e)}
        if u:
            if u.wants_human and not answering_offer:
                st.wants_human = True
            self._merge(u, sid)

        pending, st.pending = st.pending, Pending()
        early = self._resolve_pending(pending, u, sid, text)
        if early is not None:
            return self._finish(early, n_cards_before)

        open_left = any(i.status in ("open", "ready") for i in st.intents)
        if END_RE.search(text) or (u and u.wants_end and not open_left and pending.kind not in ("slot", "callback")):
            parts = [self.phrases["close_no_help"]]
            self._close(sid)
            return self._finish(parts, n_cards_before)

        if st.llm_failures >= 2 and not any(i.status == "done" for i in st.intents):
            # 이해 단계가 연속으로 깨지면 더 묻지 않고 지금 아는 것으로 인계한다.
            st.wants_human = True
            if not st.intents:
                st.intents.append(IntentState(id=None, source_turn=st.student_turns()[0].id, handoff_requested=True))
            if not st.human_acked:
                st.human_acked = True
                self._act(sid, "notify", None, said=self.phrases["fallback_handoff"])
                return self._finish([self.phrases["fallback_handoff"]] + self._advance(sid), n_cards_before)

        return self._finish(self._advance(sid), n_cards_before)

    def end(self, reason: str = "hangup") -> None:
        if self.state.phase != "closed":
            self._act(None, "close", None, reason=reason)
            self._close(None)

    # ---- 상태 합치기 ------------------------------------------------------
    def _merge(self, u: CleanUnderstanding, sid: str) -> None:
        st = self.state
        for iid in u.intents:
            if any(i.id == iid for i in st.intents):
                continue
            unknown_open = next((i for i in st.intents if i.id is None and i.status == "open"), None)
            if unknown_open:
                unknown_open.id = iid
                unknown_open.handoff_requested = st.wants_human
                continue
            if len(st.intents) < MAX_INTENTS:
                st.intents.append(IntentState(id=iid, source_turn=sid))
        for slot, val, ev, quote in u.slot_values:
            cur = st.slots.get(slot)
            if cur and cur.status == "filled" and cur.value == val:
                if ev not in cur.evidence:
                    cur.evidence.append(ev)
            else:
                st.slots[slot] = SlotValue(value=val, status="filled", evidence=[ev], quote=quote)
        for slot, ev in u.unknown_slots:
            if st.filled(slot) is None:
                st.slots[slot] = SlotValue(value=None, status="unknown", evidence=[ev])

    def _resolve_pending(self, p: Pending, u: CleanUnderstanding | None, sid: str, text: str) -> list[str] | None:
        """직전 질문에 대한 답 처리. 바로 응답해야 하면 말할 문장 목록을, 아니면 None."""
        st = self.state
        if p.kind == "slot" and p.slot:
            if st.filled(p.slot) is None and p.slot not in st.slots and textnorm.is_dont_know(text):
                st.slots[p.slot] = SlotValue(value=None, status="unknown", evidence=[sid])
        elif p.kind == "offer" and p.intent_idx is not None:
            intent = st.intents[p.intent_idx]
            reply = u.offer_reply if u else "none"
            if reply == "none":
                reply = "yes" if (YES_RE.search(text) or HUMAN_RE.search(text) or (u and u.wants_human)) else "no" if NO_RE.search(text) else "none"
            others_open = [i for i in st.intents if i.status == "open" and i is not intent]
            if st.wants_human or reply == "yes":
                intent.status, intent.handoff_requested = "open", True
            elif reply == "no":
                intent.status = "done"
                self._no_help = True
            elif others_open:
                intent.status = "done"
            elif u and intent.id in u.intents and intent.answer_count < 2:
                intent.status = "open"  # 같은 주제 추가 질문 → 한 번 더 답해 본다
            else:
                intent.status, intent.handoff_requested = "open", True
        elif p.kind == "choice" and p.intent_idx is not None:
            intent = st.intents[p.intent_idx]
            idx = u.option_choice if u else None
            if idx is None:
                idx = textnorm.best_option(text, p.option_labels)
            if idx is not None and 0 <= idx < len(p.options):
                intent.chosen_duty = p.options[idx]
                intent.routing = None
        elif p.kind == "callback":
            if not st.callback_number and st.callback_attempts == 1:
                st.callback_attempts = 2
                say = self.phrases["callback_retry"]
                st.pending = Pending(kind="callback", text=say)
                self._act(sid, "ask_callback", None, retry=True)
                return [say]
        return None

    # ---- 다음 행동 --------------------------------------------------------
    def _advance(self, sid: str) -> list[str]:
        st, c, ph = self.state, self.catalog, self.phrases
        out: list[str] = []
        for _ in range(12):
            idx = next((k for k, i in enumerate(st.intents) if i.status == "open"), None)
            if idx is None and not st.intents:
                if st.clarify_count >= 1:
                    first = st.student_turns()[0].id
                    st.intents.append(IntentState(id=None, source_turn=first, handoff_requested=True, notified=st.human_acked))
                    continue
                st.clarify_count += 1
                if st.wants_human and not st.human_acked:
                    st.human_acked = True
                    out.append(ph["human_ack"])
                    self._act(sid, "notify", None, said=ph["human_ack"])
                out.append(ph["clarify"])
                st.pending = Pending(kind="clarify", text=ph["clarify"])
                self._act(sid, "clarify", None)
                return out

            if idx is not None:
                intent = st.intents[idx]
                itype = c.inquiry(intent.id)
                cls = itype.answer_class if itype else "judgment"
                if idx > 0 and not intent.announced and itype:
                    intent.announced = True
                    out.append(ph["next_intent"].format(intent_name=self.t.inquiry_name[itype.id]))

                # A. 답해도 되는 문의면 근거 문서로 답한다
                if (
                    cls in ("notice", "procedure")
                    and not (intent.handoff_requested or st.wants_human or intent.answer_failed)
                    and intent.answer_count < 2
                ):
                    said = self._try_answer(intent, itype, idx, sid)
                    if said:
                        return out + said

                # B. "선생님 확인이 필요해요" 안내 (문의마다 한 번)
                if not intent.notified:
                    intent.notified = True
                    msg = None
                    if st.wants_human and not st.human_acked:
                        st.human_acked = True
                        msg = ph["human_ack"]
                    elif intent.handoff_requested and cls in ("notice", "procedure") and not intent.answer_failed:
                        msg = ph["human_ack"]
                    elif cls == "sensitive":
                        msg = ph["sensitive_notice"]
                    elif itype:
                        msg = ph["judgment_notice"].format(intent_name=self.t.inquiry_name[itype.id])
                    if msg:
                        out.append(msg)
                        self._act(sid, "notify", intent.id, said=msg)

                # C. 빈칸 질문
                slot = pick_slot(self.settings.slot_policy, itype, intent, st, c, self.settings.max_questions)
                if slot:
                    q = self.t.slot_question[slot]
                    intent.asked_slots.append(slot)
                    st.pending = Pending(kind="slot", slot=slot, intent_idx=idx, text=q)
                    self._act(sid, "ask_slot", intent.id, slot=slot)
                    out.append(q)
                    return out
                intent.status = "ready"  # type: ignore[assignment]
                continue

            # D. 모을 건 다 모았다 → 라우팅 → 인계
            ready = [(k, i) for k, i in enumerate(st.intents) if i.status == "ready"]
            if ready:
                for k, intent in ready:
                    if intent.routing is None:
                        intent.routing = self.router.route(intent, st, self.meter)
                        self._act(sid, "route", intent.id, method=intent.routing.method, ambiguous=intent.routing.ambiguous,
                                  top=[x.model_dump() for x in intent.routing.candidates])
                    r = intent.routing
                    duty_ids = list(dict.fromkeys(x.duty_id for x in r.candidates))
                    if r.ambiguous and not intent.disambiguation_asked and len(duty_ids) >= 2:
                        intent.disambiguation_asked = True
                        d1, d2 = c.duties[duty_ids[0]], c.duties[duty_ids[1]]
                        split = [k2 for k2 in {**d1.conditions, **d2.conditions} if k2 not in st.slots]
                        if d1.category == d2.category and split:
                            # 담당이 학과 같은 조건으로 갈리면, 업무 이름을 읽어 주기보다 그 칸을 다시 묻는다.
                            slot = split[0]
                            q = ph["disambiguate_slot"].format(label=self.t.slot_label[slot], question=self.t.slot_question[slot])
                            intent.routing = None  # 답을 받으면 다시 라우팅
                            st.pending = Pending(kind="slot", slot=slot, intent_idx=k, text=q)
                            self._act(sid, "disambiguate", intent.id, slot=slot)
                        else:
                            labels = [self.t.duty_name[d1.id], self.t.duty_name[d2.id]]
                            q = ph["disambiguate"].format(option_a=labels[0], option_b=labels[1])
                            st.pending = Pending(kind="choice", intent_idx=k, options=duty_ids[:2], option_labels=labels, text=q)
                            self._act(sid, "disambiguate", intent.id, options=duty_ids[:2])
                        out.append(q)
                        return out
                modes = self._decide_modes(ready)
                if "callback" in modes.values() and not st.callback_number and st.callback_attempts == 0:
                    st.callback_attempts = 1
                    out.append(ph["ask_callback"])
                    st.pending = Pending(kind="callback", text=ph["ask_callback"])
                    self._act(sid, "ask_callback", None)
                    return out
                for k, intent in ready:
                    out.append(self._handoff(intent, modes[k], sid))
                    intent.status = "done"
                continue

            # E. 끝
            out.append(ph["close_no_help"] if self._no_help and not st.handoff_ids else ph["close"])
            self._close(sid)
            return out
        out.append(ph["fallback_handoff"])
        self._close(sid)
        return out

    def _try_answer(self, intent: IntentState, itype, idx: int, sid: str) -> list[str] | None:
        try:
            draft, refusal = self.answerer.answer(itype, intent, self.state, self.meter)
        except LLMError as e:
            self._llm_failed(e, sid, "answer")
            draft, refusal = None, f"LLM 오류: {e}"
        if draft is not None and not refusal:
            offer = self.phrases["offer_after_notice" if itype.answer_class == "notice" else "offer_after_procedure"]
            intent.answer_count += 1
            intent.status = "answered"
            self.state.pending = Pending(kind="offer", intent_idx=idx, text=offer)
            self._act(sid, "answer", intent.id, said=draft.say.strip(), docs=draft.used)
            return [draft.say.strip(), offer]
        intent.answer_failed = True
        self._act(sid, "answer_refused", intent.id, reason=refusal)
        return None

    def _decide_modes(self, ready: list[tuple[int, IntentState]]) -> dict[int, str]:
        """첫 문의만 즉시 연결 가능(담당 재실 + 업무시간), 나머지는 콜백. 연결은 모의(전화 미연동)."""
        st, c = self.state, self.catalog
        already_connected = any(self.cards[h]["mode"] == "connect" for h in st.handoff_ids if h in self.cards)
        in_hours = self.settings.in_business_hours()
        modes = {}
        for n, (k, intent) in enumerate(ready):
            r = intent.routing
            staff = c.staff[r.candidates[0].staff_id]
            can_connect = n == 0 and not already_connected and not r.ambiguous and in_hours and staff.presence == "재실"
            modes[k] = "connect" if can_connect else "callback"
        return modes

    def _handoff(self, intent: IntentState, mode: str, sid: str) -> str:
        st, c, ph = self.state, self.catalog, self.phrases
        hid = f"h_{st.call_id}_{len(st.handoff_ids) + 1}"
        r = intent.routing
        top = r.candidates[0]
        duty_name, staff_name = self.t.duty_name[top.duty_id], self._staff_name(top.staff_id)
        if mode == "connect":
            say = ph["handoff_connect"].format(duty_name=duty_name, staff_name=staff_name)
        elif r.ambiguous and len(r.candidates) > 1:
            say = ph["handoff_callback_two"].format(
                duty_name=duty_name, staff_a=staff_name, staff_b=self._staff_name(r.candidates[1].staff_id)
            )
        else:
            say = ph["handoff_callback"].format(duty_name=duty_name, staff_name=staff_name)
        self._act(sid, "handoff", intent.id, said=say, handoff_id=hid, mode=mode)
        card = build_card(
            handoff_id=hid,
            state=st,
            intent=intent,
            catalog=c,
            routing=r,
            mode=mode,
            created_at=self.settings.now().isoformat(timespec="seconds"),
        )
        if st.lang != "ko":
            translate_card(card, self.llm, self.meter)  # 선생님은 한국어로 읽는다
        self.cards[hid] = card
        st.handoff_ids.append(hid)
        intent.handoff_id = hid
        full = st.callback_number.value if (mode == "callback" and st.callback_number) else None
        self.on_event("handoff.incoming", {"card": card, "callback_full": full})
        return say

    # ---- 보조 -------------------------------------------------------------
    def _close(self, sid: str | None) -> None:
        st = self.state
        if st.phase == "closed":
            return
        st.phase = "closed"
        st.pending = Pending()
        modes = [self.cards[h]["mode"] for h in st.handoff_ids if h in self.cards]
        if "connect" in modes:
            st.outcome = "connected"
        elif modes:
            st.outcome = "callback"
        elif any(a.action == "answer" for a in st.actions):
            st.outcome = "self_solved"
        else:
            st.outcome = "abandoned"
        if sid is not None:
            self._act(sid, "close", None, outcome=st.outcome)

    def _llm_failed(self, e: Exception, sid: str, task: str) -> None:
        self.state.llm_failures += 1
        self._act(sid, "llm_error", None, task=task, error=str(e)[:200])

    def _add_turn(self, speaker: str, text: str) -> str:
        st = self.state
        n = sum(1 for t in st.turns if t.speaker == speaker) + 1
        tid = f"{'s' if speaker == 'student' else 'b'}{n}"
        st.turns.append(Turn(id=tid, speaker=speaker, text=text, t=round(self.clock(), 2)))
        return tid

    def _next_bot_id(self) -> str:
        return f"b{sum(1 for t in self.state.turns if t.speaker == 'bot') + 1}"

    def _act(self, turn: str | None, action: str, intent: str | None, said: str | None = None, **detail) -> None:
        if said:
            detail["said"] = said
            detail["bot_turn"] = self._next_bot_id()  # 이번 턴 끝에 기록될 봇 발화 id
        self.state.actions.append(Action(turn=turn, action=action, intent=intent, detail=detail))

    def _finish(self, parts: list[str], n_cards_before: int) -> BotReply:
        say = " ".join(p for p in parts if p)
        if say:
            self._add_turn("bot", say)
        new_cards = [self.cards[h] for h in self.state.handoff_ids[n_cards_before:]]
        return self._reply(say, new_cards)

    def _reply(self, say: str, new_cards: list[dict]) -> BotReply:
        st = self.state
        p = st.pending
        return BotReply(
            call_id=st.call_id,
            say=say,
            closed=st.phase == "closed",
            expecting={"kind": p.kind, "slot": p.slot, "options": p.option_labels},
            new_handoffs=new_cards,
            debug=self.debug_view(),
        )

    def debug_view(self) -> dict:
        st, c = self.state, self.catalog
        return {
            "phase": st.phase,
            "outcome": st.outcome,
            "intents": [
                {
                    "id": i.id,
                    "name": c.inquiry(i.id).name if c.inquiry(i.id) else "유형 미분류",
                    "answer_class": c.inquiry(i.id).answer_class if c.inquiry(i.id) else "judgment",
                    "status": i.status,
                    "asked_slots": i.asked_slots,
                    "routing": i.routing.model_dump() if i.routing else None,
                    "handoff_id": i.handoff_id,
                }
                for i in st.intents
            ],
            "slots": {
                k: {"label": c.slots[k].label, "value": v.value, "status": v.status, "evidence": v.evidence}
                for k, v in st.slots.items()
            },
            "callback": textnorm.mask_phone(st.callback_number.value) if st.callback_number else None,
            "understanding": self._last_understanding,
            "llm_calls": [
                {"task": r.task, "ms": round(r.latency_ms), "ok": r.ok, "attempts": r.attempts, "error": r.error}
                for r in self.meter.records[-6:]
            ],
            "actions": [a.model_dump() for a in st.actions[-8:]],
        }
