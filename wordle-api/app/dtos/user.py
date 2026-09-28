"""사용자 관련 DTO."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class UserRegisterDTO:
    """라우터 → 서비스. 아직 해시되지 않은 평문 비밀번호를 담는다."""

    username: str
    email: str
    raw_password: str


@dataclass(frozen=True)
class UserLoginDTO:
    """라우터 → 서비스."""

    username: str
    raw_password: str


@dataclass(frozen=True)
class UserCreateDTO:
    """서비스 → 레포지토리. 비밀번호는 이미 해시된 상태여야 한다."""

    username: str
    email: str
    hashed_password: str


@dataclass(frozen=True)
class UserCredentialDTO:
    """레포지토리 → 서비스. 로그인 검증에만 쓰이며 라우터로 나가지 않는다."""

    user_id: int
    username: str
    hashed_password: str


@dataclass(frozen=True)
class UserDTO:
    """레포지토리 → 서비스 → 라우터. 비밀번호 해시를 포함하지 않는다."""

    user_id: int
    username: str
    email: str
    created_at: datetime
