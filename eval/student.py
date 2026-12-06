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


# 통화 언어별로 학생이 하는 정해진 말
CANNED = {
    "ko": {"dont_know": "잘 모르겠어요", "accept": "네, 선생님 연결해 주세요", "decline": "아니요, 괜찮아요. 감사합니다",
           "callback": "{phone}로 연락 주세요", "no_phone": "번호는 좀 그래요", "first": "첫 번째요", "yes": "네"},
    "zh": {"dont_know": "我不知道。", "accept": "好的，麻烦帮我转接老师。", "decline": "不用了，谢谢。",
           "callback": "我的电话是{phone}。", "no_phone": "电话号码不太方便给。", "first": "第一个。", "yes": "好的。"},
    "en": {"dont_know": "I'm not sure.", "accept": "Yes, please connect me.", "decline": "No, that's all. Thanks.",
           "callback": "My number is {phone}.", "no_phone": "I'd rather not give my number.", "first": "The first one.", "yes": "Yes."},
}


class ScriptedStudent:
    def __init__(self, sc: dict, catalog: Catalog):
        self.sc = sc
        self.catalog = catalog
        self.say = CANNED[sc.get("lang", "ko")]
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
                return self.say["dont_know"]
            if self.sc.get("lang", "ko") != "ko":
                return self.facts[slot]  # 중국어·영어 시나리오는 replies에 자연스러운 답을 적는다
            return say_value(slot, self.facts[slot])
        if kind == "offer":
            return self.say["accept"] if self.sc.get("accept_offer") else self.say["decline"]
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
            return self.say["first"]
        if kind == "callback":
            if "callback" in self.replies:
                return self.replies["callback"]
            phone = self.facts.get("phone")
            return self.say["callback"].format(phone=phone) if phone else self.say["no_phone"]
        if kind == "clarify":
            return self.sc.get("clarification") or self.say["dont_know"]
        return self.say["yes"]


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
        if sc.get("lang", "ko") != "ko":
            lines.append(f"- 쓰는 언어: {'중국어' if sc['lang'] == 'zh' else '영어'} (끝까지 이 언어로만 말한다)")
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
