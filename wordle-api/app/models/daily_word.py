"""DAILY_WORD 엔티티 (원본 ERD의 DAILY_GAME 자리).

날짜 하나당 정답 단어 하나. `date`에 UNIQUE 제약을 걸어
같은 날짜에 정답이 둘 이상 생기는 무결성 위반을 DB 차원에서 막는다.
"""

from __future__ import annotations

from datetime import date as date_type
from typing import TYPE_CHECKING

from sqlalchemy import Date, ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.word import Word


class DailyWord(Base):
    __tablename__ = "daily_word"

    daily_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    date: Mapped[date_type] = mapped_column(Date, nullable=False, unique=True, index=True)
    word_id: Mapped[int] = mapped_column(ForeignKey("word.word_id"), nullable=False)

    word: Mapped[Word] = relationship(lazy="joined")
