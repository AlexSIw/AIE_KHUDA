"""엔티티(ORM 모델) 계층.

`Base.metadata`가 다섯 테이블을 모두 알 수 있도록 여기서 한 번에 import 한다.
"""

from app.models.attempt import Attempt
from app.models.daily_word import DailyWord
from app.models.result_detail import ResultDetail
from app.models.user import User
from app.models.word import Word

__all__ = ["Attempt", "DailyWord", "ResultDetail", "User", "Word"]
