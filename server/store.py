"""SQLite 저장소 — v0.2 §06 스키마를 프로토타입 크기로 줄인 것.

개인정보(통화 텍스트·콜백 번호)는 이 파일 한 곳에만 둔다. 나중에 PostgreSQL이나 교내 서버로
옮길 때 이 모듈만 바꾸면 되게 한다 (v0.2 후속 §4.1 stateless 원칙).
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timedelta

SCHEMA = """
CREATE TABLE IF NOT EXISTS call (
  id TEXT PRIMARY KEY, started_at TEXT, ended_at TEXT, outcome TEXT, profile TEXT
);
CREATE TABLE IF NOT EXISTS turn (
  call_id TEXT, id TEXT, speaker TEXT, text TEXT, t REAL, PRIMARY KEY (call_id, id)
);
CREATE TABLE IF NOT EXISTS call_state (
  call_id TEXT PRIMARY KEY, version INTEGER, state TEXT
);
CREATE TABLE IF NOT EXISTS handoff (
  id TEXT PRIMARY KEY, call_id TEXT, to_staff_id TEXT, duty_id TEXT, mode TEXT,
  card TEXT, callback_full TEXT, created_at TEXT, opened_at TEXT, done_at TEXT, answer_note TEXT
);
CREATE TABLE IF NOT EXISTS feedback (
  handoff_id TEXT, routing_correct INTEGER, missing_slots TEXT, note TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS knowledge_added (
  id INTEGER PRIMARY KEY AUTOINCREMENT, handoff_id TEXT, intent TEXT, text TEXT, approved_by TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS presence (
  staff_id TEXT PRIMARY KEY, presence TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, who TEXT, what TEXT, target TEXT
);
"""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.db.executescript(SCHEMA)
            self.db.commit()

    def _x(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self.lock:
            cur = self.db.execute(sql, args)
            rows = cur.fetchall()
            self.db.commit()
            return rows

    # ---- 통화 -------------------------------------------------------------
    def start_call(self, call_id: str, started_at: str, profile: str) -> None:
        self._x("INSERT OR IGNORE INTO call (id, started_at, profile) VALUES (?, ?, ?)", (call_id, started_at, profile))

    def save_call(self, state) -> None:
        """턴과 상태 스냅샷을 저장한다."""
        with self.lock:
            self.db.executemany(
                "INSERT OR IGNORE INTO turn (call_id, id, speaker, text, t) VALUES (?, ?, ?, ?, ?)",
                [(state.call_id, t.id, t.speaker, t.text, t.t) for t in state.turns],
            )
            self.db.execute(
                "INSERT INTO call_state (call_id, version, state) VALUES (?, 1, ?) "
                "ON CONFLICT(call_id) DO UPDATE SET version = version + 1, state = excluded.state",
                (state.call_id, state.model_dump_json()),
            )
            if state.phase == "closed":
                self.db.execute("UPDATE call SET ended_at = COALESCE(ended_at, ?), outcome = ? WHERE id = ?", (_now(), state.outcome, state.call_id))
            self.db.commit()

    def load_state_json(self, call_id: str) -> str | None:
        rows = self._x("SELECT state FROM call_state WHERE call_id = ?", (call_id,))
        return rows[0]["state"] if rows else None

    def turns(self, call_id: str) -> list[dict]:
        return [dict(r) for r in self._x("SELECT id, speaker, text, t FROM turn WHERE call_id = ? ORDER BY t, rowid", (call_id,))]

    # ---- 인계 -------------------------------------------------------------
    def add_handoff(self, card: dict, callback_full: str | None) -> None:
        self._x(
            "INSERT OR REPLACE INTO handoff (id, call_id, to_staff_id, duty_id, mode, card, callback_full, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (card["id"], card["call_id"], card["to"]["staff_id"], card["to"]["duty_id"], card["mode"], json.dumps(card, ensure_ascii=False), callback_full, card["created_at"]),
        )

    def _row(self, r: sqlite3.Row) -> dict:
        card = json.loads(r["card"])
        status = "done" if r["done_at"] else "opened" if r["opened_at"] else "new"
        return {"card": card, "status": status, "opened_at": r["opened_at"], "done_at": r["done_at"], "answer_note": r["answer_note"]}

    def list_handoffs(self, staff_id: str | None = None, status: str = "all") -> list[dict]:
        rows = self._x("SELECT * FROM handoff ORDER BY created_at DESC, rowid DESC")
        out = []
        for r in rows:
            item = self._row(r)
            card = item["card"]
            if staff_id and staff_id != card["to"]["staff_id"] and staff_id not in [a["staff_id"] for a in card.get("alternatives", [])]:
                continue
            if status == "open" and item["status"] == "done":
                continue
            if status == "done" and item["status"] != "done":
                continue
            out.append(item)
        return out

    def get_handoff(self, hid: str) -> dict | None:
        rows = self._x("SELECT * FROM handoff WHERE id = ?", (hid,))
        return self._row(rows[0]) if rows else None

    def mark_opened(self, hid: str) -> None:
        self._x("UPDATE handoff SET opened_at = COALESCE(opened_at, ?) WHERE id = ?", (_now(), hid))

    def mark_done(self, hid: str, note: str, save_knowledge: bool, who: str) -> None:
        self._x("UPDATE handoff SET done_at = ?, answer_note = ?, opened_at = COALESCE(opened_at, ?) WHERE id = ?", (_now(), note, _now(), hid))
        if save_knowledge and note.strip():
            h = self.get_handoff(hid)
            self._x(
                "INSERT INTO knowledge_added (handoff_id, intent, text, approved_by, created_at) VALUES (?, ?, ?, ?, ?)",
                (hid, h["card"]["intent"] if h else None, note.strip(), who, _now()),
            )

    def add_feedback(self, hid: str, routing_correct: bool | None, missing_slots: list[str], note: str) -> None:
        self._x(
            "INSERT INTO feedback (handoff_id, routing_correct, missing_slots, note, created_at) VALUES (?, ?, ?, ?, ?)",
            (hid, None if routing_correct is None else int(routing_correct), json.dumps(missing_slots, ensure_ascii=False), note, _now()),
        )

    def feedback_for(self, hid: str) -> list[dict]:
        return [dict(r) for r in self._x("SELECT * FROM feedback WHERE handoff_id = ? ORDER BY created_at", (hid,))]

    def callback_number(self, hid: str, who: str) -> str | None:
        rows = self._x("SELECT callback_full FROM handoff WHERE id = ?", (hid,))
        self.audit(who, "reveal_callback_number", hid)
        return rows[0]["callback_full"] if rows else None

    # ---- 재실 상태 ---------------------------------------------------------
    def set_presence(self, staff_id: str, presence: str) -> None:
        self._x(
            "INSERT INTO presence (staff_id, presence, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(staff_id) DO UPDATE SET presence = excluded.presence, updated_at = excluded.updated_at",
            (staff_id, presence, _now()),
        )

    def presences(self) -> dict[str, str]:
        return {r["staff_id"]: r["presence"] for r in self._x("SELECT staff_id, presence FROM presence")}

    # ---- 감사·보존 ----------------------------------------------------------
    def audit(self, who: str, what: str, target: str) -> None:
        self._x("INSERT INTO audit (at, who, what, target) VALUES (?, ?, ?, ?)", (_now(), who, what, target))

    def purge_older_than(self, days: int) -> int:
        """보존 기간이 지난 통화 텍스트·카드·번호를 지운다 (v0.2 §⑦)."""
        cutoff = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")
        old = [r["id"] for r in self._x("SELECT id FROM call WHERE started_at < ?", (cutoff,))]
        for cid in old:
            hids = [r["id"] for r in self._x("SELECT id FROM handoff WHERE call_id = ?", (cid,))]
            for hid in hids:
                self._x("DELETE FROM feedback WHERE handoff_id = ?", (hid,))
            self._x("DELETE FROM handoff WHERE call_id = ?", (cid,))
            self._x("DELETE FROM turn WHERE call_id = ?", (cid,))
            self._x("DELETE FROM call_state WHERE call_id = ?", (cid,))
            self._x("DELETE FROM call WHERE id = ?", (cid,))
        return len(old)
