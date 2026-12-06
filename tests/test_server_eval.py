"""서버(REST·WebSocket)와 평가 스모크."""
import pytest
from fastapi.testclient import TestClient

from brain.config import ROOT
from brain.dialogue import load_phrases
from eval.metrics import summarize
from eval.run import load_scenarios, run_one
from server.app import create_app


@pytest.fixture
def client(settings, catalog, llm):
    with TestClient(create_app(settings, catalog, llm)) as c:
        yield c


def test_call_to_handoff_card_over_rest_and_ws(client):
    with client.websocket_connect("/ws/teacher?staff_id=s02") as ws:
        r = client.post("/api/calls").json()
        cid = r["call_id"]
        assert "행정실" in r["say"]
        for text in ["컴공 22학번인데요, 자료구조가 전공필수에서 빠졌는데 대체 인정되나요?", "잘 모르겠어요", "잘 모르겠어요", "잘 모르겠어요"]:
            r = client.post(f"/api/calls/{cid}/turn", json={"text": text}).json()
            if r["closed"]:
                break
        assert r["closed"] and r["new_handoffs"]
        event = ws.receive_json()
        assert event["type"] == "handoff.incoming"
        assert event["card"]["to"]["staff_id"] == "s02"

    hid = r["new_handoffs"][0]["id"]
    inbox = client.get("/api/handoffs", params={"staff_id": "s02"}).json()
    assert [h["card"]["id"] for h in inbox] == [hid]
    detail = client.get(f"/api/handoffs/{hid}").json()
    assert detail["transcript"][0]["speaker"] == "bot"
    assert client.post(f"/api/handoffs/{hid}/done", json={"staff_id": "s02", "note": "대체 인정됨", "save_as_knowledge": True}).json()["ok"]
    saved = client.app.state.store._x("SELECT text FROM knowledge_added")
    assert [r["text"] for r in saved] == ["대체 인정됨"]


def test_callback_number_is_masked_until_revealed(client):
    client.post("/api/staff/s04/presence", json={"presence": "부재"})
    cid = client.post("/api/calls").json()["call_id"]
    r = None
    for text in ["지난 학기 장학금이 아직 안 들어왔어요", "잘 모르겠어요", "잘 모르겠어요", "잘 모르겠어요", "010-2222-3333이요"]:
        r = client.post(f"/api/calls/{cid}/turn", json={"text": text}).json()
        if r["closed"]:
            break
    card = r["new_handoffs"][0]
    assert card["mode"] == "callback" and card["callback"]["masked"] == "010-****-3333"
    assert "01022223333" not in str(card)
    assert client.post(f"/api/handoffs/{card['id']}/reveal", json={"staff_id": "s04"}).json()["number"] == "010-2222-3333"


def test_unknown_call_is_404(client):
    assert client.post("/api/calls/nope/turn", json={"text": "안녕하세요"}).status_code == 404


def test_eval_smoke_all_scenarios(settings, catalog, llm):
    scenarios = load_scenarios(ROOT / "data" / "scenarios")
    assert len(scenarios) >= 30
    phrases = load_phrases(settings)
    rows = [run_one(sc, settings, catalog, llm, phrases) for sc in scenarios]
    assert all(r["error"] is None for r in rows), [r["id"] for r in rows if r["error"]]
    s = summarize(rows)
    # fake 백엔드는 파이프라인 확인용이다. 판단형에 답하는 일은 백엔드와 무관하게 0이어야 한다.
    assert s["wrong_answer_count"] == 0
    assert s["outcome_accuracy"] >= 0.9
