"""단어 사전 데이터 검증."""

from app.core.config import WORD_LENGTH
from app.db.seed import ANSWER_WORDS, GUESS_ONLY_WORDS, seed_words

ALL_WORDS = ANSWER_WORDS + GUESS_ONLY_WORDS


def test_every_seed_word_has_the_right_length():
    wrong = [word for word in ALL_WORDS if len(word) != WORD_LENGTH]
    assert wrong == [], f"{WORD_LENGTH}글자가 아닌 단어: {wrong}"


def test_seed_words_are_lowercase_ascii():
    wrong = [word for word in ALL_WORDS if not word.isascii() or not word.islower()]
    assert wrong == []


def test_no_duplicates_within_each_list():
    assert len(set(ANSWER_WORDS)) == len(ANSWER_WORDS)
    assert len(set(GUESS_ONLY_WORDS)) == len(GUESS_ONLY_WORDS)


def test_there_is_at_least_one_answer_candidate():
    assert len(ANSWER_WORDS) > 0


def test_seeding_is_idempotent(session_factory):
    with session_factory() as db:
        # conftest에서 이미 한 번 시딩했으므로 두 번째 호출은 0개를 넣어야 한다.
        assert seed_words(db) == 0
