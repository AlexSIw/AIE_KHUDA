# Wordle API — 3계층 구조 FastAPI 애플리케이션

1주차에 작성한 단일 파일 프로토타입 [`legacy/wordle.py`](legacy/wordle.py)를 ERD를 기반으로
**라우터 / 서비스 / 레포지토리** 3계층 구조의 완결된 FastAPI 앱으로 재구성한 결과물이다.

- DBMS: **SQLite** (강의 2 §1.3.1)
- ORM: **SQLAlchemy 2.0**
- 인증: 회원가입 / 로그인 (비밀번호는 **bcrypt 해시**로만 저장)

---

## 실행 방법

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

서버가 뜰 때 `wordle.db`가 자동으로 만들어지고 단어 사전 150개가 채워진다.
대화형 API 문서는 <http://127.0.0.1:8000/docs> 에서 볼 수 있다.

테스트:

```bash
pytest
```

---

## 3계층 구조

```
  HTTP 요청
     │
     ▼
┌─────────────────┐   Pydantic 스키마로 검증하고 DTO로 변환한다.
│  라우터 계층     │   서비스 예외를 HTTP 상태 코드로 옮긴다.
│  app/routers/   │   비즈니스 규칙은 여기 없다.
└────────┬────────┘
         │  DTO
         ▼
┌─────────────────┐   채점, 시도 횟수 제한, 정답 공개 여부 등 게임 규칙.
│  서비스 계층     │   fastapi도 sqlalchemy도 import 하지 않는다.
│  app/services/  │   레포지토리 "인터페이스"에만 의존한다.
└────────┬────────┘
         │  DTO
         ▼
┌─────────────────┐   SQL / ORM 세부 구현을 여기에 가둔다.
│ 레포지토리 계층  │   엔티티가 아니라 DTO를 반환하므로
│app/repositories/│   서비스는 테이블 구조를 알 필요가 없다.
└────────┬────────┘
         │  엔티티
         ▼
     SQLite (wordle.db)
```

계층 사이를 오가는 객체가 세 종류로 분리되어 있다 (강의 3 §1.2):

| 종류 | 위치 | 역할 | 예 |
| --- | --- | --- | --- |
| 스키마 | `app/schemas/` | 사용자/프론트엔드와의 계약 (Pydantic) | `GuessRequest` |
| DTO | `app/dtos/` | 계층 사이 데이터 전달 (`@dataclass(frozen=True)`) | `GuessCommandDTO` |
| 엔티티 | `app/models/` | DB와의 계약 (SQLAlchemy) | `Attempt` |

덕분에 API 스키마가 바뀌어도 서비스 계층은 수정할 필요가 없고, 테이블이 바뀌어도
라우터는 영향을 받지 않는다.

### 의존성 역전과 주입

서비스는 `SqlAlchemyWordRepository`가 아니라 `WordRepositoryInterface`(ABC)를 받는다
(강의 3 §1.3.1). 어떤 구현체를 꽂을지는 [`app/dependencies.py`](app/dependencies.py)가
혼자 결정하고, `Depends()`가 실행 시점에 주입한다 (§1.3.2.1).

```
get_db → 레포지토리 구현체 → 서비스 → 라우터
```

테스트가 애플리케이션 코드를 한 줄도 건드리지 않고 임시 DB로 갈아끼울 수 있는 것도
이 구조 덕분이다 ([`tests/conftest.py`](tests/conftest.py)).

---

## 디렉터리 구조

```
app/
├── main.py                 FastAPI 인스턴스, 라우터 등록, 시작 시 테이블 생성/시딩
├── dependencies.py         Depends() 배선 + X-User-Id 인증
├── core/
│   ├── config.py           DB URL, WORD_LENGTH, MAX_ATTEMPTS
│   └── security.py         bcrypt 해싱 / 검증
├── db/
│   ├── base.py             DeclarativeBase
│   ├── session.py          엔진, SessionLocal, get_db
│   └── seed.py             단어 사전 초기 데이터 (150개)
├── models/                 엔티티 — ERD의 다섯 테이블
├── schemas/                Pydantic 요청/응답
├── dtos/                   계층 간 데이터 전송 객체
├── repositories/
│   ├── interfaces.py       ABC — 의존성 역전의 축
│   └── *_repository.py     SQLAlchemy 구현체
├── services/
│   ├── game_service.py     채점 + 게임 규칙
│   ├── user_service.py     회원가입 / 로그인
│   └── exceptions.py       도메인 예외 (HTTP를 모른다)
└── routers/
    ├── users.py
    └── game.py

tests/                      37개 테스트
legacy/
└── wordle.py               1주차 원본 (참고용으로 남겨 둠)
```

---

## 데이터베이스

### 테이블

| 테이블 | 주요 컬럼 | 설명 |
| --- | --- | --- |
| `user` | `user_id` PK, `username` U, `email` U, `password`, `created_at` | `password`에는 bcrypt 해시만 저장 |
| `word` | `word_id` PK, `text` U, `length`, `is_answer` | 단어 사전. `is_answer`인 것만 정답 후보 |
| `daily_word` | `daily_id` PK, `date` U, `word_id` FK | 날짜당 정답 1개 |
| `attempt` | `attempt_id` PK, `user_id` FK, `daily_id` FK, `guess_word_id` FK, `attempt_number`, `result`, `created_at` | UNIQUE(`user_id`,`daily_id`,`attempt_number`) |
| `result_detail` | `result_id` PK, `attempt_id` FK, `position`, `letter`, `state` | 추측 1건당 글자 수만큼 |

`attempt` 1행과 `result_detail` 5행은 **한 번의 커밋**으로 저장된다. 채점 결과가
절반만 남는 상태가 생기지 않는다 (강의 2 §1.3.1 원자성).

SQLite는 기본적으로 외래 키 제약을 강제하지 않으므로, 연결할 때마다
`PRAGMA foreign_keys=ON`을 실행한다 ([`app/db/session.py`](app/db/session.py)).

### 원본 ERD와 달라진 점

원본 ERD는 비디오 게임을 맞히는 형태(`GAME`에 `release_year`, `developer`,
`genre`, `platform`, `rating`)로 그려져 있었으나, 1주차 프로그램인 **5글자 단어
Wordle**을 이어서 완성하기로 했으므로 같은 5-테이블 구조와 관계를 유지한 채
단어 도메인에 맞게 이름과 타입만 옮겼다.

| 원본 ERD | 이 프로젝트 | 이유 |
| --- | --- | --- |
| `GAME` | `WORD` | 맞히는 대상이 게임이 아니라 단어 |
| `GAME.title` 외 5개 속성 | `WORD.text`, `length`, `is_answer` | 단어에는 발매연도·개발사 같은 속성이 없다 |
| `DAILY_GAME` | `DAILY_WORD` | 위와 동일 |
| `ATTEMPT.guess_game_id` → `GAME` | `ATTEMPT.guess_word_id` → `WORD` | **관계는 그대로 유지**. 실제 Wordle처럼 사전에 있는 단어만 추측으로 받는다 |
| `RESULT_DETAIL.attribute_name` | `position` | 어떤 속성이 아니라 몇 번째 글자인지 |
| `RESULT_DETAIL.is_correct` (BOOLEAN) | `state` (VARCHAR) | Wordle의 채점은 `correct`/`present`/`absent` 세 가지라 BOOLEAN으로는 노란색을 표현할 수 없다 |

정규화는 3NF를 만족한다. 모든 일반 속성이 각 테이블의 기본 키에만 종속되며,
글자별 채점 결과를 `result_detail`로 분리해 1NF의 원자값 조건을 지켰다.

---

## API

인증은 `POST /users/login`으로 받은 `user_id`를 이후 요청의 **`X-User-Id` 헤더**에
담아 보내는 방식이다. 과제 범위 안에서 의존성 주입을 보여주기 위한 단순화이며,
실제 서비스라면 서명된 토큰(JWT)을 써야 한다.

| 메서드 | 경로 | 설명 | 인증 |
| --- | --- | --- | --- |
| `POST` | `/users/register` | 회원가입 | |
| `POST` | `/users/login` | 로그인 | |
| `GET` | `/users/me` | 내 정보 | O |
| `GET` | `/wordle/today` | 오늘 판의 상태와 시도 기록 | O |
| `POST` | `/wordle/guess` | 단어 추측 | O |
| `GET` | `/wordle/answer` | 정답 확인 (게임 종료 후에만) | O |
| `GET` | `/health` | 헬스 체크 | |

### 상태 코드

| 코드 | 언제 |
| --- | --- |
| 400 | 사전에 없는 단어 |
| 401 | `X-User-Id` 헤더 없음 / 잘못된 로그인 |
| 403 | 6번을 모두 쓴 뒤 추가 추측, 진행 중에 정답 조회 |
| 409 | 아이디·이메일 중복, 이미 맞힌 뒤 추가 추측 |
| 422 | 5글자 영문이 아닌 추측, 스키마 위반 |
| 503 | 정답 후보 단어가 하나도 없음 |

### 사용 예시

```bash
# 1. 회원가입
curl -X POST http://127.0.0.1:8000/users/register \
  -H "Content-Type: application/json" \
  -d '{"username":"demo_user","email":"demo@example.com","password":"supersecret123"}'

# 2. 로그인 → user_id를 받는다
curl -X POST http://127.0.0.1:8000/users/login \
  -H "Content-Type: application/json" \
  -d '{"username":"demo_user","password":"supersecret123"}'

# 3. 추측
curl -X POST http://127.0.0.1:8000/wordle/guess \
  -H "Content-Type: application/json" -H "X-User-Id: 1" \
  -d '{"guess":"slate"}'
```

응답:

```json
{
  "guess": "slate",
  "attempt_number": 1,
  "results": [
    {"position": 0, "letter": "s", "state": "correct"},
    {"position": 1, "letter": "l", "state": "absent"},
    {"position": 2, "letter": "a", "state": "absent"},
    {"position": 3, "letter": "t", "state": "absent"},
    {"position": 4, "letter": "e", "state": "correct"}
  ],
  "result": "CONTINUE",
  "solved": false,
  "remaining_attempts": 5,
  "answer": null
}
```

---

## 1주차 버전에서 고친 점

| 1주차 `wordle.py` | 현재 |
| --- | --- |
| `attempt`를 클라이언트가 직접 보냄 — 얼마든지 조작 가능 | 서버가 저장된 시도 수를 세어 정한다 |
| `GET /wordle/answer`가 아무 때나 정답을 알려줌 | 게임이 끝난 뒤에만 공개 |
| `game_id`가 `WORDS` 리스트의 인덱스 | `DAILY_WORD`에서 날짜로 정해지는 실제 PK |
| 상태가 메모리에만 존재, 재시작하면 사라짐 | SQLite에 영구 저장 |
| 아무 문자열이나 추측 가능 | 사전에 있는 단어만 허용 |
| 사용자 개념 없음 | 회원가입/로그인, 사용자별 기록 |
| 모든 코드가 한 파일 | 라우터/서비스/레포지토리 분리 |

채점 알고리즘(2-패스, 중복 글자 처리)은 1주차 로직을 그대로 옮겨
[`GameService.judge`](app/services/game_service.py)에 두었다.

---

## 테스트

```
tests/test_judge.py    채점 로직 단위 테스트 (DB·HTTP 없이)
tests/test_seed.py     단어 사전 데이터 검증
tests/test_users.py    회원가입/로그인/인증
tests/test_game.py     게임 흐름, 시도 제한, 정답 은닉, DB 저장 확인
```

총 37개. 각 테스트는 `tmp_path`에 임시 SQLite 파일을 만들어 쓰므로 실제 `wordle.db`를
건드리지 않는다.

---

## 강의 내용 대응표

| 강의 | 내용 | 구현 위치 |
| --- | --- | --- |
| 2 §1.3.1 | SQLite, 트랜잭션 원자성 | [`app/core/config.py`](app/core/config.py), [`attempt_repository.create`](app/repositories/attempt_repository.py) |
| 2 §1.4.1 | 기본 키 / 외래 키 | [`app/models/`](app/models/) |
| 2 §1.6 | 정규화 (1NF~3NF) | `result_detail` 분리 |
| 2 §2 | 레포지토리 계층의 목적 | [`app/repositories/`](app/repositories/) — 엔티티가 아닌 DTO 반환 |
| 2 §2.1 | ORM | SQLAlchemy 2.0 declarative |
| 3 §1.1 | 비즈니스 로직 | [`app/services/game_service.py`](app/services/game_service.py) |
| 3 §1.2 | 스키마 / 엔티티 / DTO 분리 | `schemas/` · `models/` · `dtos/` |
| 3 §1.3.1 | 의존성 역전 | [`app/repositories/interfaces.py`](app/repositories/interfaces.py) |
| 3 §1.3.2 | 생성자 주입 | `GameService.__init__`, `UserService.__init__` |
| 3 §1.3.2.1 | `Depends()` | [`app/dependencies.py`](app/dependencies.py) |
