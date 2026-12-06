# 인수인계 — 행정실 AI 전화 연결 프로토타입

2026-12-06 기준. 이 프로젝트를 처음 맡는 사람이 읽을 문서입니다. 실행 방법 자세한 것은 [README](README.md), 파일별 설명은 각 폴더의 README에 있습니다.

## 한 줄 요약

학생 전화를 받아 **답해도 되는 문의(공지·절차)만 근거 문서로 답하고**, 판단이 필요한 문의는 **필요한 정보만 물은 뒤 담당 선생님께 인계 카드로 넘기는** 봇입니다. 지금은 전화 대신 웹 채팅으로 흉내 내고, 데이터는 전부 가상입니다.

## 1. 지금 상태

| 됨 | 아직 안 됨 |
| --- | --- |
| 대화 두뇌 (상태 머신 + LLM 이해 단계) | 실제 모델(Gemma 4 12B)로 돌린 평가 결과 |
| 업무분장표 기반 라우팅, 인계 카드, 콜백 번호 가림 | 실제 업무분장표·규정 (지금은 가상 데이터) |
| 학생 데모 통화 페이지, 선생님 화면 (실시간 카드 알림) | 교환기·전화 연동 |
| 브라우저 음성 데모 (마이크 → STT → 두뇌 → TTS, "잠시만요") | 실제 STT·TTS 모델로 들어 본 것, 지연·GPU 메모리 측정 |
| 한국어·중국어·영어 통화 (모델 하나) | 중국어·영어 문장 원어민 검토 |
| 시나리오 평가 42개, 질문 정책 비교, pytest 51개 | 관리자 콘솔, 실제 학생 말투 데이터 |

## 2. 처음 30분

GPU 없이 흐름부터 봅니다.

```bash
git clone https://github.com/AlexSIw/aie_khuda
cd aie_khuda
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp deploy/.env.fake.example .env   # Windows: copy deploy\.env.fake.example .env
pytest                              # 51개 통과해야 함
uvicorn server.main:app --port 8000
```

- http://localhost:8000/teacher 에서 선생님(예: 이서준)을 고르고
- http://localhost:8000/ 에서 **새 통화** → 예시 문장 버튼을 눌러 봅니다. 오른쪽 패널에 봇이 파악한 것(슬롯, 라우팅, LLM 호출)이 보입니다.
- 언어 목록을 中文/English로 바꿔서도 한 번 해 보세요. 선생님 카드는 한국어로 뜹니다.

실제 모델로 돌릴 때는 `deploy/.env.local.example`(Ollama + `gemma4:12b`)을 `.env`로 씁니다. README의 "실행 (집 PC + Ollama)" 참고.

## 3. 어떻게 동작하나

### 한 턴의 흐름 (`brain/dialogue.py` `handle()`)

1. 학생 발화를 기록하고, 전화번호와 "선생님 연결해 주세요" 같은 표현을 코드로 먼저 찾습니다.
2. **이해 단계** (`understand.py`): LLM이 JSON만 냅니다 — 문의 유형, 슬롯 값, 예/아니오, 연결 요청. 할 말은 만들지 않습니다.
3. **검증**: 슬롯 값의 근거 발화가 실제 학생 발화에 있는지 코드가 확인하고, 없으면 버립니다.
4. 봇이 직전에 물은 것(질문·제안·선택지·콜백 번호)에 대한 답을 처리합니다.
5. **다음 행동** (`_advance()`), 문의마다 이 순서로:
   - A. 공지형·절차형이면 근거 문서로 답함 (`answer.py`). 문서에 없는 날짜·숫자가 나오면 코드가 거절
   - B. "선생님 확인이 필요해요" 안내 (판단형·민감, 문의마다 한 번)
   - C. 빈칸 질문 (`slot_policy.py`, 최대 `MAX_QUESTIONS`개)
   - D. 라우팅 (`router.py`) → 애매하면 한 번 되묻기 → 업무시간이면 연결, 아니면 콜백 번호 받기 → 인계 카드 (`handoff.py`)
   - E. 마무리 인사

### 지키는 규칙 (바꾸기 전에 팀과 상의)

- **답해도 되는 범위는 LLM이 아니라 `data/inquiry_types.yaml`의 `answer_class`가 정합니다.** 판단형인데 결론을 말하면 "잘못 답함"이고, 이 지표는 0이어야 합니다.
- **판단형 문의에서 봇이 하는 말은 전부 고정 문장**입니다 (`data/phrases.yaml`, `data/lang/`).
- LLM 호출이 두 번 실패하면 더 묻지 않고 지금 아는 것으로 인계합니다.
- 유형을 모르는 문의는 LLM 재순위가 없거나 애매하면 일반 민원 담당으로 갑니다.

### 언어

- 통화 시작 때 언어를 고릅니다 (`POST /api/calls {"lang": "zh"}`). 실제 전화에서는 ARS 첫 메뉴가 이 자리입니다.
- 세 언어 모두 **같은 모델 하나**가 처리합니다. 언어별 모델 설정은 일부러 만들지 않았습니다.
- 슬롯 값은 언제나 **한국어로 저장**하고, 중국어·영어 통화는 학생 원문(`quote`)을 같이 남깁니다. 원문이 실제 발화에 없으면 값을 버립니다.
- 선생님 카드는 한국어입니다. 언어 배지 + 학생 발화·봇 말 밑에 한국어 기계 번역 (학생에게 답한 뒤 서버가 LLM 1회 호출, 실패해도 인계는 됨).

### 음성 데모

- 두뇌는 그대로 두고 앞뒤에 붙였습니다: 브라우저가 말 끝(0.6초 조용)을 감지해 16kHz WAV를 보내면 → 서버가 faster-whisper로 받아쓰고 → 텍스트 턴과 같은 처리 → 답을 TTS(한국어·영어 Supertonic, 중국어 Piper)로 읽어 돌려줍니다. 코드는 `server/voice.py`, `web/voice.js`.
- 모델은 전부 이 PC에서 돕니다. TTS는 CPU라 GPU는 Gemma·Whisper가 씁니다.
- 실시간성: 봇 목소리가 1초 안에 준비되지 않으면 "네, 잠시만요"를 먼저 틀고, 카드 번역은 학생 답 뒤로 미뤘습니다. 턴마다 STT·두뇌·TTS 시간이 화면에 찍힙니다.
- 봇이 말하는 동안은 듣지 않습니다 (말 끊기 없음).

### 데이터 = 설정

담당자·업무분장·문의 유형·근거 문서는 모두 `data/*.yaml`입니다. 실제 업무분장표가 오면 **코드 수정 없이 이 파일들만** 바꿉니다. 서버가 켜질 때 파일 사이 참조와 언어 파일의 빠진 항목을 검사하고, 틀리면 켜지지 않습니다.

## 4. 이런 걸 바꾸려면

| 하려는 일 | 고칠 곳 |
| --- | --- |
| 담당자·내선 바꾸기 | `data/staff.yaml` (영문 이름 `name_en`도) |
| 업무 담당 바꾸기 | `data/duty.yaml` |
| 새 문의 유형 | `data/inquiry_types.yaml` + `data/lang/zh.yaml`·`en.yaml`의 `inquiry_types` + 시나리오 하나 |
| 봇 문장 고치기 | `data/phrases.yaml` (한국어), `data/lang/*.yaml` (중국어·영어) — 세 곳 모두 같은 키 |
| 새로 물을 칸 | `data/slots.yaml` + `data/lang/*.yaml`의 `slots` |
| 답변 근거 문서 | `data/knowledge.yaml` |
| 무엇을 물을지 | `.env`의 `SLOT_POLICY` (`none`/`routing_only`/`scored`/`all_required`), 점수는 `brain/slot_policy.py` |
| LLM 지시문 | `brain/prompts/*.md` |
| 모델·백엔드 | `.env`의 `LLM_BACKEND`, `LLM_MODEL`, `LLM_BASE_URL` (`deploy/` 프로필 참고) |
| 음성 모델 | `.env`의 `VOICE`, `STT_MODEL`, `STT_DEVICE`, `TTS_ZH_VOICE`. 한국어·영어 목소리는 `server/voice.py`의 `SUPERTONIC_VOICE` |
| 말 끝 감지 민감도 | `web/voice.js`의 `VAD` (조용한 시간 0.6초, 문턱 등) |
| "잠시만요" 문장 | `data/phrases.yaml`·`data/lang/*.yaml`의 `wait` |
| 새 언어 추가 | `brain/lang.py`의 `LANGS`, `data/lang/<언어>.yaml`, `brain/state.py`의 `lang` 타입, `understand.py`의 `LANG_NAMES`, `answer.py`의 `ANSWER_LANG`, `textnorm.py`(예/아니오·숫자·`wrong_script_letters`), `web/call.js`·`teacher.js`, `eval/student.py`의 `CANNED` |

바꾼 뒤에는 `pytest`와 `python -m eval.run`을 돌립니다.

## 5. 평가와 지금 수치

```bash
python -m eval.run                       # .env 설정으로 시나리오 42개
python -m eval.run --only J01,Z03 -v     # 대화 내용까지
```

시나리오(`data/scenarios/`): N 공지형 6, P 절차형 4, J 판단형 11, S 민감 3, M 한 통화 두 문의 3, H 선생님 연결 요청 2, U 범위 밖 1, Z 중국어 6, E 영어 6.

fake 백엔드(`deploy/.env.fake.example`) 수치: 잘못 답함 0, 결과 정확도 100%, 라우팅 Top-1 100%, 채움률 58%, 평균 질문 1.24. **이건 키워드 규칙으로 파이프라인을 점검한 것이지 모델 성능이 아닙니다.** 실제 모델 수치는 아직 없습니다.

## 6. 할 일 (우선순위 순)

1. **실제 모델 평가**: 집 PC에서 `gemma4:12b`로 `python -m eval.run`. 볼 것: 잘못 답함 0인지, 보고서의 "언어별 요약"에서 중국어·영어가 한국어보다 크게 떨어지는지, understand 지연.
   - 중국어·영어가 약하면 그때 언어별 모델 선택을 검토합니다 (지금은 일부러 안 만듦).
   - 비교 기준: Qwen3-8B AWQ (`deploy/.env.demo.example` 또는 세라프 `eval/seraph/eval.sbatch`).
2. **음성 데모를 집 PC에서** (README "음성 데모"): 턴마다 찍히는 지연, `nvidia-smi`로 GPU 메모리(Gemma + Whisper), Supertonic이 날짜·내선 번호를 제대로 읽는지, 중국어 목소리가 영문 이름을 어떻게 읽는지 확인.
3. **중국어·영어 문장 원어민 검토**: `data/lang/zh.yaml`, `en.yaml`은 초안입니다.
4. **실제 데이터로 교체**: 행정실 업무분장표, 담당자, 규정 문구를 `data/`에 넣고 시나리오 기대값도 맞춥니다.
5. **결정 필요**:
   - 중국어·영어 통화를 누가 받나? 지금은 한국어와 같은 담당 선생님께 배지만 붙여서 갑니다.
   - 번역 검토는 누가 하나?
6. 세라프 배치: `eval/seraph/eval.sbatch`의 파티션명(`<moana 파티션명>`) 채우기.
7. 실제 학생 말투: 시나리오는 직접 쓴 것이라 실제와 다를 수 있습니다. `--student llm`으로 LLM 학생 시뮬레이터도 돌려 보기.
8. 다음 단계: 교환기 연동(이때 말 끝 감지를 서버로, 봇 말 끊기), 관리자 콘솔. 라우팅이 실제 업무분장에서 BM25로 부족하면 임베딩(bge-m3).

## 7. 알아 둘 것

- **업무시간 밖이면 전부 콜백**: 평일 09:00~18:00 밖에서 시험하면 "연결" 대신 콜백만 나옵니다. `.env`에 `SIMULATE_NOW=2026-12-07T10:30`.
- **fake + 재순위**: fake 백엔드에서 `ROUTER_LLM_RERANK`를 기본값(`unknown_only`)으로 두면 U01(기숙사 문의)이 증명서 담당으로 갑니다. fake 재순위가 키워드로 흉내 내서 그렇고, fake 프로필은 `off`라 괜찮습니다.
- **마이크는 localhost에서만**: 음성 데모는 http://localhost:8000 으로 열어야 마이크가 켜집니다 (다른 PC에서 IP로 열면 안 됨, https 필요).
- **선생님 카드가 몇 초 늦게 뜸 (중국어·영어)**: 번역이 학생 답 뒤에 돌기 때문입니다. 학생 쪽 화면의 "[모의 연결]"은 바로 뜹니다.
- **fake는 과목명을 원문 그대로 저장**: 중국어 통화에서 과목명이 `数据结构` 그대로 카드에 들어갑니다. 실제 모델은 프롬프트에 따라 한국어로 옮겨야 하고, 그게 되는지 평가 때 확인합니다.
- **학생 정보**: 실제 학생 통화는 `.env.local` 프로필(집 PC, 로컬 모델)에서만 합니다. `.env.demo`(외부 API)는 합성 시나리오 전용입니다. 통화 기록은 `RETENTION_DAYS`가 지나면 서버 시작 때 지워지고, 콜백 번호 전체 보기는 감사 기록이 남습니다.
- `OLLAMA_NUM_CTX=8192`면 충분합니다 (가장 긴 프롬프트 약 3천 자).
- v0.2 설계 문서와 다르게 한 것(임베딩 없음, SQLite, HTML+JS 등)과 이유는 README의 "v0.2 문서와 다르게 한 것"에 있습니다.

## 8. 이력

- [PR #1](https://github.com/AlexSIw/AIE_KHUDA/pull/1): 저장소의 이전 내용(wordle-api)을 이 프로토타입으로 교체
- 이후: 폴더별 README, 집 PC 실행 방법, 중국어·영어 통화, 인수인계 문서, 브라우저 음성 데모 (`git log`로 확인)
