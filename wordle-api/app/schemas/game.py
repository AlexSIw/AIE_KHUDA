"""게임 API 스키마."""

from datetime import date as date_type

from pydantic import BaseModel, Field

from app.core.config import WORD_LENGTH
from app.dtos.game import AttemptResult, LetterState


class GuessRequest(BaseModel):
    guess: str = Field(
        min_length=WORD_LENGTH,
        max_length=WORD_LENGTH,
        pattern="^[A-Za-z]+$",
        description=f"{WORD_LENGTH}글자 영단어. 사전에 등록된 단어만 허용된다.",
    )


class LetterResultResponse(BaseModel):
    position: int
    letter: str
    state: LetterState


class AttemptResponse(BaseModel):
    attempt_number: int
    guess: str
    result: AttemptResult
    results: list[LetterResultResponse]


class GuessResponse(BaseModel):
    guess: str
    attempt_number: int
    results: list[LetterResultResponse]
    result: AttemptResult
    solved: bool
    remaining_attempts: int
    answer: str | None = Field(default=None, description="게임이 끝났을 때만 채워진다.")


class DailyStatusResponse(BaseModel):
    date: date_type
    word_length: int
    max_attempts: int
    attempts_used: int
    remaining_attempts: int
    solved: bool
    finished: bool
    history: list[AttemptResponse]
    answer: str | None = None


class AnswerResponse(BaseModel):
    date: date_type
    answer: str
