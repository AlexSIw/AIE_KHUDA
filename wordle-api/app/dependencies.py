"""`Depends()` 배선 (강의 3 §1.3.2.1).

의존성 체인:
    get_db → 레포지토리 구현체 → 서비스 → 라우터

라우터는 서비스만 알고, 서비스는 레포지토리 "인터페이스"만 안다.
어떤 구현체를 꽂을지는 오직 이 파일이 결정한다. 테스트에서
`app.dependency_overrides`로 갈아끼울 수 있는 것도 이 덕분이다.
"""

from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dtos.user import UserDTO
from app.repositories.attempt_repository import SqlAlchemyAttemptRepository
from app.repositories.daily_word_repository import SqlAlchemyDailyWordRepository
from app.repositories.interfaces import (
    AttemptRepositoryInterface,
    DailyWordRepositoryInterface,
    UserRepositoryInterface,
    WordRepositoryInterface,
)
from app.repositories.user_repository import SqlAlchemyUserRepository
from app.repositories.word_repository import SqlAlchemyWordRepository
from app.services.exceptions import UserNotFoundError
from app.services.game_service import GameService
from app.services.user_service import UserService

DbSession = Annotated[Session, Depends(get_db)]


# --- 레포지토리 ------------------------------------------------------------


def get_user_repository(db: DbSession) -> UserRepositoryInterface:
    return SqlAlchemyUserRepository(db)


def get_word_repository(db: DbSession) -> WordRepositoryInterface:
    return SqlAlchemyWordRepository(db)


def get_daily_word_repository(db: DbSession) -> DailyWordRepositoryInterface:
    return SqlAlchemyDailyWordRepository(db)


def get_attempt_repository(db: DbSession) -> AttemptRepositoryInterface:
    return SqlAlchemyAttemptRepository(db)


# --- 서비스 ---------------------------------------------------------------


def get_user_service(
    user_repository: Annotated[UserRepositoryInterface, Depends(get_user_repository)],
) -> UserService:
    return UserService(user_repository)


def get_game_service(
    word_repository: Annotated[WordRepositoryInterface, Depends(get_word_repository)],
    daily_word_repository: Annotated[
        DailyWordRepositoryInterface, Depends(get_daily_word_repository)
    ],
    attempt_repository: Annotated[AttemptRepositoryInterface, Depends(get_attempt_repository)],
) -> GameService:
    return GameService(word_repository, daily_word_repository, attempt_repository)


UserServiceDep = Annotated[UserService, Depends(get_user_service)]
GameServiceDep = Annotated[GameService, Depends(get_game_service)]


# --- 인증 -----------------------------------------------------------------


def get_current_user(
    service: UserServiceDep,
    x_user_id: Annotated[int | None, Header(alias="X-User-Id")] = None,
) -> UserDTO:
    """로그인한 사용자를 식별한다.

    JWT 대신 로그인 응답으로 받은 user_id를 `X-User-Id` 헤더로 보내는
    방식이다. 과제 범위를 벗어나지 않으면서 의존성 주입을 보여주기 위한
    단순화이며, 실제 서비스라면 서명된 토큰을 써야 한다.
    """
    if x_user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="X-User-Id 헤더가 필요합니다. POST /users/login으로 먼저 로그인하세요.",
        )
    try:
        return service.get(x_user_id)
    except UserNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)
        ) from exc


CurrentUser = Annotated[UserDTO, Depends(get_current_user)]
