"""data/*.yaml을 읽어 업무분장·문의 유형·슬롯·근거 문서를 메모리에 올린다."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import textnorm


@dataclass
class SlotDef:
    name: str
    label: str
    question: str
    ask_cost: float = 1.0
    values: list[str] = field(default_factory=list)
    aliases: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class SlotSpec:
    """문의 유형 안에서 슬롯이 갖는 성격."""

    name: str
    for_resolution: bool
    p_reask: float


@dataclass
class InquiryType:
    id: str
    name: str
    answer_class: str  # notice | procedure | judgment | sensitive
    route_to_duty: str
    description: str
    examples: list[str]
    keywords: list[str]
    slots: list[SlotSpec]
    summary: str
    answer_docs: list[str]
    references: list[str]
    spoken_name: str = ""  # 전화로 읽을 이름 (괄호·가운뎃점 없이)


@dataclass
class Staff:
    id: str
    name: str
    extension: str
    presence: str = "재실"  # 재실 | 통화중 | 부재
    name_en: str = ""  # 중국어·영어 통화에서 부르는 이름


@dataclass
class Duty:
    id: str
    name: str
    category: str
    description: str
    examples: list[str]
    staff: list[str]
    conditions: dict[str, list[str]] = field(default_factory=dict)
    spoken_name: str = ""

    def search_text(self) -> str:
        return " ".join([self.name, self.description, *self.examples])


@dataclass
class Chunk:
    id: str
    title: str
    source: str
    text: str


ANSWER_CLASSES = ("notice", "procedure", "judgment", "sensitive")


def spoken(name: str) -> str:
    """'학적 (휴학·복학)' → '학적', '전과·다전공 신청' → '전과, 다전공 신청' (TTS가 읽기 좋게)."""
    return re.sub(r"\s*\([^)]*\)", "", name).replace("·", ", ").strip()


class Catalog:
    def __init__(self, slots, inquiry_types, duties, staff, chunks):
        self.slots: dict[str, SlotDef] = slots
        self.inquiry_types: dict[str, InquiryType] = inquiry_types
        self.duties: dict[str, Duty] = duties
        self.staff: dict[str, Staff] = staff
        self.chunks: dict[str, Chunk] = chunks
        self._validate()

    # ---- 로딩 -------------------------------------------------------------
    @classmethod
    def load(cls, data_dir: str | Path) -> "Catalog":
        d = Path(data_dir)

        def read(name: str) -> dict:
            with open(d / name, encoding="utf-8") as f:
                return yaml.safe_load(f) or {}

        slots = {
            name: SlotDef(
                name=name,
                label=v["label"],
                question=v["question"],
                ask_cost=float(v.get("ask_cost", 1)),
                values=list(v.get("values", [])),
                aliases={k: list(a) for k, a in (v.get("aliases") or {}).items()},
            )
            for name, v in read("slots.yaml")["slots"].items()
        }
        itypes = {}
        for v in read("inquiry_types.yaml")["inquiry_types"]:
            specs = [
                SlotSpec(name=n, for_resolution=bool(s.get("for_resolution", True)), p_reask=float(s.get("p_reask", 0.5)))
                for n, s in (v.get("slots") or {}).items()
            ]
            itypes[v["id"]] = InquiryType(
                id=v["id"],
                name=v["name"],
                answer_class=v["answer_class"],
                route_to_duty=v["route_to_duty"],
                description=v.get("description", ""),
                examples=list(v.get("examples", [])),
                keywords=list(v.get("keywords", [])),
                slots=specs,
                summary=v.get("summary", v["name"]),
                answer_docs=list(v.get("answer_docs", [])),
                references=list(v.get("references", [])),
                spoken_name=v.get("spoken_name") or spoken(v["name"]),
            )
        duties = {
            v["id"]: Duty(
                id=v["id"],
                name=v["name"],
                category=v["category"],
                description=v.get("description", ""),
                examples=list(v.get("examples", [])),
                staff=list(v["staff"]),
                conditions={k: list(x) for k, x in (v.get("conditions") or {}).items()},
                spoken_name=v.get("spoken_name") or spoken(v["name"]),
            )
            for v in read("duty.yaml")["duties"]
        }
        staff = {
            v["id"]: Staff(id=v["id"], name=v["name"], extension=str(v["extension"]), presence=v.get("presence", "재실"), name_en=v.get("name_en", ""))
            for v in read("staff.yaml")["staff"]
        }
        chunks = {
            v["id"]: Chunk(id=v["id"], title=v["title"], source=v.get("source", ""), text=" ".join(v["text"].split()))
            for v in read("knowledge.yaml")["chunks"]
        }
        return cls(slots, itypes, duties, staff, chunks)

    def _validate(self) -> None:
        cats = {d.category for d in self.duties.values()}
        for it in self.inquiry_types.values():
            assert it.answer_class in ANSWER_CLASSES, f"{it.id}: answer_class {it.answer_class}"
            assert it.route_to_duty in cats, f"{it.id}: route_to_duty {it.route_to_duty} 에 맞는 업무가 없음"
            for s in it.slots:
                assert s.name in self.slots, f"{it.id}: 정의되지 않은 슬롯 {s.name}"
            for c in it.answer_docs + it.references:
                assert c in self.chunks, f"{it.id}: 없는 문서 {c}"
        for d in self.duties.values():
            for sid in d.staff:
                assert sid in self.staff, f"{d.id}: 없는 담당자 {sid}"
            for k in d.conditions:
                assert k in self.slots, f"{d.id}: 조건 슬롯 {k} 정의 없음"

    # ---- 조회 -------------------------------------------------------------
    def inquiry(self, iid: str | None) -> InquiryType | None:
        return self.inquiry_types.get(iid) if iid else None

    def duties_in(self, category: str) -> list[Duty]:
        return [d for d in self.duties.values() if d.category == category]

    def normalize_slot(self, name: str, value: str) -> str | None:
        """슬롯 값 정규화. 의미 없는 값이면 None."""
        value = (value or "").strip()
        if not value or textnorm.is_dont_know(value):
            return None
        if name in ("admission_year", "curriculum_year"):
            return textnorm.normalize_year(value)
        if name == "leave_count":
            n = textnorm.first_number(value)
            return str(n) if n is not None else None
        sd = self.slots.get(name)
        if sd and (sd.values or sd.aliases):
            canon = textnorm.match_canonical(value, sd.values, sd.aliases)
            if canon:
                return canon
            # 정해진 값이 있는 칸인데 못 맞추면 원문 유지 (라우팅 조건에는 안 맞음)
        return textnorm.strip_ending(value)

    def display_value(self, name: str, value: str) -> str:
        if name == "admission_year" and value.isdigit() and len(value) == 4:
            return f"{value} ({value[2:]}학번)"
        if name == "leave_count":
            return f"{value}학기"
        return value
