"""공용 fixture. 전부 fake 백엔드로 돌아서 GPU·네트워크 없이 실행된다."""
from __future__ import annotations

import dataclasses

import pytest

from brain.catalog import Catalog
from brain.config import ROOT, Settings
from brain.dialogue import DialogueManager
from brain.fake_llm import FakeLLM
from brain.lang import load_texts

MONDAY_MORNING = "2026-12-07T10:30"  # 업무시간
SATURDAY = "2026-12-12T11:00"  # 업무시간 밖


@pytest.fixture(scope="session")
def base_settings() -> Settings:
    return Settings.from_env(
        {
            "LLM_BACKEND": "fake",
            "ROUTER_LLM_RERANK": "off",
            "SLOT_POLICY": "scored",
            "MAX_QUESTIONS": "3",
            "SIMULATE_NOW": MONDAY_MORNING,
        }
    )


@pytest.fixture
def settings(base_settings, tmp_path) -> Settings:
    return dataclasses.replace(base_settings, db_path=str(tmp_path / "test.sqlite3"))


@pytest.fixture
def catalog() -> Catalog:
    # 테스트마다 새로 읽는다 (재실 상태를 바꾸는 테스트가 있어서).
    return Catalog.load(ROOT / "data")


@pytest.fixture
def llm(settings, catalog) -> FakeLLM:
    return FakeLLM(settings, catalog)


@pytest.fixture
def make_dm(settings, catalog, llm):
    texts = load_texts(settings, catalog)

    def _make(lang: str = "ko", **overrides) -> DialogueManager:
        s = dataclasses.replace(settings, **overrides) if overrides else settings
        events: list[tuple[str, dict]] = []
        dm = DialogueManager(s, catalog, llm, texts=texts, lang=lang, on_event=lambda k, p: events.append((k, p)), call_id="t")
        dm.events = events  # type: ignore[attr-defined]
        dm.start()
        return dm

    return _make


def talk(dm: DialogueManager, *texts: str):
    """학생 발화를 차례로 넣고 마지막 응답을 돌려준다."""
    r = None
    for t in texts:
        r = dm.handle(t)
    return r


def actions(dm: DialogueManager, kind: str) -> list:
    return [a for a in dm.state.actions if a.action == kind]
