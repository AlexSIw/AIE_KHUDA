"""음성: 받아쓰기(STT)와 읽어 주기(TTS). 전부 이 PC에서 돈다 (학생 목소리를 밖으로 보내지 않음).

- STT: faster-whisper. 통화 언어를 정해 주고, VAD로 말소리 아닌 구간을 버린다.
- TTS: 한국어·영어는 Supertonic, 중국어는 Piper. 둘 다 CPU에서 돌아 GPU는 Gemma에 남겨 둔다.

브라우저는 16kHz 모노 16비트 WAV를 보내고, TTS는 WAV를 돌려준다.
"""
from __future__ import annotations

import io
import threading
import wave

import numpy as np

from brain.config import Settings

SAMPLE_RATE = 16000
SUPERTONIC_VOICE = "F1"
# 중국어는 이 문장을 앞에 주면 간체로 받아쓴다 (번체로 나오면 학과 별칭이 안 맞음).
WHISPER_PROMPT = {"zh": "以下是普通话的句子。"}


def read_wav16k(data: bytes) -> np.ndarray:
    try:
        with wave.open(io.BytesIO(data)) as w:
            if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (SAMPLE_RATE, 1, 2):
                raise ValueError("16kHz 모노 16비트 WAV만 받습니다")
            frames = w.readframes(w.getnframes())
    except wave.Error as e:
        raise ValueError(f"WAV가 아닙니다: {e}") from e
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


def to_wav(samples: np.ndarray, rate: int) -> bytes:
    pcm = (np.clip(samples.reshape(-1), -1.0, 1.0) * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


class Voice:
    """서버가 켜질 때 한 번 만든다 (모델 로딩 수 초~수십 초, 처음엔 다운로드)."""

    def __init__(self, settings: Settings):
        from faster_whisper import WhisperModel
        from piper_tts import PiperVoice
        from supertonic import TTS

        compute = "int8_float16" if settings.stt_device == "cuda" else "int8"
        self.stt = WhisperModel(settings.stt_model, device=settings.stt_device, compute_type=compute)
        self.tts = TTS()
        self.style = self.tts.get_voice_style(voice_name=SUPERTONIC_VOICE)
        self.piper = PiperVoice.load(settings.tts_zh_voice)
        self._stt_lock, self._tts_lock = threading.Lock(), threading.Lock()
        # 첫 통화가 느리지 않게 한 번씩 돌려 둔다.
        list(self.stt.transcribe(np.zeros(SAMPLE_RATE, dtype=np.float32), language="ko")[0])
        self.synthesize("네.", "ko")
        self.synthesize("好的。", "zh")

    def transcribe(self, wav: bytes, lang: str) -> str:
        audio = read_wav16k(wav)
        with self._stt_lock:
            segments, _ = self.stt.transcribe(audio, language=lang, vad_filter=True, initial_prompt=WHISPER_PROMPT.get(lang))
            return "".join(s.text for s in segments).strip()

    def synthesize(self, text: str, lang: str) -> bytes:
        with self._tts_lock:
            if lang == "zh":
                buf = io.BytesIO()
                with wave.open(buf, "wb") as w:
                    self.piper.synthesize_wav(text, w)
                return buf.getvalue()
            wav, _ = self.tts.synthesize(text, voice_style=self.style, lang=lang)
            return to_wav(wav, self.tts.sample_rate)
