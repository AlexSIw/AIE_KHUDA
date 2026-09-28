"""FastAPI 진입점."""

from contextlib import asynccontextmanager

from fastapi import FastAPI

import app.models  # noqa: F401  Base.metadata에 다섯 테이블을 등록하기 위한 import
from app.db.base import Base
from app.db.seed import seed_words
from app.db.session import SessionLocal, engine
from app.routers import game, users


@asynccontextmanager
async def lifespan(_: FastAPI):
    """서버가 뜰 때 테이블을 만들고 단어 사전을 채운다."""
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_words(db)
    yield


app = FastAPI(
    title="Wordle API",
    version="2.0.0",
    description=(
        "3계층 구조(라우터 / 서비스 / 레포지토리) 기반 Wordle 게임 API.\n\n"
        "`POST /users/register` → `POST /users/login` → 이후 요청에 "
        "`X-User-Id` 헤더를 붙여 `/wordle/*`을 호출하세요."
    ),
    lifespan=lifespan,
)

app.include_router(users.router)
app.include_router(game.router)


@app.get("/health", tags=["system"], summary="헬스 체크")
def health() -> dict[str, str]:
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True)
