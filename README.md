# AIE_KHUDA

쿠다(KHUDA) AIE 트랙 세션 과제 모음.

## 프로젝트

| 폴더 | 내용 |
| --- | --- |
| [`wordle-api/`](wordle-api/) | 5글자 단어 Wordle 게임 API. FastAPI + SQLite 기반 3계층 구조(라우터 / 서비스 / 레포지토리) 애플리케이션 |

### wordle-api

1주차에 작성한 단일 파일 프로토타입([`wordle-api/legacy/wordle.py`](wordle-api/legacy/wordle.py))을
ERD를 기반으로 3계층 구조의 완결된 앱으로 재구성한 결과물이다.

- **DBMS** SQLite / **ORM** SQLAlchemy 2.0
- 회원가입·로그인 (비밀번호는 bcrypt 해시로만 저장)
- 사용자별 일일 게임 기록을 DB에 영구 저장
- 테스트 37개

```bash
cd wordle-api
pip install -r requirements.txt
uvicorn app.main:app --reload   # http://127.0.0.1:8000/docs
pytest
```

자세한 구조 설명·ERD·API 문서는 [`wordle-api/README.md`](wordle-api/README.md) 참고.
