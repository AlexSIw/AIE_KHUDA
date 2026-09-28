"""채점 로직 단위 테스트.

DB도 HTTP도 필요 없다. 비즈니스 로직이 서비스 계층에 분리되어 있어서
이렇게 순수 함수처럼 테스트할 수 있다.
"""

import pytest

from app.services.game_service import GameService


def states(answer: str, guess: str) -> list[str]:
    return [result.state for result in GameService.judge(answer, guess)]


def test_exact_match_is_all_correct():
    assert states("crane", "crane") == ["correct"] * 5


def test_no_shared_letter_is_all_absent():
    assert states("crane", "moist") == ["absent"] * 5


def test_letters_in_wrong_position_are_present():
    # acorn의 a, c, r, n은 crane에 있지만 자리가 다르다. o는 없다.
    assert states("crane", "acorn") == [
        "present",
        "present",
        "absent",
        "present",
        "present",
    ]


def test_duplicate_guess_letter_is_only_credited_once():
    """정답에 e가 하나뿐일 때, 추측의 e 세 개가 모두 노란색이 되면 안 된다.

    마지막 e가 자리까지 맞아 correct로 소비되므로 앞의 e 두 개는 absent다.
    """
    assert states("crane", "eerie") == [
        "absent",
        "absent",
        "present",
        "absent",
        "correct",
    ]


def test_position_and_letter_are_reported():
    results = GameService.judge("crane", "acorn")
    assert [item.position for item in results] == [0, 1, 2, 3, 4]
    assert [item.letter for item in results] == list("acorn")


def test_length_mismatch_raises():
    with pytest.raises(ValueError):
        GameService.judge("crane", "abc")
