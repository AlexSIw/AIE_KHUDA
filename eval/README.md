# eval — 시나리오 평가

`data/scenarios/`의 시나리오를 학생 시뮬레이터로 돌려 v0.2 지표를 냅니다.

```bash
python -m eval.run                                                   # .env 설정으로 전체
python -m eval.run --policies none,routing_only,scored,all_required  # 질문 정책 비교
python -m eval.run --only J01,M03 -v                                 # 대화 내용까지 출력
python -m eval.run --only Z01,E01 -v                                 # 중국어·영어 시나리오
python -m eval.run --student llm                                     # LLM이 학생 역할 (실제 LLM 필요)
```

결과: `results/<시각>_<백엔드>_<모델>/report.md` (정책별 `summary.json`, `scenarios.jsonl`)

| 파일 | 하는 일 |
| --- | --- |
| `run.py` | 실행·보고서 |
| `student.py` | 학생 시뮬레이터 (대본형 / LLM) |
| `metrics.py` | 지표: 잘못 답함, 결과 정확도, 라우팅 Top-1·Top-3, 채움률, 질문 수, 지연, 언어 안 맞는 글자 |
| `seraph/eval.sbatch` | 세라프 배치 평가 (잡 안에서 vLLM을 띄워 평가) |

보고서에는 "언어별 요약" 표가 있어 한국어·중국어·영어를 따로 봅니다. "언어 안 맞는 글자"는 봇이 통화 언어가 아닌 글자를 말한 경우입니다 (예: 중국어 통화에 한글).

가장 중요한 지표는 **잘못 답함**(판단형인데 결론을 말한 경우)으로, 0이어야 합니다. fake 백엔드로 낸 수치는 모델 성능이 아닙니다.
