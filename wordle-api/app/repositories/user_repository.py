"""USER 레포지토리의 SQLAlchemy 구현."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.dtos.user import UserCreateDTO, UserCredentialDTO, UserDTO
from app.models.user import User
from app.repositories.interfaces import DuplicateEntityError, UserRepositoryInterface


class SqlAlchemyUserRepository(UserRepositoryInterface):
    def __init__(self, db: Session) -> None:
        self._db = db

    @staticmethod
    def _to_dto(entity: User) -> UserDTO:
        return UserDTO(
            user_id=entity.user_id,
            username=entity.username,
            email=entity.email,
            created_at=entity.created_at,
        )

    def get_by_id(self, user_id: int) -> UserDTO | None:
        entity = self._db.get(User, user_id)
        return self._to_dto(entity) if entity is not None else None

    def get_by_username(self, username: str) -> UserDTO | None:
        entity = self._db.scalar(select(User).where(User.username == username))
        return self._to_dto(entity) if entity is not None else None

    def get_by_email(self, email: str) -> UserDTO | None:
        entity = self._db.scalar(select(User).where(User.email == email))
        return self._to_dto(entity) if entity is not None else None

    def get_credential_by_username(self, username: str) -> UserCredentialDTO | None:
        entity = self._db.scalar(select(User).where(User.username == username))
        if entity is None:
            return None
        return UserCredentialDTO(
            user_id=entity.user_id,
            username=entity.username,
            hashed_password=entity.password,
        )

    def create(self, data: UserCreateDTO) -> UserDTO:
        entity = User(
            username=data.username,
            email=data.email,
            password=data.hashed_password,
        )
        self._db.add(entity)
        try:
            self._db.commit()
        except IntegrityError as exc:
            # 서비스가 미리 중복을 확인하더라도 확인과 저장 사이에 다른 요청이
            # 끼어들 수 있다. 최종 방어선은 DB의 UNIQUE 제약이다.
            self._db.rollback()
            field = "email" if "email" in str(exc.orig) else "username"
            raise DuplicateEntityError(field) from exc
        self._db.refresh(entity)
        return self._to_dto(entity)
