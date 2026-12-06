"""통화 언어별로 봇이 말하는 문장.

한국어는 기존 파일(phrases.yaml, slots.yaml, inquiry_types.yaml, duty.yaml)에서,
중국어·영어는 data/lang/<언어>.yaml에서 읽는다. 언어마다 같은 항목이 다 있어야 한다.
"""
from __future__ import annotations

from dataclasses import dataclass

import yaml

from .catalog import Catalog
from .config import Settings

LANGS = ("ko", "zh", "en")


@dataclass
class LangText:
    phrases: dict[str, str]
    slot_label: dict[str, str]
    slot_question: dict[str, str]
    inquiry_name: dict[str, str]
    duty_name: dict[str, str]


def _clean(v) -> str:
    return " ".join(str(v).split())


def load_texts(settings: Settings, catalog: Catalog) -> dict[str, LangText]:
    with open(settings.data_dir / "phrases.yaml", encoding="utf-8") as f:
        ko_phrases = {k: _clean(v) for k, v in yaml.safe_load(f).items()}
    ko = LangText(
        phrases=ko_phrases,
        slot_label={k: s.label for k, s in catalog.slots.items()},
        slot_question={k: s.question for k, s in catalog.slots.items()},
        inquiry_name={k: it.spoken_name for k, it in catalog.inquiry_types.items()},
        duty_name={k: d.spoken_name for k, d in catalog.duties.items()},
    )
    texts = {"ko": ko}
    for lang in LANGS[1:]:
        with open(settings.data_dir / "lang" / f"{lang}.yaml", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
        slots = raw.get("slots") or {}
        t = LangText(
            phrases={k: _clean(v) for k, v in (raw.get("phrases") or {}).items()},
            slot_label={k: _clean(v["label"]) for k, v in slots.items()},
            slot_question={k: _clean(v["question"]) for k, v in slots.items()},
            inquiry_name={k: _clean(v) for k, v in (raw.get("inquiry_types") or {}).items()},
            duty_name={k: _clean(v) for k, v in (raw.get("duties") or {}).items()},
        )
        for name in ("phrases", "slot_label", "slot_question", "inquiry_name", "duty_name"):
            missing = set(getattr(ko, name)) - set(getattr(t, name))
            if missing:
                raise ValueError(f"data/lang/{lang}.yaml: {name}에 빠진 항목 {sorted(missing)}")
        texts[lang] = t
    return texts
