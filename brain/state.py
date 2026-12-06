"""통화 상태 — JSON으로 저장·복원할 수 있게 pydantic 모델로 둔다 (DB의 call_state.state)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Phase = Literal["greet", "dialog", "closed"]


class Turn(BaseModel):
    id: str  # 학생 s1, s2 … / 봇 b1, b2 …
    speaker: Literal["student", "bot"]
    text: str
    t: float  # 통화 시작부터 초


class SlotValue(BaseModel):
    value: str | None = None
    status: Literal["filled", "unknown"] = "filled"
    evidence: list[str] = Field(default_factory=list)
    quote: str | None = None  # 중국어·영어 통화에서 학생이 실제로 한 말 (값은 한국어)


class Pending(BaseModel):
    """봇이 직전에 무엇을 물었나 — 다음 학생 발화를 해석할 때 쓴다."""

    kind: Literal["none", "slot", "offer", "choice", "callback", "clarify"] = "none"
    slot: str | None = None
    intent_idx: int | None = None
    options: list[str] = Field(default_factory=list)  # choice: duty id 목록
    option_labels: list[str] = Field(default_factory=list)
    text: str = ""


class RouteCandidate(BaseModel):
    duty_id: str
    staff_id: str
    score: float
    reason: str


class Routing(BaseModel):
    candidates: list[RouteCandidate]
    ambiguous: bool
    method: str  # rule | bm25 | llm_rerank | choice


class IntentState(BaseModel):
    id: str | None  # None = 유형 모름
    source_turn: str | None = None
    # open: 답변·질문 중 / answered: 답하고 "연결해 드릴까요?" 대기 / ready: 정보 수집 끝, 라우팅 대기 / done: 끝
    status: Literal["open", "answered", "ready", "done"] = "open"
    answer_count: int = 0
    answer_failed: bool = False
    handoff_requested: bool = False
    notified: bool = False  # "선생님 확인이 필요해요" 안내를 했나
    announced: bool = False  # 두 번째 문의로 넘어간다고 말했나
    asked_slots: list[str] = Field(default_factory=list)
    disambiguation_asked: bool = False
    chosen_duty: str | None = None
    routing: Routing | None = None
    handoff_id: str | None = None


class Action(BaseModel):
    turn: str | None
    action: str  # greet | clarify | answer | answer_refused | notify | ask_slot | disambiguate | ask_callback | handoff | close | llm_error
    intent: str | None = None
    detail: dict = Field(default_factory=dict)


class CallState(BaseModel):
    call_id: str
    started_at: str
    lang: Literal["ko", "zh", "en"] = "ko"  # 통화 시작 때 고른 언어
    phase: Phase = "greet"
    turns: list[Turn] = Field(default_factory=list)
    intents: list[IntentState] = Field(default_factory=list)
    slots: dict[str, SlotValue] = Field(default_factory=dict)
    pending: Pending = Field(default_factory=Pending)
    wants_human: bool = False
    human_acked: bool = False
    clarify_count: int = 0
    callback_number: SlotValue | None = None
    callback_attempts: int = 0
    actions: list[Action] = Field(default_factory=list)
    llm_failures: int = 0
    outcome: str | None = None  # self_solved | connected | callback | abandoned
    handoff_ids: list[str] = Field(default_factory=list)

    # ---- 편의 -------------------------------------------------------------
    def student_turns(self) -> list[Turn]:
        return [t for t in self.turns if t.speaker == "student"]

    def turn(self, tid: str) -> Turn | None:
        return next((t for t in self.turns if t.id == tid), None)

    def filled(self, name: str) -> str | None:
        sv = self.slots.get(name)
        return sv.value if sv and sv.status == "filled" else None
