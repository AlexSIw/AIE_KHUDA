"""레포지토리 추상 인터페이스.

강의 3 §1.3.1 의존 역전 원칙 — 서비스(상위 계층)는 SQLAlchemy 구현체가 아니라
여기 정의된 인터페이스에만 의존한다. 덕분에 DBMS를 바꾸거나 테스트용
인메모리 구현으로 갈아끼워도 서비스 코드는 그대로다.
"""

from abc import ABC, abstractmethod
from datetime import date as date_type

from app.dtos.game import AttemptRecordDTO, DailyWordDTO, NewAttemptDTO, WordDTO
from app.dtos.user import UserCreateDTO, UserCredentialDTO, UserDTO


class DuplicateEntityError(Exception):
    """UNIQUE 제약을 위반했을 때 레포지토리가 올리는 오류."""

    def __init__(self, field: str) -> None:
        super().__init__(f"이미 존재하는 값입니다: {field}")
        self.field = field


class UserRepositoryInterface(ABC):
    @abstractmethod
    def get_by_id(self, user_id: int) -> UserDTO | None: ...

    @abstractmethod
    def get_by_username(self, username: str) -> UserDTO | None: ...

    @abstractmethod
    def get_by_email(self, email: str) -> UserDTO | None: ...

    @abstractmethod
    def get_credential_by_username(self, username: str) -> UserCredentialDTO | None:
        """비밀번호 해시를 포함한 DTO. 로그인 검증 전용."""

    @abstractmethod
    def create(self, data: UserCreateDTO) -> UserDTO:
        """`DuplicateEntityError`를 올릴 수 있다."""


class WordRepositoryInterface(ABC):
    @abstractmethod
    def get_by_id(self, word_id: int) -> WordDTO | None: ...

    @abstractmethod
    def get_by_text(self, text: str) -> WordDTO | None: ...

    @abstractmethod
    def list_answer_candidate_ids(self) -> list[int]:
        """정답이 될 수 있는 단어들의 id 목록 (is_answer = true)."""


class DailyWordRepositoryInterface(ABC):
    @abstractmethod
    def get_by_date(self, target: date_type) -> DailyWordDTO | None: ...

    @abstractmethod
    def create(self, target: date_type, word_id: int) -> DailyWordDTO:
        """`DuplicateEntityError`를 올릴 수 있다."""


class AttemptRepositoryInterface(ABC):
    @abstractmethod
    def list_by_user_and_daily(self, user_id: int, daily_id: int) -> list[AttemptRecordDTO]:
        """시도 순서(attempt_number)대로 정렬해 반환한다."""

    @abstractmethod
    def create(self, data: NewAttemptDTO) -> AttemptRecordDTO:
        """ATTEMPT 1행과 RESULT_DETAIL n행을 하나의 트랜잭션으로 저장한다."""
