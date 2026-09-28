"""DAILY_WORD 레포지토리의 SQLAlchemy 구현."""

from datetime import date as date_type

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.dtos.game import DailyWordDTO, WordDTO
from app.models.daily_word import DailyWord
from app.repositories.interfaces import DailyWordRepositoryInterface, DuplicateEntityError


class SqlAlchemyDailyWordRepository(DailyWordRepositoryInterface):
    def __init__(self, db: Session) -> None:
        self._db = db

    @staticmethod
    def _to_dto(entity: DailyWord) -> DailyWordDTO:
        return DailyWordDTO(
            daily_id=entity.daily_id,
            date=entity.date,
            word=WordDTO(
                word_id=entity.word.word_id,
                text=entity.word.text,
                length=entity.word.length,
            ),
        )

    def get_by_date(self, target: date_type) -> DailyWordDTO | None:
        entity = self._db.scalar(select(DailyWord).where(DailyWord.date == target))
        return self._to_dto(entity) if entity is not None else None

    def create(self, target: date_type, word_id: int) -> DailyWordDTO:
        entity = DailyWord(date=target, word_id=word_id)
        self._db.add(entity)
        try:
            self._db.commit()
        except IntegrityError as exc:
            self._db.rollback()
            raise DuplicateEntityError("date") from exc
        self._db.refresh(entity)
        return self._to_dto(entity)
