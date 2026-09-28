"""게임 API 테스트."""

from sqlalchemy import func, select

from app.models.attempt import Attempt
from app.models.result_detail import ResultDetail

WRONG_WORDS = ["slate", "point", "mount", "judge", "fresh", "bring"]


def guess(client, headers, word):
    return client.post("/wordle/guess", json={"guess": word}, headers=headers)


def test_guess_requires_login(client):
    assert client.post("/wordle/guess", json={"guess": "crane"}).status_code == 401


def test_today_requires_login(client):
    assert client.get("/wordle/today").status_code == 401


def test_today_starts_empty(client, auth_headers, today_answer):
    body = client.get("/wordle/today", headers=auth_headers).json()
    assert body["attempts_used"] == 0
    assert body["remaining_attempts"] == 6
    assert body["word_length"] == 5
    assert body["history"] == []
    assert body["solved"] is False
    assert body["finished"] is False
    # 진행 중에는 정답을 숨긴다.
    assert body["answer"] is None


def test_unknown_word_is_rejected(client, auth_headers, today_answer):
    response = guess(client, auth_headers, "zzzzz")
    assert response.status_code == 400
    assert "사전에 없는" in response.json()["detail"]


def test_wrong_length_is_rejected_by_schema(client, auth_headers, today_answer):
    assert guess(client, auth_headers, "abc").status_code == 422


def test_non_alphabetic_guess_is_rejected_by_schema(client, auth_headers, today_answer):
    assert guess(client, auth_headers, "12345").status_code == 422


def test_attempt_number_is_assigned_by_the_server(client, auth_headers, today_answer):
    for expected in (1, 2, 3):
        body = guess(client, auth_headers, WRONG_WORDS[expected - 1]).json()
        assert body["attempt_number"] == expected
        assert body["remaining_attempts"] == 6 - expected


def test_winning_reveals_the_answer(client, auth_headers, today_answer):
    first = guess(client, auth_headers, "slate").json()
    assert first["solved"] is False
    assert first["result"] == "CONTINUE"
    assert first["answer"] is None

    win = guess(client, auth_headers, today_answer).json()
    assert win["solved"] is True
    assert win["result"] == "WIN"
    assert win["answer"] == today_answer
    assert [item["state"] for item in win["results"]] == ["correct"] * 5


def test_cannot_keep_guessing_after_winning(client, auth_headers, today_answer):
    guess(client, auth_headers, today_answer)
    assert guess(client, auth_headers, "slate").status_code == 409


def test_sixth_wrong_guess_loses_and_seventh_is_refused(client, auth_headers, today_answer):
    body = {}
    for index, word in enumerate(WRONG_WORDS, start=1):
        body = guess(client, auth_headers, word).json()
        assert body["attempt_number"] == index

    assert body["result"] == "LOSE"
    assert body["answer"] == today_answer
    assert guess(client, auth_headers, "table").status_code == 403


def test_answer_endpoint_is_blocked_while_playing(client, auth_headers, today_answer):
    assert client.get("/wordle/answer", headers=auth_headers).status_code == 403

    guess(client, auth_headers, today_answer)
    response = client.get("/wordle/answer", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["answer"] == today_answer


def test_history_survives_across_requests(client, auth_headers, today_answer):
    guess(client, auth_headers, "slate")
    guess(client, auth_headers, "point")

    body = client.get("/wordle/today", headers=auth_headers).json()
    assert body["attempts_used"] == 2
    assert [record["guess"] for record in body["history"]] == ["slate", "point"]
    assert len(body["history"][0]["results"]) == 5


def test_attempt_and_result_detail_rows_are_written(
    client, auth_headers, today_answer, session_factory
):
    guess(client, auth_headers, "slate")

    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Attempt)) == 1
        # 글자 수만큼 RESULT_DETAIL 행이 생긴다.
        assert db.scalar(select(func.count()).select_from(ResultDetail)) == 5


def test_daily_word_is_created_automatically_when_missing(client, auth_headers):
    """today_answer 픽스처 없이 호출해도 그날의 단어가 자동으로 정해진다."""
    first = client.get("/wordle/today", headers=auth_headers).json()
    second = client.get("/wordle/today", headers=auth_headers).json()
    # 같은 날이면 항상 같은 판이다.
    assert first["date"] == second["date"]
    assert first["word_length"] == 5
