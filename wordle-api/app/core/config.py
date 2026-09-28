"""애플리케이션 전역 설정."""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent

# 강의 2 §1.3.1 — DBMS로 SQLite를 사용한다.
DATABASE_URL = f"sqlite:///{BASE_DIR / 'wordle.db'}"

WORD_LENGTH = 5
MAX_ATTEMPTS = 6
