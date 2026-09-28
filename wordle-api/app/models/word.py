"""WORD 엔티티 (원본 ERD의 GAME 자리).

단어 사전 역할을 한다. `is_answer`가 참인 행만 그날의 정답 후보가 되고,
거짓인 행은 "추측으로는 허용되지만 정답이 되지는 않는" 단어다.
실제 Wordle과 마찬가지로 사전에 없는 문자열은 추측으로 받지 않는다.
"""

from __future__ import annotations

from sqlalchemy import Boolean, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Word(Base):
    __tablename__ = "word"

    word_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    text: Mapped[str] = mapped_column(String(16), nullable=False, unique=True, index=True)
    length: Mapped[int] = mapped_column(Integer, nullable=False)
    is_answer: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
