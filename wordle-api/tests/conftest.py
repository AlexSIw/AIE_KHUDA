"""테스트 공통 픽스처.

실제 wordle.db를 건드리지 않도록 테스트마다 임시 SQLite 파일을 만들고
`app.dependency_overrides`로 `get_db`를 갈아끼운다. 의존성 주입 덕분에
애플리케이션 코드는 한 줄도 바꾸지 않아도 된다 (강의 3 §1.3.2).
"""

from collections.abc import Generator
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.seed import seed_words
from app.db.session import create_sqlite_engine, get_db
from app.main import app
from app.models.daily_word import DailyWord
from app.models.word import Word


@pytest.fixture()
def credentials() -> dict[str, str]:
    """테스트용 가짜 계정."""
    return {
        "username": "player1",
        "email": "player1@example.com",
        "password": "hunter2hunter2",
    }


@pytest.fixture()
def session_factory(tmp_path) -> sessionmaker:
    engine = create_sqlite_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as db:
        seed_words(db)
    return factory


@pytest.fixture()
def client(session_factory) -> Generator[TestClient, None, None]:
    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    # with 블록을 쓰지 않으므로 lifespan이 실행되지 않는다.
    # 실제 wordle.db가 만들어지는 것을 막기 위해서다.
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture()
def today_answer(session_factory) -> str:
    """오늘의 정답을 'crane'으로 고정한다."""
    with session_factory() as db:
        word = db.scalar(select(Word).where(Word.text == "crane"))
        db.add(DailyWord(date=date.today(), word_id=word.word_id))
        db.commit()
    return "crane"


@pytest.fixture()
def auth_headers(client, credentials) -> dict[str, str]:
    client.post("/users/register", json=credentials)
    response = client.post(
        "/users/login",
        json={"username": credentials["username"], "password": credentials["password"]},
    )
    return {"X-User-Id": str(response.json()["user_id"])}
