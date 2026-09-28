"""사용자 라우터."""

from fastapi import APIRouter, HTTPException, status

from app.dependencies import CurrentUser, UserServiceDep
from app.dtos.user import UserDTO, UserLoginDTO, UserRegisterDTO
from app.schemas.user import (
    LoginResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)
from app.services.exceptions import (
    DuplicateEmailError,
    DuplicateUsernameError,
    InvalidCredentialError,
)

router = APIRouter(prefix="/users", tags=["users"])


def _to_response(user: UserDTO) -> UserResponse:
    """DTO → 스키마."""
    return UserResponse(
        user_id=user.user_id,
        username=user.username,
        email=user.email,
        created_at=user.created_at,
    )


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="회원가입",
)
def register(body: UserRegisterRequest, service: UserServiceDep) -> UserResponse:
    try:
        user = service.register(
            UserRegisterDTO(
                username=body.username,
                email=body.email,
                raw_password=body.password,
            )
        )
    except (DuplicateUsernameError, DuplicateEmailError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return _to_response(user)


@router.post("/login", response_model=LoginResponse, summary="로그인")
def login(body: UserLoginRequest, service: UserServiceDep) -> LoginResponse:
    try:
        user = service.login(
            UserLoginDTO(username=body.username, raw_password=body.password)
        )
    except InvalidCredentialError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc

    return LoginResponse(
        user_id=user.user_id,
        username=user.username,
        message="로그인 성공. 이후 요청에는 X-User-Id 헤더로 user_id를 보내세요.",
    )


@router.get("/me", response_model=UserResponse, summary="내 정보 조회")
def me(user: CurrentUser) -> UserResponse:
    return _to_response(user)
