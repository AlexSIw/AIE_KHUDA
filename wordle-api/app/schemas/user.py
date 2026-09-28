"""사용자 API 스키마."""

from datetime import datetime

from pydantic import BaseModel, Field

USERNAME_PATTERN = r"^[A-Za-z0-9_]{3,32}$"
# 형식만 거르는 최소한의 검사. 실제 도달 가능 여부는 검증하지 않는다.
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class UserRegisterRequest(BaseModel):
    username: str = Field(pattern=USERNAME_PATTERN, description="영문/숫자/밑줄 3~32자")
    email: str = Field(pattern=EMAIL_PATTERN, max_length=255)
    password: str = Field(min_length=8, max_length=64, description="8자 이상")


class UserLoginRequest(BaseModel):
    username: str = Field(pattern=USERNAME_PATTERN)
    password: str = Field(min_length=1, max_length=64)


class UserResponse(BaseModel):
    user_id: int
    username: str
    email: str
    created_at: datetime


class LoginResponse(BaseModel):
    user_id: int
    username: str
    message: str
