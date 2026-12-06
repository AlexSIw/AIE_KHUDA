"""학생 시뮬레이터.

scripted: 봇이 무엇을 기다리는지(expecting)를 보고 시나리오 facts로 답한다. 결정적이고 빠르다.
          봇의 이해 단계가 자연스러운 한국어 답을 제대로 읽는지를 본다.
llm:      LLM이 학생 역할을 한다. 더 자연스럽지만 결과가 흔들린다. 세라프 배치용.
"""
from __future__ import annotations

from pathlib import Path

from brain.catalog import Catalog
from brain.llm import LLMClient, Meter
from brain.schemas import StudentReply, student_schema


def has_batchim(word: str) -> bool:
    ch = (word or " ").strip()[-1:]
    if not ch or not ("가" <= ch <= "힣"):
        return False
    return (ord(ch) - 0xAC00) % 28 != 0


def say_value(slot: str, v: str) -> str:
    if slot == "admission_year" and len(v) == 4:
        return f"{v[2:]}학번이에요"
    if slot == "curriculum_year":
        return f"{v}년도 교육과정이요"
    if slot == "leave_count":
        return f"지금까지 {v}학기 했어요"
    return f"{v}{'이요' if has_batchim(v) else '요'}"


class ScriptedStudent:
    def __init__(self, sc: dict, catalog: Catalog):
        self.sc = sc
        self.catalog = catalog
        self.facts: dict = {k: str(v) for k, v in (sc.get("facts") or {}).items()}
        self.dont_know = set(sc.get("doesnt_know") or [])
        self.replies: dict = sc.get("replies") or {}
        self.script = list(sc.get("script") or [])

    def reply(self, bot_say: str, expecting: dict) -> str | None:
        kind = expecting.get("kind", "none")
        if kind == "none":
            return None
        if self.script:
            return self.script.pop(0)
        if kind == "slot":
            slot = expecting.get("slot")
            if slot in self.replies:
                return self.replies[slot]
            if slot in self.dont_know or slot not in self.facts:
                return "잘 모르겠어요"
            return say_value(slot, self.facts[slot])
        if kind == "offer":
            return "네, 선생님 연결해 주세요" if self.sc.get("accept_offer") else "아니요, 괜찮아요. 감사합니다"
        if kind == "choice":
            options = expecting.get("options") or []
            want = [
                n
                for d in self.sc.get("expect", {}).get("duties", [])
                if d in self.catalog.duties
                for n in (self.catalog.duties[d].spoken_name, self.catalog.duties[d].name)
            ]
            for label in options:
                if label in want:
                    return f"{label} 쪽이요"
            dept = self.facts.get("department")
            for label in options:
                if dept and dept in label:
                    return f"{dept} 쪽이요"
            return "첫 번째요"
        if kind == "callback":
            phone = self.facts.get("phone")
            return f"{phone}로 연락 주세요" if phone else "번호는 좀 그래요"
        if kind == "clarify":
            return self.sc.get("clarification") or "잘 모르겠어요"
        return "네"


class LLMStudent:
    """LLM이 학생을 연기한다. 첫 마디는 시나리오 opening을 그대로 쓴다 (비교 가능하게)."""

    def __init__(self, sc: dict, catalog: Catalog, llm: LLMClient, meter: Meter | None = None):
        self.sc = sc
        self.llm = llm
        self.meter = meter
        self.history: list[dict] = []
        persona = self._persona(sc, catalog)
        system = (Path(__file__).resolve().parent.parent / "brain" / "prompts" / "student_system.md").read_text(encoding="utf-8")
        self.system = system.replace("{persona}", persona)

    @staticmethod
    def _persona(sc: dict, catalog: Catalog) -> str:
        facts = sc.get("facts") or {}
        lines = [f"- 문의하려는 것: {sc.get('goal', sc['title'])}", f"- 첫 마디(이미 말함): {sc['opening']}"]
        for k, v in facts.items():
            label = "연락처" if k == "phone" else catalog.slots[k].label if k in catalog.slots else k
            lines.append(f"- {label}: {v}")
        for k in sc.get("doesnt_know") or []:
            lines.append(f"- {catalog.slots[k].label}: 모름")
        lines.append(f"- 봇이 답해 준 뒤 선생님 연결을 권하면: {'원한다' if sc.get('accept_offer') else '괜찮다고 한다'}")
        if sc.get("clarification"):
            lines.append(f"- 자세히 말해 달라고 하면: {sc['clarification']}")
        return "\n".join(lines)

    def opening(self) -> str:
        self.history.append({"role": "assistant", "content": self.sc["opening"]})
        return self.sc["opening"]

    def reply(self, bot_say: str, expecting: dict) -> str | None:
        if expecting.get("kind") == "none":
            return None
        self.history.append({"role": "user", "content": bot_say})
        out = self.llm.chat_json(
            "student",
            [{"role": "system", "content": self.system}, *self.history],
            "student",
            student_schema(),
            StudentReply,
            meter=self.meter,
        )
        self.history.append({"role": "assistant", "content": out.say})
        return out.say
