"""uvicorn 진입점: uvicorn server.main:app --reload (.env 프로필을 읽는다)"""
from .app import create_app

app = create_app()
