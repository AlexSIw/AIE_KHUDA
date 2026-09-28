"""ATTEMPT 엔티티.

사용자 한 명이 특정 날짜(daily_id)에 대해 보낸 추측 1건.
`attempt_number`는 클라이언트가 보내는 값이 아니라 기존 행 수로 서버가 정한다.
UNIQUE(user_id, daily_id, attempt_number)로 같은 순번이 중복 저장되는 것을 막는다.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.result_detail import ResultDetail
    from app.models.user import User
    from app.models.word import Word


class Attempt(Base):
    __tablename__ = "attempt"
    __table_args__ = (
        UniqueConstraint("user_id", "daily_id", "attempt_number", name="uq_attempt_order"),
    )

    attempt_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.user_id"), nullable=False, index=True)
    daily_id: Mapped[int] = mapped_column(
        ForeignKey("daily_word.daily_id"), nullable=False, index=True
    )
    guess_word_id: Mapped[int] = mapped_column(ForeignKey("word.word_id"), nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    # "WIN" | "LOSE" | "CONTINUE"
    result: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.now
    )

    user: Mapped[User] = relationship(back_populates="attempts")
    guess_word: Mapped[Word] = relationship(lazy="joined")
    details: Mapped[list[ResultDetail]] = relationship(
        back_populates="attempt",
        cascade="all, delete-orphan",
        order_by="ResultDetail.position",
        lazy="selectin",
    )
