"""FastAPI 앱.

  /            학생 데모 통화 페이지 (텍스트 채팅으로 통화를 흉내 냄 — 전화 미연동)
  /teacher     선생님 화면 (인계 카드 팝업 · 콜백 대기함 · 피드백)
  /api/...     REST (음성 데모: /api/calls/{id}/voice, /api/tts — VOICE=on일 때)
  /ws/teacher  인계 이벤트 (handoff.incoming, presence.update)

실행: uvicorn server.main:app --reload
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from brain.catalog import Catalog
from brain.config import ROOT, Settings, load_env
from brain.dialogue import DialogueManager
from brain.handoff import translate_card
from brain.lang import LANGS, load_texts
from brain.llm import LLMClient, make_llm
from brain.state import CallState

from .events import EventBus
from .store import Store

WEB = ROOT / "web"
log = logging.getLogger("uvicorn.error")
PRESENCES = ("재실", "통화중", "부재")


class TurnIn(BaseModel):
    text: str


class StartIn(BaseModel):
    lang: str = "ko"


class TtsIn(BaseModel):
    text: str
    lang: str = "ko"


class PresenceIn(BaseModel):
    presence: str


class DoneIn(BaseModel):
    staff_id: str | None = None
    note: str = ""
    save_as_knowledge: bool = False


class FeedbackIn(BaseModel):
    routing_correct: bool | None = None
    missing_slots: list[str] = []
    note: str = ""


class RevealIn(BaseModel):
    staff_id: str | None = None


def create_app(
    settings: Settings | None = None, catalog: Catalog | None = None, llm: LLMClient | None = None, voice=None
) -> FastAPI:
    if settings is None:
        load_env()
        settings = Settings.from_env()
    catalog = catalog or Catalog.load(settings.data_dir)
    llm = llm or make_llm(settings, catalog)
    texts = load_texts(settings, catalog)
    if voice is None and settings.voice:
        from .voice import Voice

        log.info("음성 모델 불러오는 중 (STT %s/%s, TTS Supertonic·Piper)…", settings.stt_model, settings.stt_device)
        voice = Voice(settings)
    store = Store(settings.db_path)
    for sid, p in store.presences().items():
        if sid in catalog.staff:
            catalog.staff[sid].presence = p
    bus = EventBus()
    calls: dict[str, DialogueManager] = {}
    call_locks: dict[str, threading.Lock] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        bus.loop = asyncio.get_running_loop()
        purged = store.purge_older_than(settings.retention_days)
        model = settings.llm_model if settings.llm_backend != "fake" else "-"
        log.info("LLM 백엔드=%s 모델=%s 슬롯정책=%s DB=%s (보존기간 지난 통화 %d건 삭제)",
                 settings.llm_backend, model, settings.slot_policy, settings.db_path, purged)
        yield

    app = FastAPI(title="행정실 AI 전화 연결 — 프로토타입", lifespan=lifespan)
    app.state.settings, app.state.catalog, app.state.store, app.state.bus = settings, catalog, store, bus
    app.mount("/static", StaticFiles(directory=WEB), name="static")

    def deliver(card: dict, callback_full: str | None, translate: bool) -> None:
        try:
            if translate:
                translate_card(card, llm)  # 선생님은 한국어로 읽는다
        finally:
            store.add_handoff(card, callback_full)
            bus.publish("handoff.incoming", {"card": card})

    def on_event(kind: str, payload: dict) -> None:
        if kind == "handoff.incoming":
            card, full = payload["card"], payload.get("callback_full")
            if card["lang"] == "ko":
                deliver(card, full, translate=False)
            else:
                # 번역(LLM 1회, 수 초)은 학생 답을 막지 않게 따로 돌리고, 끝나면 선생님께 보낸다.
                threading.Thread(target=deliver, args=(card, full, True), daemon=True).start()
        else:
            bus.publish(kind, payload)

    def get_dm(call_id: str) -> DialogueManager:
        dm = calls.get(call_id)
        if dm:
            return dm
        raw = store.load_state_json(call_id)
        if not raw:
            raise HTTPException(404, "통화를 찾을 수 없습니다")
        state = CallState.model_validate_json(raw)
        dm = DialogueManager(settings, catalog, llm, texts=texts, on_event=on_event, state=state)
        for h in store.list_handoffs():
            if h["card"]["call_id"] == call_id:
                dm.cards[h["card"]["id"]] = h["card"]
        calls[call_id] = dm
        return dm

    # ---- 페이지 ------------------------------------------------------------
    @app.get("/")
    def call_page():
        return FileResponse(WEB / "call.html")

    @app.get("/teacher")
    def teacher_page():
        return FileResponse(WEB / "teacher.html")

    # ---- 설정·담당자 ---------------------------------------------------------
    @app.get("/api/config")
    def config():
        now = settings.now()
        return {
            "backend": settings.llm_backend,
            "model": settings.llm_model if settings.llm_backend != "fake" else "fake (키워드 규칙)",
            "slot_policy": settings.slot_policy,
            "max_questions": settings.max_questions,
            "business_hours": settings.business_hours,
            "now": now.isoformat(timespec="minutes"),
            "in_business_hours": settings.in_business_hours(now),
            "voice": voice is not None,
            "filler": {lang: t.phrases["wait"] for lang, t in texts.items()},
        }

    @app.get("/api/staff")
    def staff():
        duties_by_staff: dict[str, list[str]] = {}
        for d in catalog.duties.values():
            for sid in d.staff:
                duties_by_staff.setdefault(sid, []).append(d.name)
        return [
            {"id": s.id, "name": s.name, "extension": s.extension, "presence": s.presence, "duties": duties_by_staff.get(s.id, [])}
            for s in catalog.staff.values()
        ]

    @app.post("/api/staff/{staff_id}/presence")
    def set_presence(staff_id: str, body: PresenceIn):
        if staff_id not in catalog.staff or body.presence not in PRESENCES:
            raise HTTPException(400, "잘못된 담당자 또는 상태")
        catalog.staff[staff_id].presence = body.presence
        store.set_presence(staff_id, body.presence)
        bus.publish("presence.update", {"staff_id": staff_id, "presence": body.presence})
        return {"ok": True}

    @app.get("/api/slots")
    def slots():
        return {k: {"label": v.label} for k, v in catalog.slots.items()}

    # ---- 통화 -------------------------------------------------------------
    @app.post("/api/calls")
    def start_call(body: StartIn | None = None):
        lang = body.lang if body else "ko"
        if lang not in LANGS:
            raise HTTPException(400, f"언어는 {', '.join(LANGS)} 중 하나")
        dm = DialogueManager(settings, catalog, llm, texts=texts, lang=lang, on_event=on_event)
        calls[dm.state.call_id] = dm
        call_locks[dm.state.call_id] = threading.Lock()
        store.start_call(dm.state.call_id, dm.state.started_at, settings.llm_backend)
        reply = dm.start()
        store.save_call(dm.state)
        return reply.as_dict()

    def run_turn(call_id: str, text: str) -> dict:
        dm = get_dm(call_id)
        lock = call_locks.setdefault(call_id, threading.Lock())
        with lock:
            reply = dm.handle(text)
            store.save_call(dm.state)
        return reply.as_dict()

    @app.post("/api/calls/{call_id}/turn")
    def turn(call_id: str, body: TurnIn):
        if not body.text.strip():
            raise HTTPException(400, "빈 발화")
        return run_turn(call_id, body.text)

    # ---- 음성 (VOICE=on) ----------------------------------------------------
    def need_voice():
        if voice is None:
            raise HTTPException(503, "음성이 꺼져 있습니다 (.env에 VOICE=on)")

    @app.post("/api/calls/{call_id}/voice")
    async def voice_turn(call_id: str, request: Request):
        """학생 한 마디(16kHz WAV) → 받아쓰기 → 텍스트 턴과 같은 처리. 들린 말이 없으면 턴을 만들지 않는다."""
        need_voice()
        dm = get_dm(call_id)
        audio = await request.body()
        t0 = time.perf_counter()
        try:
            heard = await run_in_threadpool(voice.transcribe, audio, dm.state.lang)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        t1 = time.perf_counter()
        timing = {"stt_ms": round((t1 - t0) * 1000)}
        if not heard:
            return {"heard": "", **timing}
        reply = await run_in_threadpool(run_turn, call_id, heard)
        return {**reply, "heard": heard, **timing, "brain_ms": round((time.perf_counter() - t1) * 1000)}

    @app.post("/api/tts")
    def tts(body: TtsIn):
        need_voice()
        if body.lang not in LANGS or not body.text.strip():
            raise HTTPException(400, "빈 문장 또는 잘못된 언어")
        t0 = time.perf_counter()
        wav = voice.synthesize(body.text, body.lang)
        return Response(wav, media_type="audio/wav", headers={"X-TTS-ms": str(round((time.perf_counter() - t0) * 1000))})

    @app.post("/api/calls/{call_id}/end")
    def end_call(call_id: str):
        dm = get_dm(call_id)
        dm.end("hangup")
        store.save_call(dm.state)
        return {"ok": True, "outcome": dm.state.outcome}

    # ---- 인계 카드 ----------------------------------------------------------
    @app.get("/api/handoffs")
    def list_handoffs(staff_id: str | None = None, status: str = "all"):
        return store.list_handoffs(staff_id or None, status)

    @app.get("/api/handoffs/{hid}")
    def get_handoff(hid: str):
        h = store.get_handoff(hid)
        if not h:
            raise HTTPException(404, "카드를 찾을 수 없습니다")
        h["transcript"] = store.turns(h["card"]["call_id"])
        h["feedback"] = store.feedback_for(hid)
        return h

    @app.post("/api/handoffs/{hid}/open")
    def open_handoff(hid: str):
        store.mark_opened(hid)
        bus.publish("handoff.opened", {"card": store.get_handoff(hid)["card"]})
        return {"ok": True}

    @app.post("/api/handoffs/{hid}/done")
    def done_handoff(hid: str, body: DoneIn):
        store.mark_done(hid, body.note, body.save_as_knowledge, body.staff_id or "unknown")
        bus.publish("handoff.done", {"card": store.get_handoff(hid)["card"]})
        return {"ok": True}

    @app.post("/api/handoffs/{hid}/feedback")
    def feedback(hid: str, body: FeedbackIn):
        store.add_feedback(hid, body.routing_correct, body.missing_slots, body.note)
        return {"ok": True}

    @app.post("/api/handoffs/{hid}/reveal")
    def reveal(hid: str, body: RevealIn):
        num = store.callback_number(hid, body.staff_id or "unknown")
        if not num:
            raise HTTPException(404, "번호 없음")
        from brain.textnorm import format_phone

        return {"number": format_phone(num)}

    # ---- WebSocket --------------------------------------------------------
    async def pump(ws: WebSocket, staff_id: str | None, kinds: set[str]):
        await ws.accept()
        sub = bus.subscribe(staff_id, kinds)
        try:
            while True:
                getter = asyncio.create_task(sub.queue.get())
                receiver = asyncio.create_task(ws.receive_text())
                done, pending = await asyncio.wait({getter, receiver}, return_when=asyncio.FIRST_COMPLETED)
                for p in pending:
                    p.cancel()
                if receiver in done:
                    receiver.result()  # 클라이언트가 끊으면 여기서 예외
                if getter in done:
                    await ws.send_json(getter.result())
        except WebSocketDisconnect:
            pass
        finally:
            bus.unsubscribe(sub)

    @app.websocket("/ws/teacher")
    async def ws_teacher(ws: WebSocket, staff_id: str | None = None):
        await pump(ws, staff_id or None, {"handoff.incoming", "handoff.opened", "handoff.done", "presence.update"})

    return app

