"""FastAPI 앱.

  /            학생 데모 통화 페이지 (텍스트 채팅으로 통화를 흉내 냄 — 전화 미연동)
  /teacher     선생님 화면 (인계 카드 팝업 · 콜백 대기함 · 피드백)
  /api/...     REST
  /ws/teacher  인계 이벤트 (handoff.incoming, presence.update)

실행: uvicorn server.main:app --reload
"""
from __future__ import annotations

import asyncio
import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from brain.catalog import Catalog
from brain.config import ROOT, Settings, load_env
from brain.dialogue import DialogueManager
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


def create_app(settings: Settings | None = None, catalog: Catalog | None = None, llm: LLMClient | None = None) -> FastAPI:
    if settings is None:
        load_env()
        settings = Settings.from_env()
    catalog = catalog or Catalog.load(settings.data_dir)
    llm = llm or make_llm(settings, catalog)
    texts = load_texts(settings, catalog)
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

    def on_event(kind: str, payload: dict) -> None:
        if kind == "handoff.incoming":
            store.add_handoff(payload["card"], payload.get("callback_full"))
            bus.publish(kind, {"card": payload["card"]})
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

    @app.post("/api/calls/{call_id}/turn")
    def turn(call_id: str, body: TurnIn):
        if not body.text.strip():
            raise HTTPException(400, "빈 발화")
        dm = get_dm(call_id)
        lock = call_locks.setdefault(call_id, threading.Lock())
        with lock:
            reply = dm.handle(body.text)
            store.save_call(dm.state)
        return reply.as_dict()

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

