"""WORD 레포지토리의 SQLAlchemy 구현."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.dtos.game import WordDTO
from app.models.word import Word
from app.repositories.interfaces import WordRepositoryInterface


class SqlAlchemyWordRepository(WordRepositoryInterface):
    def __init__(self, db: Session) -> None:
        self._db = db

    @staticmethod
    def _to_dto(entity: Word) -> WordDTO:
        return WordDTO(word_id=entity.word_id, text=entity.text, length=entity.length)

    def get_by_id(self, word_id: int) -> WordDTO | None:
        entity = self._db.get(Word, word_id)
        return self._to_dto(entity) if entity is not None else None

    def get_by_text(self, text: str) -> WordDTO | None:
        entity = self._db.scalar(select(Word).where(Word.text == text))
        return self._to_dto(entity) if entity is not None else None

    def list_answer_candidate_ids(self) -> list[int]:
        stmt = select(Word.word_id).where(Word.is_answer.is_(True)).order_by(Word.word_id)
        return list(self._db.scalars(stmt).all())
