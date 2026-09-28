"""비밀번호 해싱 유틸리티.

USER.password 컬럼에는 평문이 아니라 bcrypt 해시만 저장된다.
"""

import bcrypt

# bcrypt는 72바이트를 초과하는 입력을 거부하므로 미리 잘라 낸다.
_BCRYPT_MAX_BYTES = 72


def _encode(raw_password: str) -> bytes:
    return raw_password.encode("utf-8")[:_BCRYPT_MAX_BYTES]


def hash_password(raw_password: str) -> str:
    return bcrypt.hashpw(_encode(raw_password), bcrypt.gensalt()).decode("utf-8")


def verify_password(raw_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(_encode(raw_password), hashed_password.encode("utf-8"))
    except ValueError:
        # 저장된 값이 bcrypt 해시 형식이 아닌 경우 (손상된 레코드 등)
        return False
