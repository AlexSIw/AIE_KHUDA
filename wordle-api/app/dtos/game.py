"""게임 관련 DTO."""

from dataclasses import dataclass
from datetime import date as date_type
from typing import Literal

LetterState = Literal["correct", "present", "absent"]
AttemptResult = Literal["WIN", "LOSE", "CONTINUE"]


@dataclass(frozen=True)
class WordDTO:
    word_id: int
    text: str
    length: int


@dataclass(frozen=True)
class DailyWordDTO:
    daily_id: int
    date: date_type
    word: WordDTO


@dataclass(frozen=True)
class LetterResultDTO:
    """RESULT_DETAIL 한 행에 대응."""

    position: int
    letter: str
    state: LetterState


@dataclass(frozen=True)
class GuessCommandDTO:
    """라우터 → 서비스. 시도 번호는 서버가 정하므로 담지 않는다."""

    user_id: int
    guess: str


@dataclass(frozen=True)
class NewAttemptDTO:
    """서비스 → 레포지토리. ATTEMPT 1행과 RESULT_DETAIL n행을 한 트랜잭션으로 저장한다."""

    user_id: int
    daily_id: int
    guess_word_id: int
    attempt_number: int
    result: AttemptResult
    letters: tuple[LetterResultDTO, ...]


@dataclass(frozen=True)
class AttemptRecordDTO:
    """레포지토리 → 서비스. 저장된 시도 1건."""

    attempt_number: int
    guess: str
    result: AttemptResult
    letters: tuple[LetterResultDTO, ...]


@dataclass(frozen=True)
class GuessResultDTO:
    """서비스 → 라우터. `answer`는 게임이 끝났을 때만 채워진다."""

    guess: str
    attempt_number: int
    letters: tuple[LetterResultDTO, ...]
    result: AttemptResult
    solved: bool
    remaining_attempts: int
    answer: str | None = None


@dataclass(frozen=True)
class DailyStatusDTO:
    """서비스 → 라우터. 오늘 판의 진행 상황."""

    date: date_type
    word_length: int
    max_attempts: int
    attempts_used: int
    remaining_attempts: int
    solved: bool
    finished: bool
    history: tuple[AttemptRecordDTO, ...]
    answer: str | None = None
