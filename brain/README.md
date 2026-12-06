# brain — 대화 두뇌

전화와 무관한 핵심 로직입니다. 웹 채팅, 음성 데모, 평가가 모두 `DialogueManager.handle(text)` 하나만 부릅니다.

| 파일 | 하는 일 |
| --- | --- |
| `dialogue.py` | 상태 머신. 한 턴마다 이해 → 직전 질문 처리 → 답변·질문·라우팅·인계 중 다음 행동 선택 |
| `understand.py` | LLM 이해 단계. 의도·슬롯 값·예/아니오를 JSON으로만 받고, 값이 학생 발화에 실제로 있는지 확인 |
| `slot_policy.py` | 무엇을 물을지: 라우팅 정보량 + 선생님이 다시 물을 확률 − 질문 비용 (정책 4가지) |
| `router.py` | 업무분장표로 담당자 찾기: 업무 범주·학과 조건 + BM25, 유형을 모르면 LLM 재순위 |
| `answer.py` | 공지형·절차형만 근거 문서로 답함. 문서에 없는 날짜·숫자는 거절 |
| `handoff.py` | 인계 카드 (확인됨/미확인, 학생 발화, 봇이 한 말, 근거 발화 ID). `translate_card`: 중국어·영어 카드에 한국어 기계 번역 (서버가 학생에게 답한 뒤 부름) |
| `lang.py` | 통화 언어별 고정 문장 읽기 (한국어는 기존 파일, 중국어·영어는 `data/lang/`). 빠진 항목이 있으면 멈춤 |
| `llm.py` | Ollama 네이티브 / OpenAI 호환 어댑터. JSON 스키마 강제, 실패 시 1회 재시도 |
| `fake_llm.py` | 키워드 규칙 가짜 LLM (테스트·화면 확인용) |
| `catalog.py` | `data/*.yaml` 읽기·검증 |
| `state.py`, `schemas.py` | 통화 상태, LLM 입출력 스키마 |
| `textnorm.py`, `retrieval.py` | 정규화(학번·전화번호 등, 중국어·영어 숫자 포함), BM25 |
| `prompts/` | LLM 시스템 프롬프트 |

지키는 규칙:

- 답해도 되는 범위(`answer_class`)는 LLM이 아니라 `data/inquiry_types.yaml`이 정합니다.
- 판단형 문의에서 봇이 하는 말은 모두 고정 문장입니다 (`data/phrases.yaml`, `data/lang/`). LLM은 할 말을 만들지 않습니다.
- 슬롯 값은 통화 언어와 상관없이 한국어로 저장하고, 중국어·영어 통화는 학생 원문(`quote`)이 발화에 있어야 받습니다.
- LLM 호출이 두 번 실패하면 더 묻지 않고 선생님께 넘깁니다.
