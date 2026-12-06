"""설정 — .env 프로필 하나로 API ↔ 로컬을 바꾼다 (v0.2 후속 §6.2)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_env(path: str | os.PathLike | None = None) -> None:
    """`.env`를 읽어 환경변수로 올린다. 이미 있는 환경변수가 우선."""
    from dotenv import load_dotenv

    load_dotenv(path or ROOT / ".env", override=False)


def _bool_or_none(v: str | None) -> bool | None:
    if v is None or v.strip() == "":
        return None
    return v.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Settings:
    llm_backend: str = "fake"  # ollama | openai | fake
    llm_base_url: str = "http://localhost:11434"
    llm_model: str = "gemma4:12b"
    llm_api_key: str = ""
    llm_extra_body: dict = field(default_factory=dict)
    ollama_num_ctx: int = 8192
    ollama_keep_alive: str = "30m"
    ollama_think: bool | None = None
    slot_policy: str = "scored"  # none | routing_only | scored | all_required
    max_questions: int = 3
    router_llm_rerank: str = "unknown_only"  # off | unknown_only | always
    business_hours: str = "09:00-18:00"
    simulate_now: str = ""
    data_dir: Path = ROOT / "data"
    db_path: str = "callbot.sqlite3"
    retention_days: int = 30
    voice: bool = False  # 브라우저 음성 데모 (server/voice.py)
    stt_model: str = "large-v3-turbo"
    stt_device: str = "cuda"  # cuda | cpu
    tts_zh_voice: str = "voices/zh_CN-huayan-medium.onnx"

    @classmethod
    def from_env(cls, env: dict | None = None) -> "Settings":
        e = dict(os.environ if env is None else env)
        s = cls()
        g = e.get
        s.llm_backend = g("LLM_BACKEND", s.llm_backend).strip().lower()
        s.llm_base_url = g("LLM_BASE_URL", s.llm_base_url).rstrip("/")
        s.llm_model = g("LLM_MODEL", s.llm_model)
        s.llm_api_key = g("LLM_API_KEY", s.llm_api_key)
        extra = g("LLM_EXTRA_BODY", "").strip()
        s.llm_extra_body = json.loads(extra) if extra else {}
        s.ollama_num_ctx = int(g("OLLAMA_NUM_CTX", s.ollama_num_ctx))
        s.ollama_keep_alive = g("OLLAMA_KEEP_ALIVE", s.ollama_keep_alive)
        s.ollama_think = _bool_or_none(g("OLLAMA_THINK"))
        s.slot_policy = g("SLOT_POLICY", s.slot_policy)
        s.max_questions = int(g("MAX_QUESTIONS", s.max_questions))
        s.router_llm_rerank = g("ROUTER_LLM_RERANK", s.router_llm_rerank)
        s.business_hours = g("BUSINESS_HOURS", s.business_hours)
        s.simulate_now = g("SIMULATE_NOW", s.simulate_now).strip()
        if g("DATA_DIR"):
            s.data_dir = Path(g("DATA_DIR"))
        s.db_path = g("DB_PATH", s.db_path)
        s.retention_days = int(g("RETENTION_DAYS", s.retention_days))
        s.voice = bool(_bool_or_none(g("VOICE")))
        s.stt_model = g("STT_MODEL", s.stt_model)
        s.stt_device = g("STT_DEVICE", s.stt_device)
        s.tts_zh_voice = g("TTS_ZH_VOICE", s.tts_zh_voice)
        return s

    def now(self) -> datetime:
        if self.simulate_now:
            return datetime.fromisoformat(self.simulate_now)
        return datetime.now()

    def in_business_hours(self, when: datetime | None = None) -> bool:
        when = when or self.now()
        start_s, end_s = self.business_hours.split("-")
        start, end = time.fromisoformat(start_s.strip()), time.fromisoformat(end_s.strip())
        return when.weekday() < 5 and start <= when.time() < end
