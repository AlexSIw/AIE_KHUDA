# tests — pytest

```bash
pytest
```

모두 fake 백엔드로 돌아서 GPU·네트워크가 필요 없습니다.

| 파일 | 확인하는 것 |
| --- | --- |
| `test_dialogue.py` | 공지형은 답하고 끝남, 판단형은 절대 답하지 않고 질문 3개 이하, 선생님 연결 요청, 두 문의 → 카드 2장, 업무시간 밖 콜백, LLM 실패 시 인계 |
| `test_retrieval_router_policy.py` | BM25, 학과 조건 라우팅, 애매할 때, 모르는 문의 → 일반 민원 담당, 질문 정책 |
| `test_llm_adapters.py` | Ollama·OpenAI 호환 요청 모양, 스키마 오류 재시도 (가짜 HTTP 서버) |
| `test_server_eval.py` | REST·WebSocket으로 카드 전달, 콜백 번호 가림, 전체 시나리오 스모크 |
| `test_multilingual.py` | 언어 파일 빠진 항목, 중국어 판단형 → 한국어 카드(원문·번역), 영어 공지형 답변, 원문 검증, 선생님 카드 번역(학생 답 뒤에), 번역 실패해도 인계, 중국어·영어 숫자·전화번호, 언어 선택 API |
| `test_voice.py` | 음성 데모 경로 (가짜 STT·TTS): 조용하면 턴 없음, 받아쓴 말로 답함, WAV 형식 검사, 음성 꺼짐이면 503 |
| `test_textnorm.py` | 학번·전화번호·학과 약어 정규화 |
