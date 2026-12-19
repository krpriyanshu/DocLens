from pathlib import Path

import pytest
from sqlmodel import SQLModel, create_engine

from app.config import Settings
from app.llm.cache import DiskCache
from app.llm.client import (
    LLMClient,
    LLMError,
    MalformedResponseError,
    OfflineCacheMissError,
    QuotaExhaustedError,
    TruncatedResponseError,
)
from app.llm.providers import ProviderError, RawResult
from app.llm.quota import QuotaCounter
from tests.conftest import FakeProvider, ok_json

ANSWER = {"answer": "x [1]", "citations": [1], "numbers_used": [], "not_found": False}


def make_client(tmp_path: Path, provider: FakeProvider, **overrides) -> LLMClient:
    values = {
        "answer_models": "fake:m1,fake:m2",
        "default_daily_limit": 50,
        "llm_offline": False,
        "data_dir": tmp_path / "data",
        **overrides,
    }
    settings = Settings(**values)
    engine = create_engine(f"sqlite:///{(tmp_path / 'q.db').as_posix()}")
    SQLModel.metadata.create_all(engine)
    return LLMClient(
        settings,
        providers={"fake": provider},
        counter=QuotaCounter(engine, settings.quota_timezone),
        cache=DiskCache(tmp_path / "cache"),
        sleep=lambda _s: None,
    )


def test_cache_hit_returns_stored_response_without_network(tmp_path: Path) -> None:
    provider = FakeProvider(default=ok_json(ANSWER))
    client = make_client(tmp_path, provider)
    first = client.answer("sys", "question one")
    second = client.answer("sys", "question one")
    assert len(provider.calls) == 1
    assert first.cached is False and second.cached is True
    assert second.text == first.text and second.input_tokens == 100


def test_offline_mode_replays_cache_and_refuses_misses(tmp_path: Path) -> None:
    provider = FakeProvider(default=ok_json(ANSWER))
    make_client(tmp_path, provider).answer("sys", "cached question")
    offline = make_client(tmp_path, provider, llm_offline=True)
    assert offline.answer("sys", "cached question").cached is True
    with pytest.raises(OfflineCacheMissError):
        offline.answer("sys", "new question")
    assert len(provider.calls) == 1


def test_truncated_response_raises_and_is_not_cached(tmp_path: Path) -> None:
    truncated = RawResult('{"answer": "cut', 100, 4096, finish="length", finish_detail="MAX_TOKENS")
    provider = FakeProvider(script=[truncated, ok_json(ANSWER)])
    client = make_client(tmp_path, provider)
    with pytest.raises(TruncatedResponseError):
        client.answer("sys", "q")
    assert client.answer("sys", "q").cached is False  # second call went live again


def test_malformed_json_raises(tmp_path: Path) -> None:
    provider = FakeProvider(script=[RawResult("not json {", 10, 5, finish="stop")])
    with pytest.raises(MalformedResponseError):
        make_client(tmp_path, provider).answer("sys", "q")


def test_retries_on_5xx_then_succeeds(tmp_path: Path) -> None:
    provider = FakeProvider(script=[ProviderError("boom", 503, True), ok_json(ANSWER)])
    response = make_client(tmp_path, provider).answer("sys", "q")
    assert response.model == "m1"
    assert [c["model"] for c in provider.calls] == ["m1", "m1"]


def test_persistent_429_falls_back_to_next_model(tmp_path: Path) -> None:
    rate_limited = ProviderError("quota", 429, True)
    provider = FakeProvider(script=[rate_limited] * 4 + [ok_json(ANSWER)])
    client = make_client(tmp_path, provider)
    response = client.answer("sys", "q")
    assert response.model == "m2"
    # m1 is now marked exhausted for today: the next question goes straight to m2
    provider.default = ok_json(ANSWER)
    client.answer("sys", "another q")
    assert provider.calls[-1]["model"] == "m2"


def test_daily_limit_switches_model_before_limit_is_hit(tmp_path: Path) -> None:
    provider = FakeProvider(default=ok_json(ANSWER))
    client = make_client(tmp_path, provider, daily_call_limits="fake:m1=1")
    client.answer("sys", "q1")
    client.answer("sys", "q2")
    assert [c["model"] for c in provider.calls] == ["m1", "m2"]


def test_missing_keys_give_a_clear_message(tmp_path: Path) -> None:
    provider = FakeProvider(default=ok_json(ANSWER))
    provider.available = lambda: False  # type: ignore[method-assign]
    with pytest.raises(LLMError, match="backend/.env"):
        make_client(tmp_path, provider).answer("sys", "q")


def test_all_models_exhausted_raises_quota_error(tmp_path: Path) -> None:
    provider = FakeProvider(default=ok_json(ANSWER))
    client = make_client(tmp_path, provider, daily_call_limits="fake:m1=0,fake:m2=0")
    with pytest.raises(QuotaExhaustedError):
        client.answer("sys", "q")
    assert provider.calls == []
