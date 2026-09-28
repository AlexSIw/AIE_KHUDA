"""엔진 / 세션 생성과 `get_db` 디펜더블.

강의 3 §1.3.2.1 — 세션은 `Depends(get_db)`로 주입된다.
"""

from collections.abc import Generator

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import DATABASE_URL


def create_sqlite_engine(url: str) -> Engine:
    """외래 키 제약이 켜진 SQLite 엔진을 만든다.

    SQLite는 기본적으로 `FOREIGN KEY` 제약을 강제하지 않기 때문에
    (강의 2 §1.2의 무결성 논의) 연결마다 PRAGMA로 명시적으로 켜 줘야 한다.
    """
    engine = create_engine(url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, connection_record) -> None:  # noqa: ANN001
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


engine = create_sqlite_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """요청 1건당 세션 1개를 열고 끝나면 닫는다."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
