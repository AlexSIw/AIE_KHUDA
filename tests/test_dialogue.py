"""대화 흐름 — v0.2의 핵심 약속을 확인한다."""
from conftest import SATURDAY, actions, talk


def test_notice_answers_and_self_solves(make_dm):
    dm = make_dm()
    r = talk(dm, "휴학 신청 언제까지 할 수 있어요?")
    assert actions(dm, "answer")
    assert r.expecting["kind"] == "offer"
    r = talk(dm, "아니요, 괜찮아요. 감사합니다")
    assert r.closed and dm.state.outcome == "self_solved"
    assert not dm.cards


def test_judgment_never_answers_and_asks_at_most_three(make_dm):
    dm = make_dm()
    r = talk(dm, "교육과정이 바뀌어서 전공필수 과목이 없어졌는데 어떻게 해야 하나요?")
    assert r.expecting == {"kind": "slot", "slot": "department", "options": []}
    r = talk(dm, "컴퓨터공학과요", "22학번이요", "자료구조요")
    assert not actions(dm, "answer")
    assert len(actions(dm, "ask_slot")) <= 3
    assert r.closed and dm.state.outcome == "connected"
    (card,) = dm.cards.values()
    assert card["to"]["duty_id"] == "d_curriculum_cs" and card["to"]["staff_id"] == "s02"
    got = {c["slot"]: c for c in card["confirmed"]}
    assert got["department"]["value"] == "컴퓨터공학과"
    assert got["department"]["evidence"] == ["s2"]  # 근거 발화 id가 붙는다
    assert "curriculum_year" in {u["slot"] for u in card["unconfirmed"]}


def test_slot_value_without_evidence_is_dropped(make_dm):
    dm = make_dm()
    talk(dm, "교육과정이 바뀌어서 전공필수 과목이 없어졌는데 어떻게 해야 하나요?")
    # 학생이 말하지 않은 학과는 채워지면 안 된다
    talk(dm, "잘 모르겠어요")
    assert dm.state.filled("department") is None
    assert dm.state.slots["department"].status == "unknown"


def test_human_request_asks_what_first_then_hands_off(make_dm):
    dm = make_dm()
    r = talk(dm, "그냥 선생님이랑 직접 통화하고 싶어요")
    assert r.expecting["kind"] == "clarify"
    r = talk(dm, "장학금이 안 들어와서요")
    # 탈출구: 라우팅에 필요한 것 말고는 묻지 않는다
    assert not actions(dm, "ask_slot")
    assert r.closed and dm.cards
    assert next(iter(dm.cards.values()))["to"]["duty_id"] == "d_scholarship"


def test_two_intents_make_two_cards(make_dm):
    dm = make_dm()
    talk(dm, "휴학을 또 할 수 있는지랑, 받던 장학금이 안 들어온 것도 여쭤보고 싶어요")
    r = None
    for _ in range(10):
        kind = dm.state.pending.kind
        if kind == "callback":
            r = talk(dm, "010-1234-5678로 주세요")
        else:
            r = talk(dm, "잘 모르겠어요")
        if r.closed:
            break
    cards = list(dm.cards.values())
    assert [c["to"]["duty_id"] for c in cards] == ["d_academic_status", "d_scholarship"]
    assert cards[0]["mode"] == "connect" and cards[1]["mode"] == "callback"
    assert cards[1]["callback"]["masked"] == "010-****-5678"


def test_after_hours_is_callback(make_dm):
    dm = make_dm(simulate_now=SATURDAY)
    r = talk(dm, "성적이 좀 이상하게 나온 것 같아서요")
    assert r.expecting["kind"] == "callback"
    r = talk(dm, "공일공 일이삼사 오육칠팔이요")
    assert r.closed and dm.state.outcome == "callback"


def test_llm_failure_falls_back_to_safe_handoff(make_dm, llm):
    llm.fail_tasks.add("understand")
    dm = make_dm()
    talk(dm, "교육과정 때문에 문의드려요")
    r = talk(dm, "과목이 없어졌어요")
    assert dm.state.llm_failures >= 2
    assert "정확히 이해하지 못했어요" in " ".join(t.text for t in dm.state.turns if t.speaker == "bot")
    assert not actions(dm, "answer")
    while not r.closed:
        r = talk(dm, "010-1234-5678")
    assert dm.cards


def test_accepting_offer_still_collects_slots(make_dm):
    dm = make_dm()
    talk(dm, "졸업유예 신청하려고 하는데 어떻게 해요?")
    assert dm.state.pending.kind == "offer"
    r = talk(dm, "네, 선생님 연결해 주세요")
    assert r.expecting["kind"] == "slot"  # 바로 넘기지 않고 선생님이 볼 정보를 묻는다


def test_handoff_event_is_emitted(make_dm):
    dm = make_dm()
    talk(dm, "컴공 22학번인데요, 운영체제가 전공필수에서 빠졌는데 대신 들은 과목으로 인정되나요?")
    while dm.state.phase != "closed":
        talk(dm, "잘 모르겠어요")
    kinds = [k for k, _ in dm.events]
    assert "handoff.incoming" in kinds
