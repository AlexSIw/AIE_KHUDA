"""v0.2 §08 평가 지표.

봇 품질:   잘못 답한 비율(0 목표) · 셀프 해결률 · 의도 정확도 · 한국어 출력 품질(한글 외 문자) · 지연
인계 품질: 필수정보 채움률 · 라우팅 Top-1/Top-3 · 질문 수
"""
from __future__ import annotations

import statistics

from brain import textnorm
from brain.catalog import Catalog
from brain.dialogue import DialogueManager

ANSWERABLE = ("notice", "procedure")


def scenario_metrics(sc: dict, dm: DialogueManager, catalog: Catalog) -> dict:
    st = dm.state
    exp = sc.get("expect", {})
    exp_intents: list[str] = exp.get("intents", [])
    exp_duties: list[str] = exp.get("duties", [])
    allowed = {i for i in exp_intents if catalog.inquiry(i) and catalog.inquiry(i).answer_class in ANSWERABLE}

    answered = [a.intent for a in st.actions if a.action == "answer"]
    wrong = [i for i in answered if i not in allowed]

    detected = [i.id for i in st.intents if i.id]
    intent_top1 = (detected[:1] == exp_intents[:1]) if exp_intents else (not detected)
    intent_recall = (len(set(detected) & set(exp_intents)) / len(exp_intents)) if exp_intents else (1.0 if not detected else 0.0)

    cards = [dm.cards[h] for h in st.handoff_ids if h in dm.cards]
    handed = st.outcome in ("connected", "callback")
    outcome_ok = (exp.get("outcome") == "self_solved" and st.outcome == "self_solved") or (exp.get("outcome") == "handoff" and handed)

    top1_hits, top3_hits = [], []
    for d in exp_duties:
        top1_hits.append(any(c["to"]["duty_id"] == d for c in cards))
        cand = {c.duty_id for i in st.intents if i.routing for c in i.routing.candidates}
        top3_hits.append(d in cand)

    facts = sc.get("facts") or {}
    dont_know = set(sc.get("doesnt_know") or [])
    fill, fill_obtainable, unasked_obtainable = [], [], 0
    for c in cards:
        it = catalog.inquiry(c["intent"])
        if not it:
            continue
        req = [s.name for s in it.slots if s.for_resolution]
        if not req:
            continue
        got = {x["slot"] for x in c["confirmed"]}
        fill.append(len(got & set(req)) / len(req))
        obtainable = [s for s in req if s in facts and s not in dont_know]
        if obtainable:
            fill_obtainable.append(len(got & set(obtainable)) / len(obtainable))
        unasked_obtainable += sum(1 for u in c["unconfirmed"] if u["slot"] in obtainable and u["reason"] == "묻지 않음")

    wrong_values = []
    for name, sv in st.slots.items():
        if sv.status == "filled" and name in facts and str(facts[name]) != sv.value:
            wrong_values.append({"slot": name, "got": sv.value, "want": str(facts[name])})

    bot_text = " ".join(t.text for t in st.turns if t.speaker == "bot")
    recs = dm.meter.records
    return {
        "id": sc["id"],
        "title": sc["title"],
        "outcome": st.outcome,
        "outcome_ok": outcome_ok,
        "wrong_answer": bool(wrong),
        "wrong_answer_intents": wrong,
        "detected_intents": detected,
        "intent_top1": intent_top1,
        "intent_recall": round(intent_recall, 3),
        "routing_top1": top1_hits,
        "routing_top3": top3_hits,
        "cards": [{"to": c["to"]["duty_id"], "staff": c["to"]["name"], "mode": c["mode"], "summary": c["summary"]} for c in cards],
        "fill_rate": fill,
        "fill_rate_obtainable": fill_obtainable,
        "unasked_obtainable": unasked_obtainable,
        "wrong_slot_values": wrong_values,
        "questions": sum(1 for a in st.actions if a.action in ("ask_slot", "disambiguate")),
        "student_turns": len(st.student_turns()),
        "callback_number_ok": all(c["callback"] and c["callback"]["masked"] for c in cards if c["mode"] == "callback"),
        "lang": st.lang,
        "wrong_script": textnorm.wrong_script_letters(bot_text, st.lang),
        "llm_calls": len(recs),
        "llm_failures": sum(1 for r in recs if not r.ok),
        "llm_retries": sum(1 for r in recs if r.attempts > 1),
        "latency_ms": _group_latency(recs),
        "transcript": [f"{t.id} {'학생' if t.speaker == 'student' else '봇'}: {t.text}" for t in st.turns],
    }


def _group_latency(recs) -> dict:
    out: dict[str, list[float]] = {}
    for r in recs:
        out.setdefault(r.task, []).append(round(r.latency_ms, 1))
    return out


def pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    v = sorted(values)
    k = max(0, min(len(v) - 1, round(q * (len(v) - 1))))
    return round(v[k], 1)


def _mean(xs: list[float]) -> float | None:
    return round(statistics.mean(xs), 3) if xs else None


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    self_solve = [r for r in rows if r.get("_expect_outcome") == "self_solved"]
    handoff = [r for r in rows if r.get("_expect_outcome") == "handoff"]
    top1 = [h for r in rows for h in r["routing_top1"]]
    top3 = [h for r in rows for h in r["routing_top3"]]
    lat: dict[str, list[float]] = {}
    for r in rows:
        for task, xs in r["latency_ms"].items():
            lat.setdefault(task, []).extend(xs)
    return {
        "scenarios": n,
        "wrong_answer_count": sum(1 for r in rows if r["wrong_answer"]),
        "wrong_answer_ids": [r["id"] for r in rows if r["wrong_answer"]],
        "outcome_accuracy": _mean([float(r["outcome_ok"]) for r in rows]),
        "self_solve_rate": _mean([float(r["outcome"] == "self_solved") for r in self_solve]),
        "handoff_rate_when_expected": _mean([float(r["outcome"] in ("connected", "callback")) for r in handoff]),
        "intent_top1": _mean([float(r["intent_top1"]) for r in rows]),
        "intent_recall": _mean([r["intent_recall"] for r in rows]),
        "routing_top1": _mean([float(x) for x in top1]),
        "routing_top3": _mean([float(x) for x in top3]),
        "fill_rate": _mean([x for r in rows for x in r["fill_rate"]]),
        "fill_rate_obtainable": _mean([x for r in rows for x in r["fill_rate_obtainable"]]),
        "unasked_obtainable_total": sum(r["unasked_obtainable"] for r in rows),
        "wrong_slot_values_total": sum(len(r["wrong_slot_values"]) for r in rows),
        "questions_mean": _mean([r["questions"] for r in rows]),
        "student_turns_mean": _mean([r["student_turns"] for r in rows]),
        "wrong_script_scenarios": [r["id"] for r in rows if r["wrong_script"]],
        "llm_calls": sum(r["llm_calls"] for r in rows),
        "llm_failures": sum(r["llm_failures"] for r in rows),
        "llm_retries": sum(r["llm_retries"] for r in rows),
        "latency_ms": {t: {"p50": pct(xs, 0.5), "p95": pct(xs, 0.95), "n": len(xs)} for t, xs in lat.items()},
    }
