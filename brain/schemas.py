"""LLM 출력 스키마 — 매 호출 JSON 스키마를 강제하고 pydantic으로 다시 검증한다.

스키마는 OpenAI strict 규칙(모든 필드 required, additionalProperties false)을 따른다.
그래야 Ollama `format`, vLLM guided decoding, OpenAI 호환 API 어디에도 그대로 들어간다.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from .catalog import Catalog


class SlotValueOut(BaseModel):
    slot: str
    value: str
    evidence_turn: str
    quote: str = ""  # 학생이 실제로 한 말 (중국어·영어 통화의 근거 확인용)


class UnknownSlotOut(BaseModel):
    slot: str
    evidence_turn: str


class Understanding(BaseModel):
    intents: list[str] = Field(default_factory=list)
    slot_values: list[SlotValueOut] = Field(default_factory=list)
    unknown_slots: list[UnknownSlotOut] = Field(default_factory=list)
    offer_reply: Literal["yes", "no", "none"] = "none"
    option_choice: int | None = None
    wants_human: bool = False
    wants_end: bool = False


class AnswerDraft(BaseModel):
    grounded: bool
    used: list[str] = Field(default_factory=list)
    needs_personal_judgment: bool = False
    say: str = ""  # 마지막 필드 — 나중에 스트리밍 TTS로 바로 넘기기 위해


class RerankItem(BaseModel):
    duty_id: str
    score: float
    reason: str


class Rerank(BaseModel):
    ranking: list[RerankItem]


class StudentReply(BaseModel):
    say: str


class TranslationItem(BaseModel):
    id: str
    ko: str


class Translation(BaseModel):
    items: list[TranslationItem]


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {
        "type": "object",
        "properties": props,
        "required": required if required is not None else list(props),
        "additionalProperties": False,
    }


def understanding_schema(catalog: Catalog) -> dict:
    intent_ids = sorted(catalog.inquiry_types)
    slot_names = sorted(catalog.slots)
    return _obj(
        {
            "intents": {"type": "array", "items": {"type": "string", "enum": intent_ids}, "maxItems": 2},
            "slot_values": {
                "type": "array",
                "items": _obj(
                    {
                        "slot": {"type": "string", "enum": slot_names},
                        "value": {"type": "string"},
                        "evidence_turn": {"type": "string"},
                        "quote": {"type": "string"},
                    }
                ),
            },
            "unknown_slots": {
                "type": "array",
                "items": _obj({"slot": {"type": "string", "enum": slot_names}, "evidence_turn": {"type": "string"}}),
            },
            "offer_reply": {"type": "string", "enum": ["yes", "no", "none"]},
            "option_choice": {"type": ["integer", "null"]},
            "wants_human": {"type": "boolean"},
            "wants_end": {"type": "boolean"},
        }
    )


def answer_schema(chunk_ids: list[str]) -> dict:
    return _obj(
        {
            "grounded": {"type": "boolean"},
            "used": {"type": "array", "items": {"type": "string", "enum": chunk_ids or [""]}},
            "needs_personal_judgment": {"type": "boolean"},
            "say": {"type": "string"},
        }
    )


def rerank_schema(duty_ids: list[str]) -> dict:
    return _obj(
        {
            "ranking": {
                "type": "array",
                "items": _obj(
                    {
                        "duty_id": {"type": "string", "enum": duty_ids},
                        "score": {"type": "number"},
                        "reason": {"type": "string"},
                    }
                ),
            }
        }
    )


def translation_schema(ids: list[str]) -> dict:
    return _obj({"items": {"type": "array", "items": _obj({"id": {"type": "string", "enum": ids}, "ko": {"type": "string"}})}})


def student_schema() -> dict:
    return _obj({"say": {"type": "string"}})
