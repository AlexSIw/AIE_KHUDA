"""RESULT_DETAIL 엔티티.

추측 1건에 대한 글자별 채점 결과. 단어 길이만큼(기본 5행) 생성된다.

원본 ERD와의 차이:
  attribute_name → position (몇 번째 글자인지)
  is_correct(BOOLEAN) → state(VARCHAR)
Wordle의 채점 결과는 correct / present / absent 세 가지라서
BOOLEAN 두 상태로는 노란색(present)을 표현할 수 없기 때문이다.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.attempt import Attempt


class ResultDetail(Base):
    __tablename__ = "result_detail"

    result_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    attempt_id: Mapped[int] = mapped_column(
        ForeignKey("attempt.attempt_id"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    letter: Mapped[str] = mapped_column(String(1), nullable=False)
    # "correct" | "present" | "absent"
    state: Mapped[str] = mapped_column(String(8), nullable=False)

    attempt: Mapped[Attempt] = relationship(back_populates="details")
