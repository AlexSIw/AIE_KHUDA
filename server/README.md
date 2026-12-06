# server — FastAPI 서버

실행: `uvicorn server.main:app --port 8000` (설정은 루트의 `.env`)

| 경로 | 내용 |
| --- | --- |
| `GET /`, `GET /teacher` | 학생 데모 통화 페이지, 선생님 화면 |
| `POST /api/calls`, `.../{id}/turn`, `.../{id}/end` | 통화 시작(`{"lang": "ko"\|"zh"\|"en"}`), 학생 발화 1턴, 통화 종료 |
| `POST /api/calls/{id}/voice`, `POST /api/tts` | 음성 데모 (`VOICE=on`): 학생 한 마디(16kHz WAV) → 받아쓰기 → 1턴, 문장 → WAV |
| `GET /api/handoffs`, `GET /api/handoffs/{id}` | 인계 카드 목록, 카드 + 대화 기록 |
| `POST /api/handoffs/{id}/open`, `done`, `feedback` | 확인, 처리 완료(답변을 지식으로 저장 가능), 피드백 |
| `POST /api/handoffs/{id}/reveal` | 콜백 번호 전체 보기 (감사 기록 남음) |
| `GET /api/staff`, `POST /api/staff/{id}/presence` | 담당자 목록, 재실 상태 변경 |
| `WS /ws/teacher?staff_id=` | 새 인계 카드·재실 상태 실시간 알림 |

| 파일 | 하는 일 |
| --- | --- |
| `app.py` | 경로 정의 |
| `store.py` | SQLite: 통화, 발화, 인계 카드, 피드백, 저장된 지식, 재실 상태, 감사 기록 |
| `events.py` | WebSocket으로 보낼 이벤트 (카드는 해당 담당자에게만) |
| `voice.py` | 음성 데모: STT(faster-whisper), TTS(Supertonic 한국어·영어, Piper 중국어) |

중국어·영어 카드는 학생에게 답한 뒤 따로 한국어로 번역하고, 끝나면 선생님께 보냅니다.

카드에는 가려진 콜백 번호(`010-****-5678`)만 들어갑니다. 전체 번호는 선생님이 누를 때만 보이고, 누가 봤는지 감사 기록이 남습니다.
