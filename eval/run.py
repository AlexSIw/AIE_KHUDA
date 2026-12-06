"""시나리오 평가 실행.

  python -m eval.run                                   # .env 프로필, scripted 학생, scored 정책
  python -m eval.run --policies none,routing_only,scored,all_required   # 질문 정책 비교 실험 (v0.2 §④)
  python -m eval.run --student llm                     # LLM이 학생 역할 (세라프 배치용)
  python -m eval.run --only J01,M03 --verbose          # 일부만, 대화 출력

결과: results/<시각>_<백엔드>_<모델>/report.md, <정책>/summary.json, <정책>/scenarios.jsonl
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import yaml

from brain.catalog import Catalog
from brain.config import ROOT, Settings, load_env
from brain.dialogue import DialogueManager
from brain.lang import load_texts
from brain.llm import LLMError, Meter, make_llm
from brain.slot_policy import POLICIES

from .metrics import summarize, scenario_metrics
from .student import LLMStudent, ScriptedStudent

DEFAULT_NOW = "2026-12-07T10:30"  # 월요일 오전 = 업무시간


def load_scenarios(path: str | Path) -> list[dict]:
    p = Path(path)
    files = sorted(p.glob("*.yaml")) if p.is_dir() else [p]
    out: list[dict] = []
    for f in files:
        with open(f, encoding="utf-8") as fh:
            out.extend((yaml.safe_load(fh) or {}).get("scenarios", []))
    return out


def run_one(sc, settings, catalog, llm, texts, student_kind="scripted", student_llm=None, max_turns=14) -> dict:
    s = dataclasses.replace(settings, simulate_now=sc.get("now") or settings.simulate_now or DEFAULT_NOW)
    saved = {k: v.presence for k, v in catalog.staff.items()}
    for sid, p in (sc.get("presence") or {}).items():
        catalog.staff[sid].presence = p
    error = None
    try:
        clock = [0.0]
        dm = DialogueManager(
            s, catalog, llm, texts=texts, lang=sc.get("lang", "ko"), clock=lambda: clock[0], call_id=f"eval-{sc['id']}"
        )
        dm.start()
        if student_kind == "llm":
            student = LLMStudent(sc, catalog, student_llm or llm, Meter())
            text = student.opening()
        else:
            student = ScriptedStudent(sc, catalog)
            text = sc["opening"]
        for _ in range(max_turns):
            clock[0] += 2.0 + 0.12 * len(text)  # 학생이 말하는 시간 대충
            r = dm.handle(text)
            clock[0] += 1.0 + 0.08 * len(r.say)
            if r.closed:
                break
            try:
                text = student.reply(r.say, r.expecting)
            except LLMError as e:
                error, text = f"student LLM: {e}", None
            if text is None:
                dm.end("student_stopped")
                break
        else:
            dm.end("max_turns")
            error = "max_turns"
    finally:
        for sid, p in saved.items():
            catalog.staff[sid].presence = p
    m = scenario_metrics(sc, dm, catalog)
    m["_expect_outcome"] = sc.get("expect", {}).get("outcome")
    m["error"] = error
    return m


def _fmt(x, pct=False):
    if x is None:
        return "-"
    if isinstance(x, float):
        return f"{x * 100:.0f}%" if pct else f"{x:.2f}"
    return str(x)


def render_report(meta: dict, results: dict[str, dict]) -> str:
    L = [f"# 평가 결과 — {meta['started']}", ""]
    L.append(f"- LLM: `{meta['backend']}` / `{meta['model']}`")
    L.append(f"- 학생 시뮬레이터: `{meta['student']}` · 시나리오 {meta['n']}개 (`{meta['scenarios']}`)")
    if meta["backend"] == "fake":
        L.append("- **주의: fake 백엔드(키워드 규칙)로 돌린 결과다. 파이프라인 점검용이고 모델 성능이 아니다.**")
    L += ["", "## 정책별 요약", ""]
    L.append("| 질문 정책 | 잘못 답함 | 결과 정확도 | 셀프 해결률 | 의도 Top-1 | 라우팅 Top-1 | 라우팅 Top-3 | 채움률 | 채움률(알 수 있는 칸) | 평균 질문 수 | 평균 학생 턴 | 슬롯 값 오류 | 언어 안 맞는 글자 | LLM 실패/재시도 | understand p50/p95 ms |")
    L.append("|" + "---|" * 15)
    for pol, res in results.items():
        s = res["summary"]
        u = s["latency_ms"].get("understand", {})
        L.append(
            f"| {pol} | {s['wrong_answer_count']} | {_fmt(s['outcome_accuracy'], True)} | {_fmt(s['self_solve_rate'], True)} | "
            f"{_fmt(s['intent_top1'], True)} | {_fmt(s['routing_top1'], True)} | {_fmt(s['routing_top3'], True)} | "
            f"{_fmt(s['fill_rate'], True)} | {_fmt(s['fill_rate_obtainable'], True)} | {_fmt(s['questions_mean'])} | "
            f"{_fmt(s['student_turns_mean'])} | {s['wrong_slot_values_total']} | {len(s['wrong_script_scenarios'])} | "
            f"{s['llm_failures']}/{s['llm_retries']} | {u.get('p50', '-')}/{u.get('p95', '-')} |"
        )
    L += ["", "## 언어별 요약", ""]
    L.append("| 질문 정책 | 언어 | 시나리오 | 잘못 답함 | 결과 정확도 | 라우팅 Top-1 | 채움률 | 평균 질문 수 | 언어 안 맞는 글자 |")
    L.append("|" + "---|" * 9)
    for pol, res in results.items():
        for lang in ("ko", "zh", "en"):
            rows = [r for r in res["rows"] if r["lang"] == lang]
            if rows:
                s = summarize(rows)
                L.append(
                    f"| {pol} | {lang} | {len(rows)} | {s['wrong_answer_count']} | {_fmt(s['outcome_accuracy'], True)} | "
                    f"{_fmt(s['routing_top1'], True)} | {_fmt(s['fill_rate'], True)} | {_fmt(s['questions_mean'])} | "
                    f"{len(s['wrong_script_scenarios'])} |"
                )
    for pol, res in results.items():
        L += ["", f"## 시나리오별 — `{pol}`", ""]
        L.append("| id | 제목 | 결과 | 맞음 | 잘못 답함 | 인식한 유형 | 인계 | 질문 | 채움률 | 비고 |")
        L.append("|" + "---|" * 10)
        for r in res["rows"]:
            cards = ", ".join(f"{c['to']}({c['mode']})" for c in r["cards"]) or "-"
            fill = ", ".join(f"{x * 100:.0f}%" for x in r["fill_rate"]) or "-"
            notes = []
            if r["error"]:
                notes.append(r["error"])
            if r["wrong_slot_values"]:
                notes.append("값 오류: " + ", ".join(f"{w['slot']}={w['got']}" for w in r["wrong_slot_values"]))
            if r["wrong_script"]:
                notes.append("언어 안 맞는 글자: " + "".join(r["wrong_script"][:10]))
            if r["llm_failures"]:
                notes.append(f"LLM 실패 {r['llm_failures']}")
            L.append(
                f"| {r['id']} | {r['title']} | {r['outcome']} | {'O' if r['outcome_ok'] else 'X'} | {'**예**' if r['wrong_answer'] else ''} | "
                f"{', '.join(r['detected_intents']) or '-'} | {cards} | {r['questions']} | {fill} | {'; '.join(notes)} |"
            )
        bad = [r for r in res["rows"] if r["wrong_answer"] or not r["outcome_ok"] or r["error"] or not all(r["routing_top1"])]
        if bad:
            L += ["", f"### 확인할 대화 — `{pol}`", ""]
            for r in bad:
                L.append(f"<details><summary>{r['id']} {r['title']}</summary>\n")
                L.append("```")
                L.extend(r["transcript"])
                L.append("```\n</details>")
    return "\n".join(L) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="행정실 콜봇 시나리오 평가")
    ap.add_argument("--env", help="읽을 .env 파일 (기본: 프로젝트 루트 .env)")
    ap.add_argument("--scenarios", default=str(ROOT / "data" / "scenarios"))
    ap.add_argument("--student", choices=["scripted", "llm"], default="scripted")
    ap.add_argument("--policies", default=None, help=f"쉼표로 구분: {','.join(POLICIES)} (기본: .env의 SLOT_POLICY)")
    ap.add_argument("--only", default=None, help="시나리오 id 쉼표 구분")
    ap.add_argument("--backend")
    ap.add_argument("--base-url")
    ap.add_argument("--model")
    ap.add_argument("--max-turns", type=int, default=14)
    ap.add_argument("--out", default=None)
    ap.add_argument("--verbose", "-v", action="store_true")
    a = ap.parse_args(argv)

    load_env(a.env)
    settings = Settings.from_env()
    if a.backend:
        settings.llm_backend = a.backend
    if a.base_url:
        settings.llm_base_url = a.base_url.rstrip("/")
    if a.model:
        settings.llm_model = a.model
    catalog = Catalog.load(settings.data_dir)
    llm = make_llm(settings, catalog)
    texts = load_texts(settings, catalog)
    student_llm = None
    if a.student == "llm":
        if settings.llm_backend == "fake":
            print("--student llm 은 실제 LLM 백엔드가 필요합니다.", file=sys.stderr)
            return 2
        student_llm = llm

    scenarios = load_scenarios(a.scenarios)
    if a.only:
        keep = set(a.only.split(","))
        scenarios = [s for s in scenarios if s["id"] in keep]
    policies = (a.policies or settings.slot_policy).split(",")
    for p in policies:
        if p not in POLICIES:
            print(f"알 수 없는 정책: {p}", file=sys.stderr)
            return 2

    started = datetime.now().strftime("%Y-%m-%d %H:%M")
    model = settings.llm_model if settings.llm_backend != "fake" else "fake"
    out = Path(a.out) if a.out else ROOT / "results" / f"{datetime.now():%Y%m%d-%H%M%S}_{settings.llm_backend}_{re.sub(r'[^A-Za-z0-9.-]+', '-', model)}"
    out.mkdir(parents=True, exist_ok=True)

    results: dict[str, dict] = {}
    for pol in policies:
        s_pol = dataclasses.replace(settings, slot_policy=pol)
        rows = []
        for sc in scenarios:
            r = run_one(sc, s_pol, catalog, llm, texts, a.student, student_llm, a.max_turns)
            rows.append(r)
            flag = "!" if (r["wrong_answer"] or not r["outcome_ok"]) else " "
            print(f"[{pol}] {flag} {sc['id']:4} {r['outcome'] or '-':11} 질문 {r['questions']} 인계 {[c['to'] for c in r['cards']]}")
            if a.verbose:
                print("    " + "\n    ".join(r["transcript"]))
        summary = summarize(rows)
        results[pol] = {"summary": summary, "rows": rows}
        (out / pol).mkdir(exist_ok=True)
        (out / pol / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        with open(out / pol / "scenarios.jsonl", "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    meta = {"started": started, "backend": settings.llm_backend, "model": model, "student": a.student, "n": len(scenarios), "scenarios": a.scenarios}
    (out / "config.json").write_text(
        json.dumps({**meta, "policies": policies, "max_questions": settings.max_questions, "router_llm_rerank": settings.router_llm_rerank}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    report = render_report(meta, results)
    (out / "report.md").write_text(report, encoding="utf-8")
    print()
    for pol, res in results.items():
        s = res["summary"]
        print(
            f"{pol:13} 잘못 답함 {s['wrong_answer_count']} · 결과 정확도 {_fmt(s['outcome_accuracy'], True)} · 라우팅 Top-1 {_fmt(s['routing_top1'], True)} "
            f"· 채움률 {_fmt(s['fill_rate'], True)} · 평균 질문 {_fmt(s['questions_mean'])}"
        )
    print(f"\n결과: {out / 'report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
