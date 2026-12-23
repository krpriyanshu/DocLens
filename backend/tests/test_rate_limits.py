from app.llm.client import LLMClient, QuotaExhaustedError
from app.llm.providers import ProviderError, http_error, rate_limit_info
from tests.conftest import FakeProvider, ok_json

GROQ_TPM = (
    '{"error":{"message":"Rate limit reached for model `m` on tokens per minute (TPM): '
    'Limit 8000, Used 5273, Requested 3517. Please try again in 5.925s."}}'
)
GROQ_RPD = (
    "Rate limit reached for model `m` on requests per day (RPD): Limit 1000. Please try again in 7m12s."
)


def test_rate_limit_parsing() -> None:
    assert rate_limit_info(GROQ_TPM) == (5.925, False)
    _, daily = rate_limit_info(GROQ_RPD)
    assert daily
    assert rate_limit_info("slow down", "12") == (12.0, False)
    otpm = (
        "Request too large for model `m` on output tokens per minute (OTPM): Limit 1000, "
        "Requested 1984. The request's expected output tokens exceed the enforced limit"
    )
    assert rate_limit_info(otpm) == (60.0, False)  # per-minute: wait, never retire the model
    too_large = http_error("groq", 429, otpm)
    assert too_large.status == 413 and not too_large.retryable  # waiting cannot help: next model
    assert rate_limit_info("quota exceeded") == (None, False)  # unknown: client treats as daily
    err = http_error("groq", 429, GROQ_TPM)
    assert err.retryable and err.retry_after == 5.925 and not err.daily


def test_per_minute_limit_is_waited_out_not_marked_exhausted(isolated) -> None:
    sleeps: list[float] = []
    provider = FakeProvider(
        default=ok_json({"answer": "ok", "citations": [], "numbers_used": [], "not_found": False}),
        script=[ProviderError("tpm", 429, True, retry_after=6.0)],
    )
    client = LLMClient(isolated, providers={"fake": provider}, sleep=sleeps.append)
    resp = client.answer("sys", "q")
    assert resp.model == "m1" and sleeps and sleeps[0] >= 6.0
    assert client.counter.used("fake:m1") == 2  # both attempts counted, but not exhausted


def test_daily_quota_marks_model_exhausted_and_falls_back(isolated) -> None:
    provider = FakeProvider(
        default=ok_json({"answer": "ok", "citations": [], "numbers_used": [], "not_found": False}),
        script=[ProviderError("rpd", 429, True, daily=True)],
    )
    client = LLMClient(isolated, providers={"fake": provider}, sleep=lambda _s: None)
    assert client.answer("sys", "q").model == "m2"
    assert client.counter.used("fake:m1") >= isolated.limit_for(isolated.answer_model_list[0])


def test_long_rate_limit_tries_next_model_and_reports_rate_limited(isolated) -> None:
    provider = FakeProvider(default=None, script=[ProviderError("tpm", 429, True, retry_after=600.0)] * 2)
    client = LLMClient(isolated, providers={"fake": provider}, sleep=lambda _s: None)
    try:
        client.answer("sys", "q")
    except QuotaExhaustedError as exc:
        assert "rate-limited" in str(exc)
    else:
        raise AssertionError("expected QuotaExhaustedError")


def test_rejected_json_reply_is_requested_again(isolated) -> None:
    rejected = http_error("groq", 400, '{"error":{"code":"json_validate_failed","failed_generation":""}}')
    assert rejected.retryable and not http_error("groq", 400, "bad request").retryable
    provider = FakeProvider([rejected, ok_json({"a": 1})])
    client = LLMClient(isolated, providers={"fake": provider}, sleep=lambda s: None)
    assert client.answer("sys", "q").json() == {"a": 1} and len(provider.calls) == 2


def test_live_calls_are_spaced_but_cache_hits_are_not(isolated) -> None:
    sleeps: list[float] = []
    provider = FakeProvider(default=ok_json({"a": 1}))
    client = LLMClient(isolated, providers={"fake": provider}, sleep=sleeps.append, min_interval_s=30)
    client.answer("sys", "one")
    assert sleeps == []  # nothing to wait for yet
    client.answer("sys", "one")  # cached
    assert sleeps == []
    client.answer("sys", "two")
    assert len(sleeps) == 1 and 29 < sleeps[0] <= 30
