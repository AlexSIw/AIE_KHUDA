"""회원가입 / 로그인 비즈니스 로직."""

from functools import lru_cache

from app.core.security import hash_password, verify_password
from app.dtos.user import UserCreateDTO, UserDTO, UserLoginDTO, UserRegisterDTO
from app.repositories.interfaces import DuplicateEntityError, UserRepositoryInterface
from app.services.exceptions import (
    DuplicateEmailError,
    DuplicateUsernameError,
    InvalidCredentialError,
    UserNotFoundError,
)


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    """존재하지 않는 계정으로 로그인을 시도했을 때 비교할 더미 해시."""
    return hash_password("*nonexistent-account*")


class UserService:
    """생성자 주입(강의 3 §1.3.2) — 구현체가 아니라 인터페이스를 받는다."""

    def __init__(self, user_repository: UserRepositoryInterface) -> None:
        self._users = user_repository

    def register(self, data: UserRegisterDTO) -> UserDTO:
        if self._users.get_by_username(data.username) is not None:
            raise DuplicateUsernameError(data.username)
        if self._users.get_by_email(data.email) is not None:
            raise DuplicateEmailError(data.email)

        try:
            return self._users.create(
                UserCreateDTO(
                    username=data.username,
                    email=data.email,
                    hashed_password=hash_password(data.raw_password),
                )
            )
        except DuplicateEntityError as exc:
            # 위 확인과 저장 사이에 다른 요청이 같은 값을 먼저 넣은 경우.
            if exc.field == "email":
                raise DuplicateEmailError(data.email) from exc
            raise DuplicateUsernameError(data.username) from exc

    def login(self, data: UserLoginDTO) -> UserDTO:
        credential = self._users.get_credential_by_username(data.username)

        if credential is None:
            # 계정이 없을 때도 해시 검증을 한 번 수행한다. 응답 시간 차이로
            # 어떤 사용자 이름이 존재하는지 알아내지 못하게 하기 위해서다.
            verify_password(data.raw_password, _dummy_hash())
            raise InvalidCredentialError()

        if not verify_password(data.raw_password, credential.hashed_password):
            raise InvalidCredentialError()

        user = self._users.get_by_id(credential.user_id)
        if user is None:
            raise InvalidCredentialError()
        return user

    def get(self, user_id: int) -> UserDTO:
        user = self._users.get_by_id(user_id)
        if user is None:
            raise UserNotFoundError(user_id)
        return user
