"""서비스 계층의 도메인 예외.

서비스는 HTTP를 모르므로 `HTTPException`을 올리지 않는다.
상태 코드로 옮기는 일은 라우터 계층의 책임이다.
"""


class ServiceError(Exception):
    """모든 서비스 예외의 베이스."""


# --- 사용자 ---------------------------------------------------------------


class DuplicateUsernameError(ServiceError):
    def __init__(self, username: str) -> None:
        super().__init__(f"이미 사용 중인 사용자 이름입니다: {username}")


class DuplicateEmailError(ServiceError):
    def __init__(self, email: str) -> None:
        super().__init__(f"이미 사용 중인 이메일입니다: {email}")


class InvalidCredentialError(ServiceError):
    def __init__(self) -> None:
        super().__init__("사용자 이름 또는 비밀번호가 올바르지 않습니다.")


class UserNotFoundError(ServiceError):
    def __init__(self, user_id: int) -> None:
        super().__init__(f"존재하지 않는 사용자입니다: {user_id}")


# --- 게임 -----------------------------------------------------------------


class UnknownWordError(ServiceError):
    def __init__(self, word: str) -> None:
        super().__init__(f"사전에 없는 단어입니다: {word}")
        self.word = word


class NoAttemptsLeftError(ServiceError):
    def __init__(self, answer: str, max_attempts: int) -> None:
        super().__init__(f"{max_attempts}번의 기회를 모두 사용했습니다. 정답은 '{answer}'입니다.")
        self.answer = answer


class GameAlreadySolvedError(ServiceError):
    def __init__(self, answer: str) -> None:
        super().__init__(f"오늘은 이미 정답을 맞혔습니다. 정답은 '{answer}'였습니다.")
        self.answer = answer


class GameNotFinishedError(ServiceError):
    def __init__(self) -> None:
        super().__init__("아직 진행 중인 게임의 정답은 공개할 수 없습니다.")


class NoAnswerWordError(ServiceError):
    def __init__(self) -> None:
        super().__init__("정답 후보 단어가 하나도 등록되어 있지 않습니다.")
