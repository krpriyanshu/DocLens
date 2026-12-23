"""The single entry point for every LLM call.

Cache first; then live providers in the configured order, each guarded by a
per-model daily counter, with retries and backoff on 429/5xx. Truncated or
malformed responses raise; nothing is silently repaired.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from functools import lru_cache
from typing import Any

import yaml

from app.config import ModelRef, Settings, get_settings
from app.db import get_engine
from app.llm.cache import DiskCache, cache_key
from app.llm.errors import (
    LLMError,
    MalformedResponseError,
    OfflineCacheMissError,
    ProviderFailedError,
    QuotaExhaustedError,
    RejectedReplyError,
    TruncatedResponseError,
)
from app.llm.providers import GeminiProvider, GroqProvider, Provider, ProviderError, RawResult
from app.llm.quota import QuotaCounter

log = logging.getLogger(__name__)


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int  # of the original live call, also when replayed from cache
    cost_usd: float
    cached: bool = False

    def json(self) -> Any:
        return json.loads(self.text)


def load_pricing(path: Any) -> dict[str, dict[str, float]]:
    try:
        with open(path, encoding="utf-8") as fh:
            return (yaml.safe_load(fh) or {}).get("models", {}) or {}
    except FileNotFoundError:
        return {}


class LLMClient:
    def __init__(
        self,
        settings: Settings,
        providers: dict[str, Provider] | None = None,
        counter: QuotaCounter | None = None,
        cache: DiskCache | None = None,
        sleep: Callable[[float], None] = time.sleep,
        min_interval_s: float = 0.0,
    ) -> None:
        self.settings = settings
        self.providers: dict[str, Provider] = providers or {
            "gemini": GeminiProvider(settings.gemini_api_key.get_secret_value(), settings.llm_timeout_s),
            "groq": GroqProvider(
                settings.groq_api_key.get_secret_value(), settings.groq_base_url, settings.llm_timeout_s
            ),
        }
        self.counter = counter or QuotaCounter(get_engine(), settings.quota_timezone)
        self.cache = cache or DiskCache(settings.cache_dir)
        self.pricing = load_pricing(settings.pricing_path)
        self._sleep = sleep
        self._min_interval_s = min_interval_s  # pause between live calls (benchmark runs)
        self._last_live: float | None = None
        self.api_calls = 0  # live provider requests made by this client (cache hits excluded)

    # ---- public API ----
    def answer(
        self, system: str, prompt: str, json_mode: bool = True, offline: bool = False,
        remember_rejection: bool = False,
    ) -> LLMResponse:  # fmt: skip
        return self.generate(
            self.settings.answer_model_list, system, prompt, [], json_mode,
            offline=offline, remember_rejection=remember_rejection,
        )  # fmt: skip

    def vision(
        self, system: str, prompt: str, images: list[bytes], json_mode: bool = True, offline: bool = False
    ) -> LLMResponse:
        return self.generate(
            self.settings.vision_model_list, system, prompt, images, json_mode, offline=offline
        )

    def generate(
        self,
        models: list[ModelRef],
        system: str,
        prompt: str,
        images: list[bytes],
        json_mode: bool = True,
        max_tokens: int | None = None,
        offline: bool = False,
        remember_rejection: bool = False,
    ) -> LLMResponse:
        """`offline=True` (or LLM_OFFLINE=1) allows cache hits only, for this call.

        `remember_rejection` caches a RejectedReplyError like an answer, for callers that react
        to it (the agent) and must replay identically.
        """
        if not models:
            raise LLMError("No models are configured. Set ANSWER_MODELS / VISION_MODELS in backend/.env.")
        config = {
            "json_mode": json_mode,
            "max_tokens": max_tokens or self.settings.llm_max_output_tokens,
            "temperature": self.settings.llm_temperature,
        }
        keys = {ref: cache_key(ref.provider, ref.model, system, prompt, images, config) for ref in models}

        for ref in models:  # any model's cached answer is a valid replay
            hit = self.cache.get(keys[ref])
            if hit is not None and "rejected" in hit:
                if remember_rejection:
                    raise RejectedReplyError(hit["rejected"])
            elif hit is not None:
                return LLMResponse(**{**hit, "cached": True})

        if self.settings.llm_offline or offline:
            raise OfflineCacheMissError("Live LLM calls are off and this request is not in the cache.")

        # (message, reason) per model; reason is "no_key", "quota" or "error"
        failures: list[tuple[str, str]] = []
        for ref in models:
            provider = self.providers.get(ref.provider)
            if provider is None or not provider.available():
                failures.append((f"{ref.key}: provider not configured", "no_key"))
                continue
            limit = self.settings.limit_for(ref)
            if self.counter.used(ref.key) >= limit:
                failures.append((f"{ref.key}: daily limit {limit} reached", "quota"))
                continue
            self._pace()  # before the clock starts, so latency never includes the pause
            started = time.perf_counter()
            try:
                raw = self._call_with_retries(provider, ref, limit, system, prompt, images, config)
            except ProviderError as exc:
                # Only a per-day quota blocks the model until tomorrow; a per-minute limit does not.
                # A 429 that names a short wait and no daily quota is a per-minute limit.
                daily = exc.daily or exc.retry_after is None
                if exc.status == 429 and daily:
                    self.counter.exhaust(ref.key, limit)
                reason = ("quota" if daily else "rate") if exc.status == 429 else "error"
                if exc.rejected:
                    reason = "rejected"
                failures.append((f"{ref.key}: {exc}", reason))
                log.warning("llm %s failed, trying next model: %s", ref.key, exc)
                continue
            finally:
                self._last_live = time.monotonic()
            latency_ms = int((time.perf_counter() - started) * 1000)
            response = self._finish(ref, raw, latency_ms, json_mode)
            self.cache.put(keys[ref], {k: v for k, v in asdict(response).items() if k != "cached"})
            return response

        reasons = {reason for _, reason in failures}
        if reasons == {"no_key"}:
            raise LLMError(
                "No API key is set for the configured models. "
                "Add GEMINI_API_KEY / GROQ_API_KEY to backend/.env and restart the server."
            )
        if reasons <= {"quota", "rate", "no_key"} and reasons & {"quota", "rate"}:
            if "rate" in reasons:
                raise QuotaExhaustedError(
                    "The free models are rate-limited right now; try again in a minute."
                )
            raise QuotaExhaustedError(
                "All free models have reached today's limit; only cached answers are available."
            )
        if reasons == {"rejected"}:
            message = "The model returned an empty or invalid reply."
            if remember_rejection:
                self.cache.put(keys[models[0]], {"rejected": message})
            raise RejectedReplyError(message)
        raise ProviderFailedError("Every configured model failed: " + "; ".join(m for m, _ in failures))

    # ---- internals ----
    def _pace(self) -> None:
        if self._last_live is not None:
            wait = self._min_interval_s - (time.monotonic() - self._last_live)
            if wait > 0:
                self._sleep(wait)

    def _call_with_retries(
        self,
        provider: Provider,
        ref: ModelRef,
        limit: int,
        system: str,
        prompt: str,
        images: list[bytes],
        config: dict[str, Any],
    ) -> RawResult:
        attempts = self.settings.llm_max_retries + 1
        for attempt in range(attempts):
            if self.counter.used(ref.key) >= limit:
                raise ProviderError("local daily limit reached", 429, False, daily=True)
            self.counter.increment(ref.key)  # every live attempt spends quota
            self.api_calls += 1
            try:
                return provider.call(
                    ref.model,
                    system,
                    prompt,
                    images,
                    config["json_mode"],
                    config["max_tokens"],
                    config["temperature"],
                )
            except ProviderError as exc:
                if exc.daily or not exc.retryable or attempt == attempts - 1:
                    raise
                delay = self.settings.llm_backoff_s * (2**attempt)
                if exc.retry_after is not None:
                    if exc.retry_after > self.settings.llm_max_rate_wait_s:
                        raise  # asked to wait too long: try the next model instead
                    delay = max(delay, exc.retry_after + 0.5)
                log.info(
                    "llm %s attempt %d failed (%s); retrying in %.1fs",
                    ref.key,
                    attempt + 1,
                    exc.status,
                    delay,
                )
                self._sleep(delay)
        raise AssertionError("unreachable")

    def _finish(self, ref: ModelRef, raw: RawResult, latency_ms: int, json_mode: bool) -> LLMResponse:
        if raw.finish == "length":
            raise TruncatedResponseError(
                f"{ref.key} stopped at the token limit; the answer would be incomplete."
            )
        if raw.finish != "stop":
            raise ProviderFailedError(f"{ref.key} stopped abnormally ({raw.finish_detail or 'unknown'}).")
        if json_mode:
            try:
                json.loads(raw.text)
            except json.JSONDecodeError as exc:
                raise MalformedResponseError(f"{ref.key} returned malformed JSON.") from exc
        price = self.pricing.get(ref.key, {})
        cost = (
            raw.input_tokens * float(price.get("input_per_mtok", 0))
            + raw.output_tokens * float(price.get("output_per_mtok", 0))
        ) / 1_000_000
        log.info("llm %s in=%d out=%d ms=%d", ref.key, raw.input_tokens, raw.output_tokens, latency_ms)
        return LLMResponse(
            text=raw.text,
            provider=ref.provider,
            model=ref.model,
            input_tokens=raw.input_tokens,
            output_tokens=raw.output_tokens,
            latency_ms=latency_ms,
            cost_usd=round(cost, 6),
        )


@lru_cache
def get_llm() -> LLMClient:
    return LLMClient(get_settings())
