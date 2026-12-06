"""사전 정보 수집 — 빈칸 중 무엇을 물을지 고른다 (v0.2 §④, 차별점 ②).

score(s) = α·라우팅 정보이득(s) + β·P(선생님이 재질문 | s 없음) − γ·ask_cost(s)

정책 4가지를 바꿔 가며 같은 시나리오를 돌리면 "많이 물을수록 좋은 게 아니다"를 수치로 볼 수 있다.
  none          질문 0개
  routing_only  담당이 갈리는 칸만
  scored        점수가 기준 이상인 칸, 최대 MAX_QUESTIONS개
  all_required  for_resolution 칸 전부
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .catalog import Catalog, InquiryType, SlotSpec
from .state import CallState, IntentState

POLICIES = ("none", "routing_only", "scored", "all_required")


@dataclass
class Weights:
    alpha: float = 1.0
    beta: float = 1.0
    gamma: float = 0.25
    threshold: float = 0.3


def _compatible_duties(itype: InquiryType, catalog: Catalog, state: CallState):
    out = []
    for d in catalog.duties_in(itype.route_to_duty):
        ok = True
        for k, allowed in d.conditions.items():
            v = state.filled(k)
            if v is not None and v not in allowed:
                ok = False
        if ok:
            out.append(d)
    return out


def routing_gain(slot: str, itype: InquiryType | None, catalog: Catalog, state: CallState) -> float:
    """이 칸을 알면 담당 후보가 몇 비트 줄어드나 (값이 고르게 나온다고 가정)."""
    if itype is None:
        return 0.0
    cands = _compatible_duties(itype, catalog, state)
    n = len(cands)
    if n <= 1 or not any(slot in d.conditions for d in cands):
        return 0.0
    values = catalog.slots[slot].values or sorted({v for d in cands for v in d.conditions.get(slot, [])})
    if not values:
        return 0.0
    exp = 0.0
    for v in values:
        m = sum(1 for d in cands if slot not in d.conditions or v in d.conditions[slot])
        exp += math.log2(max(m, 1))
    return math.log2(n) - exp / len(values)


def slot_score(spec: SlotSpec, itype: InquiryType, catalog: Catalog, state: CallState, w: Weights) -> float:
    return w.alpha * routing_gain(spec.name, itype, catalog, state) + w.beta * spec.p_reask - w.gamma * catalog.slots[spec.name].ask_cost


def asked_anywhere(state: CallState) -> set[str]:
    return {s for i in state.intents for s in i.asked_slots}


def pick_slot(
    policy: str,
    itype: InquiryType | None,
    intent: IntentState,
    state: CallState,
    catalog: Catalog,
    max_questions: int,
    w: Weights | None = None,
) -> str | None:
    if itype is None or policy == "none":
        return None
    w = w or Weights()
    asked = asked_anywhere(state)
    open_specs = [s for s in itype.slots if s.name not in state.slots and s.name not in asked]
    if not open_specs:
        return None

    routing_only = policy == "routing_only" or itype.answer_class == "sensitive" or state.wants_human
    if routing_only:
        if len(intent.asked_slots) >= max_questions:
            return None
        gains = [(routing_gain(s.name, itype, catalog, state), s.name) for s in open_specs]
        gains = [g for g in gains if g[0] > 0]
        return max(gains)[1] if gains else None

    if policy == "all_required":
        req = [s.name for s in open_specs if s.for_resolution]
        return req[0] if req and len(intent.asked_slots) < 8 else None

    # scored
    if len(intent.asked_slots) >= max_questions:
        return None
    scored = [(slot_score(s, itype, catalog, state, w), -i, s.name) for i, s in enumerate(open_specs)]
    scored = [x for x in scored if x[0] >= w.threshold]
    return max(scored)[2] if scored else None
