"""음성 데모 서버 경로. 실제 모델 대신 가짜 STT·TTS로 돈다 (WAV 검사는 실제와 같음)."""
import io
import wave

import numpy as np
import pytest
from fastapi.testclient import TestClient

from server.app import create_app
from server.voice import read_wav16k, to_wav


class FakeVoice:
    def __init__(self, heard: list[str]):
        self.heard = list(heard)
        self.spoken: list[tuple[str, str]] = []

    def transcribe(self, wav: bytes, lang: str) -> str:
        read_wav16k(wav)
        return self.heard.pop(0)

    def synthesize(self, text: str, lang: str) -> bytes:
        self.spoken.append((lang, text))
        return to_wav(np.zeros(1600, dtype=np.float32), 16000)


def wav(seconds: float = 0.5, rate: int = 16000) -> bytes:
    return to_wav(np.zeros(int(rate * seconds), dtype=np.float32), rate)


@pytest.fixture
def client(settings, catalog, llm):
    voice = FakeVoice(["", "휴학 신청 언제까지 할 수 있어요?"])
    with TestClient(create_app(settings, catalog, llm, voice=voice)) as c:
        c.voice = voice
        yield c


def say(client, cid: str, audio: bytes):
    return client.post(f"/api/calls/{cid}/voice", content=audio, headers={"Content-Type": "audio/wav"})


def test_voice_turn_skips_silence_then_answers(client):
    cfg = client.get("/api/config").json()
    assert cfg["voice"] and cfg["filler"] == {"ko": "네, 잠시만요.", "zh": "好的，请稍等。", "en": "One moment, please."}
    cid = client.post("/api/calls").json()["call_id"]
    r = say(client, cid, wav()).json()
    assert r["heard"] == "" and "say" not in r  # 들린 말이 없으면 턴을 만들지 않는다
    r = say(client, cid, wav()).json()
    assert r["heard"].startswith("휴학") and "2027년" in r["say"]
    assert r["stt_ms"] >= 0 and r["brain_ms"] >= 0
    assert r["debug"]["intents"][0]["id"] == "leave.period"


def test_tts_returns_wav(client):
    res = client.post("/api/tts", json={"text": "好的，请稍等。", "lang": "zh"})
    assert res.headers["content-type"] == "audio/wav" and "x-tts-ms" in res.headers
    with wave.open(io.BytesIO(res.content)) as w:
        assert w.getframerate() == 16000
    assert client.voice.spoken == [("zh", "好的，请稍等。")]
    assert client.post("/api/tts", json={"text": "hi", "lang": "fr"}).status_code == 400


def test_bad_audio_is_rejected(client):
    cid = client.post("/api/calls").json()["call_id"]
    assert say(client, cid, b"not a wav").status_code == 400
    assert say(client, cid, wav(rate=44100)).status_code == 400  # 16kHz만


def test_voice_off_by_default(settings, catalog, llm):
    with TestClient(create_app(settings, catalog, llm)) as c:
        assert c.get("/api/config").json()["voice"] is False
        assert c.post("/api/tts", json={"text": "네"}).status_code == 503
