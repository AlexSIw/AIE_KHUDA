# 행정실 AI 전화 연결 — 프로토타입

학생 문의를 받아 **답해도 되는 것만 답하고**, 판단이 필요한 문의는 **필요한 정보만 물은 뒤 담당 선생님께 인계 카드로 넘기는** 봇입니다 (v0.2 봇 우선 구조).

**전화와 연결되어 있지 않습니다.** 통화는 웹 채팅이나 브라우저 마이크(음성 데모)로 흉내 내고, "연결"은 모의 연결입니다. 교환기 연동은 다음 단계입니다.

처음 맡는 사람은 [HANDOFF.md](HANDOFF.md)부터 읽으세요 (지금 상태, 동작 방식, 할 일).

**데이터는 전부 가상입니다.** 담당자·내선·업무분장·규정 문구(`data/`)는 만든 예시이고, 실제 업무분장표로 바꿔 써야 합니다.

## 구조

```
brain/      대화 두뇌 (전화와 무관: handle(text) → 응답)
  dialogue.py     상태 머신. 다음 행동을 고른다
  understand.py   LLM 이해 단계 (JSON만 출력, 할 말은 만들지 않음) + 근거 발화 검증
  slot_policy.py  무엇을 물을지: 라우팅 정보량 + 선생님이 다시 물을 확률 − 질문 비용
  router.py       업무분장표 = 라우팅 DB. 업무 범주·학과 조건 + BM25 → (유형 모를 때) LLM 재순위
  answer.py       공지형·절차형만 근거 문서로 답함. 문서에 없는 날짜·숫자는 코드가 거절
  handoff.py      인계 카드 (확인됨/미확인, 학생 발화, 봇이 한 말, 근거 발화 ID)
  lang.py         통화 언어별 고정 문장 (한국어·중국어·영어)
  llm.py          Ollama(네이티브) / OpenAI 호환(vLLM·외부 API) 어댑터, JSON 스키마 강제 + 1회 재시도
  fake_llm.py     키워드 규칙 가짜 LLM (테스트·화면 확인용)
server/     FastAPI + SQLite + WebSocket, 음성 데모의 STT·TTS(voice.py)
web/        학생 데모 통화 페이지(/, 텍스트·음성), 선생님 화면(/teacher)
data/       업무분장·문의 유형·슬롯·근거 문서·고정 문장(phrases.yaml, lang/)·평가 시나리오 42개
eval/       시나리오 평가 (학생 시뮬레이터, 지표, 정책 비교), seraph/eval.sbatch
```

판단형 문의에서 봇이 하는 말은 모두 고정 문장입니다 (한국어 `data/phrases.yaml`, 중국어·영어 `data/lang/`). 답해도 되는 범위(`answer_class`)는 LLM이 아니라 `data/inquiry_types.yaml`이 정합니다.

## 실행 (집 PC + Ollama)

필요한 것: Python 3.11 이상, Git, Ollama (모델을 받아 두고 실행 중인 상태)

**1. 코드 받고 설치**

```bash
git clone https://github.com/AlexSIw/aie_khuda
cd aie_khuda
python -m venv .venv
```

가상환경 켜기 — Windows: `.venv\Scripts\activate` / Linux·Mac: `source .venv/bin/activate`

```bash
pip install -e ".[dev]"
```

**2. 설정 파일 만들기**

Windows: `copy deploy\.env.local.example .env` / Linux·Mac: `cp deploy/.env.local.example .env`

**3. 모델 이름 맞추기**

`ollama list`에 보이는 이름(예: `gemma4:12b`)을 `.env`의 `LLM_MODEL=`에 그대로 넣습니다. 모델이 없으면 `ollama pull gemma4:12b`.

**4. 봇 켜기**

```bash
uvicorn server.main:app --port 8000
```

브라우저 탭 두 개를 엽니다.

- http://localhost:8000/teacher — 위쪽 목록에서 선생님 선택 (예: 이서준)
- http://localhost:8000/ — **새 통화**를 누르고 학생처럼 입력 (예시 문장 버튼도 있음)

인계 카드는 선생님 탭에 바로 뜹니다.

**5. 실제 모델로 시나리오 42개 평가** (한국어 30 + 중국어·영어 12)

```bash
python -m eval.run
```

**막힐 때**

- "연결해 드릴게요" 없이 전부 콜백만 나옴: 평일 09:00~18:00 밖이라 그렇습니다. `.env`에 `SIMULATE_NOW=2026-12-07T10:30`을 넣으면 평일 오전으로 시험할 수 있습니다.
- 첫 응답만 느림: 모델을 VRAM에 올리는 중입니다. `OLLAMA_KEEP_ALIVE=30m`이 계속 올려 둡니다.
- 매번 느림: 모델이 생각(thinking)을 출력하는 중일 수 있습니다. `.env`에 `OLLAMA_THINK=false`.
- `connection refused`: Ollama가 꺼져 있습니다. Ollama 앱을 켜거나 `ollama serve`.
- `OLLAMA_NUM_CTX=8192`는 그대로 두면 됩니다. 가장 긴 프롬프트가 약 3천 자라 충분하고, 늘리면 VRAM만 더 씁니다.

### GPU 없이 (fake)

2단계에서 `deploy/.env.fake.example`을 `.env`로 복사하면 키워드 규칙 가짜 LLM으로 화면과 흐름만 확인할 수 있습니다. fake의 평가 수치는 모델 성능이 아닙니다.

## 평가

```bash
python -m eval.run                                              # .env 설정으로 42개 시나리오
python -m eval.run --policies none,routing_only,scored,all_required   # 질문 정책 비교
python -m eval.run --only J01,M03 -v                            # 대화 내용까지 출력
```

결과는 `results/<시각>_<백엔드>_<모델>/report.md`에 저장됩니다. 핵심 지표: 잘못 답함(판단형인데 결론을 말함, 0이어야 함), 결과 정확도, 라우팅 Top-1, 채움률, 평균 질문 수, 지연.

세라프 배치 평가: `mkdir -p logs && MODEL=Qwen/Qwen3-8B-AWQ sbatch eval/seraph/eval.sbatch` (파티션명은 채워 넣기).

테스트: `pytest` (fake 백엔드, GPU·네트워크 불필요).

## 언어 (한국어·중국어·영어)

통화를 시작할 때 언어를 고릅니다. 데모 페이지에서는 **새 통화** 옆 목록이고, 실제 전화에서는 ARS 첫 메뉴("中文请按2, for English press 3")가 이 자리에 들어갑니다. API로는 `POST /api/calls {"lang": "zh"}` (`ko`·`zh`·`en`, 기본 `ko`)입니다.

- **모델은 하나**: 세 언어 모두 같은 모델(Gemma 4 12B)이 처리합니다. 언어별 모델 설정은 없습니다.
- **봇이 하는 말**: 중국어·영어 고정 문장은 `data/lang/zh.yaml`, `data/lang/en.yaml`에 있습니다. **초안이라 원어민 검토가 필요합니다.** 한국어에 있는 항목이 하나라도 빠지면 서버가 켜지지 않습니다.
- **모은 정보는 한국어로**: "计算机系 22级"이라고 해도 슬롯 값은 `컴퓨터공학과`, `2022`로 저장하고, 학생이 한 말 원문을 같이 남깁니다. 원문이 실제 학생 발화에 없으면 값을 버립니다.
- **선생님 카드는 한국어**: 카드에 언어 배지가 붙고, 학생 발화와 봇이 한 말 밑에 한국어 기계 번역이 달립니다 (학생에게 답한 뒤 서버가 LLM 1회 호출, 카드는 그만큼 늦게 뜸). 번역이 실패해도 인계는 됩니다.
- **답변**: 공지형·절차형은 한국어 근거 문서를 보고 학생의 언어로 답합니다. 문서에 없는 날짜·숫자 검사는 `3月2日`, `March 2` 같은 형식도 읽습니다.
- 중국어·영어 통화도 같은 담당 선생님께 갑니다 (따로 받는 사람 없음).

## 음성 데모 (브라우저 마이크)

학생 쪽 페이지에서 **음성**을 켜면 마이크로 말하고 봇 목소리를 듣습니다. 받아쓰기(STT)와 읽어 주기(TTS)는 모두 이 PC의 서버에서 돌고, 소리를 밖으로 보내지 않습니다.

```
마이크 → 말 끝 감지 (브라우저, 0.6초 조용하면 끝) → 16kHz WAV
  → STT: faster-whisper, 통화 언어 고정 (GPU)               POST /api/calls/{id}/voice
  → 대화 두뇌 (텍스트 통화와 똑같음)
  → TTS: 한국어·영어 Supertonic, 중국어 Piper (둘 다 CPU)    POST /api/tts
  → 재생. 봇이 말하는 동안은 듣지 않음
```

**켜는 법** (위 실행 1~4단계를 마친 뒤)

```bash
pip install -e ".[voice]"
python -m piper_tts.download_voices zh_CN-huayan-medium --download-dir voices
```

`.env`에 `VOICE=on`을 넣고 서버를 다시 켭니다. 처음 켤 때 Whisper(`large-v3-turbo`)와 Supertonic 모델을 내려받느라 몇 분 걸립니다. 브라우저는 꼭 **http://localhost:8000** 으로 엽니다 (마이크는 localhost나 https에서만 켜짐). **음성**에 체크 → **새 통화**.

**지연 (실시간성)**

턴마다 `받아쓰기 · 두뇌 · 음성 합성 → 말 끝에서 봇 목소리까지`가 찍힙니다. 학생이 실제로 기다리는 시간은 여기에 말 끝 판단 0.6초를 더한 것입니다.

- 가장 큰 지연은 **두뇌(Gemma)** 일 가능성이 큽니다 (턴마다 LLM 1~2회). STT·TTS는 합쳐서 1초 안쪽이 목표입니다.
- 봇 목소리가 1초 안에 준비되지 않으면 "네, 잠시만요"를 먼저 들려줍니다 (`data/phrases.yaml`의 `wait`, 통화 시작 때 미리 만들어 둔 소리).
- 중국어·영어 통화의 카드 번역은 학생에게 답한 **뒤** 따로 돌아서, 학생은 번역을 기다리지 않습니다.
- GPU 메모리: Gemma 4 12B와 Whisper가 12GB에 같이 올라갑니다. `nvidia-smi`로 보고, 모자라서 두뇌가 느려지면 `STT_DEVICE=cpu`나 작은 `STT_MODEL`(예: `small`)로 바꿔 비교합니다. TTS는 CPU라 GPU를 쓰지 않습니다.
- 두뇌가 매 턴 몇 초씩 걸리면 `OLLAMA_THINK=false`부터 확인합니다.

**들어 보고 확인할 것** (이 저장소에서는 실제 모델로 들어 보지 못했습니다)

- Supertonic이 날짜·내선 번호(`2027년 1월 4일`, `내선 2102`)를 제대로 읽는지
- 중국어 Piper 목소리가 선생님 영문 이름(`Han Jiho`)을 어떻게 읽는지
- 말 끝 감지가 너무 빨리 끊거나 늦게 끊는지 (`web/voice.js`의 `VAD` 값)

## 모델 선택

- 기본값: 집 PC에서 이미 쓰고 있는 Gemma 4 12B (Ollama). 4bit 가중치 약 7~8GB + KV 캐시 8K가 12GB에 들어갑니다.
- 비교 기준: v0.2의 Qwen3-8B AWQ (vLLM, `deploy/.env.demo.example`).
- 최종 선택은 같은 시나리오 평가의 "잘못 답함 0" + 지연으로 정합니다. 보고서의 "언어별 요약"으로 중국어·영어도 따로 봅니다. 아직 실제 모델로 돌린 결과는 없습니다.

## v0.2 문서와 다르게 한 것

- **bge-m3 임베딩 없음**: 라우팅은 BM25 + LLM 재순위입니다. 업무가 8개뿐이라 임베딩 없이 평가해 보고, 실제 업무분장표에서 부족하면 넣습니다.
- **Ollama 네이티브 어댑터 추가**: 문서는 OpenAI 호환 클라이언트 하나였지만, Ollama의 `/v1`은 요청마다 `num_ctx`·`keep_alive`·thinking을 못 넘겨서 따로 두었습니다. vLLM·외부 API는 OpenAI 호환 어댑터를 씁니다.
- **PostgreSQL·Redis 대신 SQLite + 프로세스 안 이벤트 버스**, **React 대신 HTML+JS**: 프로토타입 한 대 실행용.
- 전화(교환기)·관리자 콘솔은 아직 없습니다. 음성은 브라우저 데모뿐입니다.

## 한계

- 실제 LLM으로 평가하지 않았습니다 (이 저장소의 수치는 fake 백엔드).
- 시나리오 42개는 직접 만든 것이라 실제 학생 말투와 다를 수 있습니다. `--student llm`으로 LLM 학생 시뮬레이터도 돌릴 수 있습니다.
- 통화 기록은 `RETENTION_DAYS`가 지나면 서버 시작 시 삭제됩니다. 실제 학생 정보는 로컬 프로필에서만 다룹니다.
