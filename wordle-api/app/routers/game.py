"""게임 라우터."""

from collections.abc import Iterable

from fastapi import APIRouter, HTTPException, status

from app.dependencies import CurrentUser, GameServiceDep
from app.dtos.game import AttemptRecordDTO, GuessCommandDTO, LetterResultDTO
from app.schemas.game import (
    AnswerResponse,
    AttemptResponse,
    DailyStatusResponse,
    GuessRequest,
    GuessResponse,
    LetterResultResponse,
)
from app.services.exceptions import (
    GameAlreadySolvedError,
    GameNotFinishedError,
    NoAnswerWordError,
    NoAttemptsLeftError,
    UnknownWordError,
)

router = APIRouter(prefix="/wordle", tags=["wordle"])


def _to_letters(letters: Iterable[LetterResultDTO]) -> list[LetterResultResponse]:
    return [
        LetterResultResponse(position=item.position, letter=item.letter, state=item.state)
        for item in letters
    ]


def _to_attempt(record: AttemptRecordDTO) -> AttemptResponse:
    return AttemptResponse(
        attempt_number=record.attempt_number,
        guess=record.guess,
        result=record.result,
        results=_to_letters(record.letters),
    )


@router.get(
    "/today",
    response_model=DailyStatusResponse,
    summary="오늘의 게임 상태",
    description="오늘 날짜 기준 남은 기회와 지금까지의 시도 기록을 돌려준다.",
)
def today(user: CurrentUser, service: GameServiceDep) -> DailyStatusResponse:
    try:
        state = service.get_today_status(user.user_id)
    except NoAnswerWordError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc

    return DailyStatusResponse(
        date=state.date,
        word_length=state.word_length,
        max_attempts=state.max_attempts,
        attempts_used=state.attempts_used,
        remaining_attempts=state.remaining_attempts,
        solved=state.solved,
        finished=state.finished,
        history=[_to_attempt(record) for record in state.history],
        answer=state.answer,
    )


@router.post("/guess", response_model=GuessResponse, summary="단어 추측")
def guess(body: GuessRequest, user: CurrentUser, service: GameServiceDep) -> GuessResponse:
    try:
        result = service.submit_guess(
            GuessCommandDTO(user_id=user.user_id, guess=body.guess)
        )
    except UnknownWordError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except GameAlreadySolvedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except NoAttemptsLeftError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except NoAnswerWordError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc

    return GuessResponse(
        guess=result.guess,
        attempt_number=result.attempt_number,
        results=_to_letters(result.letters),
        result=result.result,
        solved=result.solved,
        remaining_attempts=result.remaining_attempts,
        answer=result.answer,
    )


@router.get(
    "/answer",
    response_model=AnswerResponse,
    summary="정답 확인",
    description="게임이 끝난 뒤에만 정답을 알려준다. 진행 중이면 403.",
)
def answer(user: CurrentUser, service: GameServiceDep) -> AnswerResponse:
    try:
        day, word = service.reveal_answer(user.user_id)
    except GameNotFinishedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except NoAnswerWordError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    return AnswerResponse(date=day, answer=word)
