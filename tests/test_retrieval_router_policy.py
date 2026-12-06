"""BM25 · 라우터 · 슬롯 정책."""
from brain.retrieval import BM25Index, tokenize
from brain.router import Router
from brain.slot_policy import Weights, pick_slot, routing_gain
from brain.state import CallState, IntentState, SlotValue, Turn


def state_with(text: str, **slots) -> CallState:
    st = CallState(call_id="x", started_at="2026-12-07T10:30:00")
    st.turns.append(Turn(id="s1", speaker="student", text=text, t=1.0))
    for k, v in slots.items():
        st.slots[k] = SlotValue(value=v, evidence=["s1"])
    return st


# ---- BM25 ------------------------------------------------------------------
def test_tokenize_has_words_and_bigrams():
    toks = tokenize("휴학 신청")
    assert "휴학" in toks and "신청" in toks
    assert "휴학신청" not in toks  # 띄어쓴 낱말끼리는 이어 붙이지 않음


def test_bm25_ranks_matching_doc_first():
    idx = BM25Index([("a", "휴학 복학 자퇴 재입학"), ("b", "장학금 지급 일정"), ("c", "증명서 발급")])
    assert idx.search("장학금 언제 들어와요", k=1)[0][0] == "b"
    assert idx.search("휴학하고 싶어요", k=1)[0][0] == "a"
    assert idx.scores("전혀 관계없는 말")["c"] == 0.0


# ---- 라우터 ------------------------------------------------------------------
def test_department_condition_picks_staff(catalog):
    r = Router(catalog)
    st = state_with("자료구조가 없어졌어요", department="컴퓨터공학과")
    routing = r.route(IntentState(id="curriculum.substitution", source_turn="s1"), st)
    assert not routing.ambiguous
    assert routing.candidates[0].duty_id == "d_curriculum_cs"
    assert routing.candidates[0].staff_id == "s02"

    st = state_with("자료구조가 없어졌어요", department="소프트웨어융합학과")
    routing = r.route(IntentState(id="curriculum.substitution", source_turn="s1"), st)
    assert routing.candidates[0].duty_id == "d_curriculum_ai_swc"


def test_missing_department_is_ambiguous(catalog):
    routing = Router(catalog).route(IntentState(id="curriculum.substitution", source_turn="s1"), state_with("과목이 없어졌어요"))
    assert routing.ambiguous
    assert {c.duty_id for c in routing.candidates} >= {"d_curriculum_cs", "d_curriculum_ai_swc"}


def test_unknown_intent_falls_back_to_complaint(catalog):
    routing = Router(catalog).route(IntentState(id=None, source_turn="s1"), state_with("기숙사 신청은 어디서 해요?"))
    assert routing.candidates[0].duty_id == "d_complaint"
    assert "fallback" in routing.method


def test_chosen_duty_wins(catalog):
    intent = IntentState(id="curriculum.substitution", source_turn="s1", chosen_duty="d_curriculum_ai_swc")
    routing = Router(catalog).route(intent, state_with("과목이 없어졌어요"))
    assert routing.method == "choice" and routing.candidates[0].duty_id == "d_curriculum_ai_swc"


def test_overlapping_duty_lists_both_staff(catalog):
    routing = Router(catalog).route(IntentState(id="grade.appeal", source_turn="s1"), state_with("성적이 이상해요"))
    staff = [c.staff_id for c in routing.candidates if c.duty_id == "d_grades"]
    assert staff[:2] == ["s05", "s06"]


# ---- 슬롯 정책 ----------------------------------------------------------------
def test_routing_gain_only_for_condition_slots(catalog):
    it = catalog.inquiry("curriculum.substitution")
    st = state_with("과목이 없어졌어요")
    assert routing_gain("department", it, catalog, st) > 0.5
    assert routing_gain("old_course", it, catalog, st) == 0.0
    st.slots["department"] = SlotValue(value="컴퓨터공학과")
    assert routing_gain("department", it, catalog, st) == 0.0  # 이미 정해짐


def test_scored_asks_department_first_then_stops_at_cap(catalog):
    it = catalog.inquiry("curriculum.substitution")
    st = state_with("과목이 없어졌어요")
    intent = IntentState(id=it.id, source_turn="s1")
    assert pick_slot("scored", it, intent, st, catalog, 3) == "department"
    intent.asked_slots = ["a", "b", "c"]
    assert pick_slot("scored", it, intent, st, catalog, 3) is None


def test_policies_differ(catalog):
    it = catalog.inquiry("curriculum.substitution")
    st = state_with("과목이 없어졌어요", department="컴퓨터공학과")
    intent = IntentState(id=it.id, source_turn="s1")
    assert pick_slot("none", it, intent, st, catalog, 3) is None
    assert pick_slot("routing_only", it, intent, st, catalog, 3) is None  # 담당이 이미 정해짐
    assert pick_slot("all_required", it, intent, st, catalog, 3) is not None
    # 문턱을 아주 높이면 scored도 아무것도 안 묻는다
    assert pick_slot("scored", it, intent, st, catalog, 3, Weights(threshold=99)) is None


def test_sensitive_only_asks_for_routing(catalog):
    it = catalog.inquiry("grade.appeal")
    st = state_with("성적이 이상해요")
    assert pick_slot("scored", it, IntentState(id=it.id, source_turn="s1"), st, catalog, 3) is None
