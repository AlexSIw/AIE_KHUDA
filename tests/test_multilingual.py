"""중국어·영어 통화: 봇은 그 언어로 말하고, 선생님 카드는 한국어로 읽힌다."""
import dataclasses
import shutil
import time

import pytest
import yaml
from conftest import actions, talk

from brain import textnorm as tn
from brain.config import ROOT
from brain.lang import load_texts
from brain.schemas import SlotValueOut, Understanding
from brain.state import CallState, Turn
from brain.understand import Understander


def bot_text(dm) -> str:
    return " ".join(t.text for t in dm.state.turns if t.speaker == "bot")


def test_every_language_file_is_complete(settings, catalog):
    texts = load_texts(settings, catalog)
    assert set(texts) == {"ko", "zh", "en"}


def test_missing_translation_stops_loading(settings, catalog, tmp_path):
    shutil.copytree(ROOT / "data", tmp_path / "data")
    f = tmp_path / "data" / "lang" / "zh.yaml"
    raw = yaml.safe_load(f.read_text(encoding="utf-8"))
    del raw["phrases"]["ask_callback"]
    f.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ValueError, match="ask_callback"):
        load_texts(dataclasses.replace(settings, data_dir=tmp_path / "data"), catalog)


def test_chinese_judgment_call_gives_korean_card(make_dm):
    dm = make_dm(lang="zh")
    r = talk(dm, "我是计算机工程专业22级的，数据结构这门必修课被取消了，可以用别的课代替吗？")
    assert r.expecting["slot"] == "old_course"
    assert "被取消的课程" in r.say  # 질문도 중국어
    r = talk(dm, "数据结构。", "我不知道。")
    assert r.closed and not actions(dm, "answer")
    assert tn.wrong_script_letters(bot_text(dm), "zh") == []  # 봇 말에 한글이 없다
    (card,) = dm.cards.values()
    assert card["lang"] == "zh" and card["to"]["staff_id"] == "s02"
    got = {c["slot"]: c for c in card["confirmed"]}
    assert got["department"]["value"] == "컴퓨터공학과"  # 값은 한국어
    assert got["admission_year"]["value"].startswith("2022")
    assert got["department"]["quote"]  # 학생이 한 말 원문도 같이


def test_english_notice_answer_then_decline(make_dm):
    dm = make_dm(lang="en")
    r = talk(dm, "When is the deadline to apply for a leave of absence?")
    assert actions(dm, "answer") and r.expecting["kind"] == "offer"
    assert "connect you" in r.say
    r = talk(dm, "No, that's all. Thanks.")
    assert r.closed and dm.state.outcome == "self_solved"
    assert tn.wrong_script_letters(bot_text(dm), "en") == []


def test_quote_must_be_in_what_the_student_said(llm, catalog):
    u = Understander(llm, catalog)
    st = CallState(call_id="x", started_at="x", lang="zh")
    st.turns.append(Turn(id="s1", speaker="student", text="我是人工智能专业的，22级。", t=1))
    out = u.clean(
        Understanding(
            slot_values=[
                SlotValueOut(slot="department", value="컴퓨터공학과", evidence_turn="s1", quote="计算机工程"),  # 말하지 않음
                SlotValueOut(slot="admission_year", value="2023", evidence_turn="s1", quote="22级"),  # 연도 불일치
                SlotValueOut(slot="department", value="인공지능학과", evidence_turn="s1", quote="人工智能专业"),
            ]
        ),
        st,
    )
    assert [(s, v) for s, v, _, _ in out.slot_values] == [("department", "인공지능학과")]
    assert len(out.dropped) == 2


def _english_scholarship_call(client) -> dict:
    """영어 통화 하나를 인계까지 진행하고, 선생님께 도착한 카드를 돌려준다."""
    cid = client.post("/api/calls", json={"lang": "en"}).json()["call_id"]
    for text in ("I'd like to speak to a staff member directly.", "It's about my scholarship. It hasn't been paid yet."):
        r = client.post(f"/api/calls/{cid}/turn", json={"text": text}).json()
    assert r["closed"] and r["new_handoffs"]  # 학생은 번역을 기다리지 않고 바로 답을 듣는다
    for _ in range(200):  # 번역은 따로 돌고, 끝나야 선생님께 간다
        items = client.get("/api/handoffs").json()
        if items:
            return items[0]["card"]
        time.sleep(0.01)
    raise AssertionError("카드가 선생님께 오지 않음")


def test_teacher_card_gets_korean_translation(settings, catalog, llm):
    from fastapi.testclient import TestClient

    from server.app import create_app

    with TestClient(create_app(settings, catalog, llm)) as client:
        card = _english_scholarship_call(client)
    assert card["lang"] == "en" and card["to"]["duty_id"] == "d_scholarship"
    assert all(u.get("ko") for u in card["student_utterances"])  # 선생님용 한국어 번역
    assert all(b.get("ko") for b in card["bot_said"])


def test_translation_failure_still_hands_off(settings, catalog, llm):
    from fastapi.testclient import TestClient

    from server.app import create_app

    llm.fail_tasks.add("translate")
    with TestClient(create_app(settings, catalog, llm)) as client:
        card = _english_scholarship_call(client)
    assert card["translation_failed"] and card["to"]["duty_id"] == "d_scholarship"


def test_multilingual_parsing():
    assert tn.extract_phone("我的电话是零一零 八八八八 零零零五") == "01088880005"
    assert tn.extract_phone("oh one oh, nine nine nine nine, zero zero zero five") == "01099990005"
    assert tn.normalize_year("22级") == "2022" and tn.normalize_year("I started in 2021") == "2021"
    assert tn.is_dont_know("我不知道") and tn.is_dont_know("I'm not sure")
    assert tn.HUMAN_RE.search("我想直接跟老师通话") and tn.HUMAN_RE.search("Can I talk to a staff member?")
    assert tn.match_canonical("I'm in Computer Engineering", ["컴퓨터공학과"], {"컴퓨터공학과": ["computer engineering"]}) == "컴퓨터공학과"
    assert tn.wrong_script_letters("转接Kim Minji老师", "zh") == []
    assert tn.wrong_script_letters("I'll connect you 연결", "en") == ["연", "결"]


def test_server_starts_call_in_chosen_language(settings, catalog, llm):
    from fastapi.testclient import TestClient

    from server.app import create_app

    with TestClient(create_app(settings, catalog, llm)) as client:
        assert "How can I help you?" in client.post("/api/calls", json={"lang": "en"}).json()["say"]
        assert "有什么可以帮您" in client.post("/api/calls", json={"lang": "zh"}).json()["say"]
        assert "행정실" in client.post("/api/calls").json()["say"]  # 기본은 한국어
        assert client.post("/api/calls", json={"lang": "fr"}).status_code == 400
