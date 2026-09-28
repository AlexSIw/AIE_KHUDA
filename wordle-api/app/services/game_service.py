"""Wordle 게임 비즈니스 로직.

1주차 wordle.py에 있던 규칙이 전부 이 클래스로 옮겨 왔다.
달라진 점은 시도 횟수를 클라이언트가 보내지 않고 DB에 저장된 시도 수로
서버가 직접 센다는 것이다.
"""

import hashlib
from datetime import date as date_type

from app.core.config import MAX_ATTEMPTS
from app.dtos.game import (
    AttemptResult,
    DailyStatusDTO,
    DailyWordDTO,
    GuessCommandDTO,
    GuessResultDTO,
    LetterResultDTO,
    NewAttemptDTO,
)
from app.repositories.interfaces import (
    AttemptRepositoryInterface,
    DailyWordRepositoryInterface,
    DuplicateEntityError,
    WordRepositoryInterface,
)
from app.services.exceptions import (
    GameAlreadySolvedError,
    GameNotFinishedError,
    NoAnswerWordError,
    NoAttemptsLeftError,
    UnknownWordError,
)


class GameService:
    def __init__(
        self,
        word_repository: WordRepositoryInterface,
        daily_word_repository: DailyWordRepositoryInterface,
        attempt_repository: AttemptRepositoryInterface,
    ) -> None:
        self._words = word_repository
        self._dailies = daily_word_repository
        self._attempts = attempt_repository

    # ------------------------------------------------------------------
    # 채점
    # ------------------------------------------------------------------

    @staticmethod
    def judge(answer: str, guess: str) -> tuple[LetterResultDTO, ...]:
        """글자별 채점. 1주차 wordle.py의 2-패스 알고리즘을 그대로 옮겼다.

        1패스에서 자리까지 맞은 글자를 먼저 correct로 확정하고, 맞지 않은
        정답 글자만 개수를 세어 둔다. 2패스에서 남은 글자를 그 개수만큼만
        present로 표시한다. 이렇게 해야 정답에 한 번 등장하는 글자를
        추측에서 두 번 쓴 경우 하나만 노란색이 된다.
        """
        if len(answer) != len(guess):
            raise ValueError("정답과 추측의 길이가 다릅니다.")

        results: list[LetterResultDTO | None] = [None] * len(guess)
        remaining: dict[str, int] = {}

        for i, (answer_letter, guess_letter) in enumerate(zip(answer, guess)):
            if answer_letter == guess_letter:
                results[i] = LetterResultDTO(position=i, letter=guess_letter, state="correct")
            else:
                remaining[answer_letter] = remaining.get(answer_letter, 0) + 1

        for i, guess_letter in enumerate(guess):
            if results[i] is not None:
                continue
            if remaining.get(guess_letter, 0) > 0:
                remaining[guess_letter] -= 1
                results[i] = LetterResultDTO(position=i, letter=guess_letter, state="present")
            else:
                results[i] = LetterResultDTO(position=i, letter=guess_letter, state="absent")

        return tuple(r for r in results if r is not None)

    # ------------------------------------------------------------------
    # 오늘의 단어
    # ------------------------------------------------------------------

    def _resolve_daily(self, target: date_type) -> DailyWordDTO:
        """해당 날짜의 DAILY_WORD 행을 가져오고, 없으면 만든다."""
        daily = self._dailies.get_by_date(target)
        if daily is not None:
            return daily

        candidates = self._words.list_answer_candidate_ids()
        if not candidates:
            raise NoAnswerWordError()

        # 날짜를 시드로 삼아 고른다. 같은 날이면 누가 언제 호출하든,
        # 서버를 다시 띄우든 항상 같은 단어가 선택된다.
        digest = hashlib.sha256(target.isoformat().encode("utf-8")).digest()
        chosen = candidates[int.from_bytes(digest, "big") % len(candidates)]

        try:
            return self._dailies.create(target, chosen)
        except DuplicateEntityError:
            # 거의 동시에 들어온 다른 요청이 먼저 만들었다면 그 행을 쓴다.
            existing = self._dailies.get_by_date(target)
            if existing is None:
                raise
            return existing

    # ------------------------------------------------------------------
    # 유스케이스
    # ------------------------------------------------------------------

    def get_today_status(self, user_id: int, today: date_type | None = None) -> DailyStatusDTO:
        target = today or date_type.today()
        daily = self._resolve_daily(target)
        history = tuple(self._attempts.list_by_user_and_daily(user_id, daily.daily_id))

        solved = any(record.result == "WIN" for record in history)
        attempts_used = len(history)
        finished = solved or attempts_used >= MAX_ATTEMPTS

        return DailyStatusDTO(
            date=daily.date,
            word_length=daily.word.length,
            max_attempts=MAX_ATTEMPTS,
            attempts_used=attempts_used,
            remaining_attempts=max(MAX_ATTEMPTS - attempts_used, 0),
            solved=solved,
            finished=finished,
            history=history,
            answer=daily.word.text if finished else None,
        )

    def submit_guess(
        self, command: GuessCommandDTO, today: date_type | None = None
    ) -> GuessResultDTO:
        target = today or date_type.today()
        daily = self._resolve_daily(target)
        answer = daily.word.text

        history = self._attempts.list_by_user_and_daily(command.user_id, daily.daily_id)
        if any(record.result == "WIN" for record in history):
            raise GameAlreadySolvedError(answer)
        if len(history) >= MAX_ATTEMPTS:
            raise NoAttemptsLeftError(answer, MAX_ATTEMPTS)

        guess_text = command.guess.lower()
        guess_word = self._words.get_by_text(guess_text)
        if guess_word is None:
            raise UnknownWordError(guess_text)

        letters = self.judge(answer, guess_text)
        attempt_number = len(history) + 1
        solved = guess_text == answer

        result: AttemptResult
        if solved:
            result = "WIN"
        elif attempt_number >= MAX_ATTEMPTS:
            result = "LOSE"
        else:
            result = "CONTINUE"

        self._attempts.create(
            NewAttemptDTO(
                user_id=command.user_id,
                daily_id=daily.daily_id,
                guess_word_id=guess_word.word_id,
                attempt_number=attempt_number,
                result=result,
                letters=letters,
            )
        )

        return GuessResultDTO(
            guess=guess_text,
            attempt_number=attempt_number,
            letters=letters,
            result=result,
            solved=solved,
            remaining_attempts=MAX_ATTEMPTS - attempt_number,
            # 진행 중에는 정답을 흘리지 않는다.
            answer=answer if result in ("WIN", "LOSE") else None,
        )

    def reveal_answer(self, user_id: int, today: date_type | None = None) -> tuple[date_type, str]:
        """게임이 끝난 뒤에만 정답을 알려준다."""
        status = self.get_today_status(user_id, today)
        if not status.finished or status.answer is None:
            raise GameNotFinishedError()
        return status.date, status.answer
