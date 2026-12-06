"""프로세스 안 이벤트 버스 — 프로토타입에서 Redis pub/sub 자리를 대신한다.

대화 관리자는 스레드풀에서 돌기 때문에 publish는 스레드 안전하게 이벤트 루프로 넘긴다.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass


@dataclass
class Subscription:
    queue: asyncio.Queue
    staff_id: str | None  # None = 전체
    kinds: set[str]


class EventBus:
    def __init__(self) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self.subs: list[Subscription] = []

    def subscribe(self, staff_id: str | None, kinds: set[str]) -> Subscription:
        s = Subscription(asyncio.Queue(maxsize=200), staff_id, kinds)
        self.subs.append(s)
        return s

    def unsubscribe(self, s: Subscription) -> None:
        if s in self.subs:
            self.subs.remove(s)

    def publish(self, kind: str, payload: dict) -> None:
        if self.loop is None:
            return
        event = {"type": kind, **payload}
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self.loop:
            self._fanout(event)
        else:
            self.loop.call_soon_threadsafe(self._fanout, event)

    def _fanout(self, event: dict) -> None:
        for s in list(self.subs):
            if event["type"] not in s.kinds:
                continue
            if s.staff_id and event["type"].startswith("handoff."):
                card = event.get("card") or {}
                targets = {card.get("to", {}).get("staff_id")} | {a.get("staff_id") for a in card.get("alternatives", [])}
                if s.staff_id not in targets:
                    continue
            try:
                s.queue.put_nowait(event)
            except asyncio.QueueFull:
                pass
