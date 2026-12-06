# deploy — 실행 프로필 (.env)

쓸 프로필을 저장소 루트의 `.env`로 복사합니다. 예: `cp deploy/.env.local.example .env`

| 파일 | 용도 |
| --- | --- |
| `.env.local.example` | 집 PC (RTX 3080 12GB) + Ollama + Gemma 4 12B. **실제 학생 통화는 이 프로필에서만** |
| `.env.demo.example` | 외부 API 또는 vLLM (OpenAI 호환). 합성 시나리오 전용, 실제 학생 정보 금지 |
| `.env.fake.example` | 키워드 규칙 가짜 LLM. GPU 없이 화면·흐름 확인 |

자주 바꾸는 값:

- `LLM_MODEL`: `ollama list`에 보이는 이름 그대로
- `SLOT_POLICY`: `none` / `routing_only` / `scored` / `all_required`
- `SIMULATE_NOW`: 시각 고정 (업무시간 밖 동작 확인용)
- `RETENTION_DAYS`: 이 기간이 지난 통화 기록은 서버 시작 시 삭제
- `VOICE`: `on`이면 음성 데모 (STT·TTS 모델을 서버 시작 때 올림). `STT_MODEL`, `STT_DEVICE`(`cuda`/`cpu`), `TTS_ZH_VOICE`(중국어 Piper 음성 파일)
