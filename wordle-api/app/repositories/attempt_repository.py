"""ATTEMPT / RESULT_DETAIL 레포지토리의 SQLAlchemy 구현."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.dtos.game import AttemptRecordDTO, LetterResultDTO, NewAttemptDTO
from app.models.attempt import Attempt
from app.models.result_detail import ResultDetail
from app.repositories.interfaces import AttemptRepositoryInterface


class SqlAlchemyAttemptRepository(AttemptRepositoryInterface):
    def __init__(self, db: Session) -> None:
        self._db = db

    @staticmethod
    def _to_dto(entity: Attempt) -> AttemptRecordDTO:
        return AttemptRecordDTO(
            attempt_number=entity.attempt_number,
            guess=entity.guess_word.text,
            result=entity.result,
            letters=tuple(
                LetterResultDTO(position=d.position, letter=d.letter, state=d.state)
                for d in entity.details
            ),
        )

    def list_by_user_and_daily(self, user_id: int, daily_id: int) -> list[AttemptRecordDTO]:
        stmt = (
            select(Attempt)
            .where(Attempt.user_id == user_id, Attempt.daily_id == daily_id)
            .order_by(Attempt.attempt_number)
        )
        return [self._to_dto(e) for e in self._db.scalars(stmt).unique().all()]

    def create(self, data: NewAttemptDTO) -> AttemptRecordDTO:
        entity = Attempt(
            user_id=data.user_id,
            daily_id=data.daily_id,
            guess_word_id=data.guess_word_id,
            attempt_number=data.attempt_number,
            result=data.result,
            details=[
                ResultDetail(position=letter.position, letter=letter.letter, state=letter.state)
                for letter in data.letters
            ],
        )
        self._db.add(entity)
        # ATTEMPT 1행 + RESULT_DETAIL n행이 하나의 커밋으로 묶인다.
        # 강의 2 §1.3.1의 원자성 — 채점 결과만 절반 남는 상태가 생기지 않는다.
        self._db.commit()
        self._db.refresh(entity)
        return self._to_dto(entity)
