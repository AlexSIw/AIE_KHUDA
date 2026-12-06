"""LLM 어댑터 — 같은 호출부로 Ollama(로컬) / OpenAI 호환(API·vLLM) / fake(테스트)를 쓴다.

모든 호출은 JSON 스키마를 넘기고, 받은 텍스트를 pydantic으로 다시 검증한다.
작은 로컬 모델은 가끔 스키마를 깨므로: 1회 재시도 → 그래도 실패하면 LLMOutputError.
호출부(대화 관리자)는 이 오류를 받으면 안전한 쪽(인계)으로 간다.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from .config import Settings

T = TypeVar("T", bound=BaseModel)
TEMPERATURE = 0.2  # v0.2 §6.3
TIMEOUT_S = 60.0


class LLMError(Exception):
    """연결·타임아웃·서버 오류."""


class LLMOutputError(LLMError):
    """재시도 후에도 스키마에 맞는 JSON이 안 나옴."""


@dataclass
class CallRecord:
    task: str
    latency_ms: float
    ok: bool
    attempts: int
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    error: str | None = None


@dataclass
class Meter:
    """통화 하나(또는 평가 시나리오 하나)의 LLM 호출 기록."""

    records: list[CallRecord] = field(default_factory=list)

    def add(self, r: CallRecord) -> None:
        self.records.append(r)


def extract_json(text: str) -> str:
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    if t.startswith("{"):
        return t
    a, b = t.find("{"), t.rfind("}")
    return t[a : b + 1] if a >= 0 and b > a else t


class LLMClient:
    name = "base"

    def __init__(self, settings: Settings):
        self.settings = settings

    def chat_json(
        self,
        task: str,
        messages: list[dict],
        schema_name: str,
        schema: dict,
        model_cls: type[T],
        *,
        context: dict | None = None,
        meter: Meter | None = None,
    ) -> T:
        msgs = list(messages)
        t0 = time.perf_counter()
        usage: dict = {}
        last_err = ""
        for attempt in (1, 2):
            try:
                text, usage = self._raw(msgs, schema_name, schema)
            except (httpx.HTTPError, OSError) as e:
                self._record(meter, task, t0, False, attempt, usage, f"{type(e).__name__}: {e}")
                raise LLMError(str(e)) from e
            except Exception as e:  # openai SDK 오류 등
                self._record(meter, task, t0, False, attempt, usage, f"{type(e).__name__}: {e}")
                raise LLMError(str(e)) from e
            try:
                out = model_cls.model_validate_json(extract_json(text))
                self._record(meter, task, t0, True, attempt, usage, None)
                return out
            except ValidationError as e:
                last_err = str(e).splitlines()[0] if str(e) else "invalid"
                msgs = msgs + [
                    {"role": "assistant", "content": text[:2000]},
                    {"role": "user", "content": f"출력이 JSON 스키마에 맞지 않습니다 ({last_err}). 스키마에 맞는 JSON 하나만 다시 출력하세요."},
                ]
        self._record(meter, task, t0, False, 2, usage, f"schema: {last_err}")
        raise LLMOutputError(last_err)

    def _record(self, meter, task, t0, ok, attempts, usage, err):
        if meter is None:
            return
        meter.add(
            CallRecord(
                task=task,
                latency_ms=(time.perf_counter() - t0) * 1000,
                ok=ok,
                attempts=attempts,
                prompt_tokens=usage.get("prompt_tokens"),
                completion_tokens=usage.get("completion_tokens"),
                error=err,
            )
        )

    def _raw(self, messages: list[dict], schema_name: str, schema: dict) -> tuple[str, dict]:
        raise NotImplementedError


class OllamaClient(LLMClient):
    """Ollama 네이티브 /api/chat. `format`에 JSON 스키마, num_ctx·keep_alive를 요청마다 지정한다.

    OpenAI 호환 엔드포인트(/v1)는 num_ctx를 못 넘겨서 긴 시스템 프롬프트가 잘릴 수 있다 → 네이티브를 쓴다.
    """

    name = "ollama"

    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        super().__init__(settings)
        self.http = httpx.Client(base_url=settings.llm_base_url, timeout=TIMEOUT_S, transport=transport)

    def _raw(self, messages, schema_name, schema):
        s = self.settings
        body: dict[str, Any] = {
            "model": s.llm_model,
            "messages": messages,
            "format": schema,
            "stream": False,
            "keep_alive": s.ollama_keep_alive,
            "options": {"temperature": TEMPERATURE, "num_ctx": s.ollama_num_ctx},
        }
        if s.ollama_think is not None:
            body["think"] = s.ollama_think
        r = self.http.post("/api/chat", json=body)
        if r.status_code >= 400:
            raise httpx.HTTPStatusError(f"{r.status_code}: {r.text[:300]}", request=r.request, response=r)
        data = r.json()
        usage = {"prompt_tokens": data.get("prompt_eval_count"), "completion_tokens": data.get("eval_count")}
        return data.get("message", {}).get("content", ""), usage


class OpenAICompatClient(LLMClient):
    """OpenAI 호환 /v1/chat/completions — 외부 API, vLLM, LM Studio, llama.cpp server."""

    name = "openai"

    def __init__(self, settings: Settings, http_client: httpx.Client | None = None):
        super().__init__(settings)
        from openai import OpenAI

        self.client = OpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key or "EMPTY",
            timeout=TIMEOUT_S,
            max_retries=0,
            http_client=http_client,
        )

    def _raw(self, messages, schema_name, schema):
        s = self.settings
        resp = self.client.chat.completions.create(
            model=s.llm_model,
            messages=messages,
            temperature=TEMPERATURE,
            response_format={"type": "json_schema", "json_schema": {"name": schema_name, "schema": schema, "strict": True}},
            extra_body=s.llm_extra_body or None,
        )
        u = resp.usage
        usage = {"prompt_tokens": getattr(u, "prompt_tokens", None), "completion_tokens": getattr(u, "completion_tokens", None)}
        return resp.choices[0].message.content or "", usage


def make_llm(settings: Settings, catalog=None) -> LLMClient:
    b = settings.llm_backend
    if b == "ollama":
        return OllamaClient(settings)
    if b == "openai":
        return OpenAICompatClient(settings)
    if b == "fake":
        from .fake_llm import FakeLLM

        if catalog is None:
            raise ValueError("fake 백엔드는 catalog가 필요하다")
        return FakeLLM(settings, catalog)
    raise ValueError(f"알 수 없는 LLM_BACKEND: {b}")


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False)
