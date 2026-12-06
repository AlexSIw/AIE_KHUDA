"""Ollama·OpenAI 호환 어댑터 — 실제 서버 없이 httpx MockTransport로 요청 모양과 재시도를 확인한다."""
import json

import httpx
import pytest

from brain.config import Settings
from brain.llm import LLMError, LLMOutputError, Meter, OllamaClient, OpenAICompatClient
from brain.schemas import Rerank, rerank_schema

SCHEMA = rerank_schema(["d_a", "d_b"])
GOOD = {"ranking": [{"duty_id": "d_a", "score": 0.9, "reason": "r"}]}
MSGS = [{"role": "user", "content": "hi"}]


def ollama(handler, **kw):
    s = Settings(llm_backend="ollama", llm_base_url="http://ollama", llm_model="gemma4:12b", **kw)
    return OllamaClient(s, transport=httpx.MockTransport(handler))


def test_ollama_request_shape_and_parse():
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(200, json={"message": {"content": json.dumps(GOOD)}, "prompt_eval_count": 10, "eval_count": 5})

    meter = Meter()
    out = ollama(handler, ollama_num_ctx=8192, ollama_think=False).chat_json("rerank", MSGS, "rerank", SCHEMA, Rerank, meter=meter)
    assert out.ranking[0].duty_id == "d_a"
    body = seen[0]
    assert body["format"] == SCHEMA and body["stream"] is False and body["think"] is False
    assert body["options"]["num_ctx"] == 8192
    assert meter.records[0].ok and meter.records[0].prompt_tokens == 10


def test_ollama_retries_once_with_schema_error_then_gives_up():
    calls = []

    def handler(req):
        calls.append(json.loads(req.content))
        return httpx.Response(200, json={"message": {"content": "음, 답은 이렇습니다"}})

    with pytest.raises(LLMOutputError):
        ollama(handler).chat_json("rerank", MSGS, "rerank", SCHEMA, Rerank)
    assert len(calls) == 2
    assert "스키마" in calls[1]["messages"][-1]["content"]  # 두 번째 시도에 오류를 알려 준다


def test_ollama_second_attempt_can_succeed():
    replies = iter(["not json", "```json\n" + json.dumps(GOOD) + "\n```"])

    def handler(req):
        return httpx.Response(200, json={"message": {"content": next(replies)}})

    meter = Meter()
    out = ollama(handler).chat_json("rerank", MSGS, "rerank", SCHEMA, Rerank, meter=meter)
    assert out.ranking[0].score == 0.9 and meter.records[0].attempts == 2


def test_ollama_http_error_is_llm_error():
    with pytest.raises(LLMError):
        ollama(lambda req: httpx.Response(500, text="model not found")).chat_json("rerank", MSGS, "rerank", SCHEMA, Rerank)


def test_openai_compat_sends_json_schema_and_extra_body():
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(
            200,
            json={
                "id": "x",
                "object": "chat.completion",
                "created": 0,
                "model": "m",
                "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(GOOD)}}],
                "usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10},
            },
        )

    s = Settings(
        llm_backend="openai",
        llm_base_url="http://vllm/v1",
        llm_model="Qwen/Qwen3-8B-AWQ",
        llm_extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    )
    client = OpenAICompatClient(s, http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    out = client.chat_json("rerank", MSGS, "rerank", SCHEMA, Rerank)
    assert out.ranking[0].duty_id == "d_a"
    body = seen[0]
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
