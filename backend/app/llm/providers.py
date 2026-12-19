"""Thin adapters for the free providers. Only client.py calls these."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Literal, Protocol

import httpx

Finish = Literal["stop", "length", "other"]


@dataclass
class RawResult:
    text: str
    input_tokens: int
    output_tokens: int
    finish: Finish
    finish_detail: str = ""


class ProviderError(Exception):
    def __init__(self, message: str, status: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.status = status
        self.retryable = retryable


def _retryable(status: int | None) -> bool:
    return status is None or status == 429 or status >= 500


class Provider(Protocol):
    name: str

    def available(self) -> bool: ...

    def call(
        self,
        model: str,
        system: str,
        prompt: str,
        images: list[bytes],
        json_mode: bool,
        max_tokens: int,
        temperature: float,
    ) -> RawResult: ...


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str, timeout_s: float) -> None:
        self._key = api_key
        self._timeout_ms = int(timeout_s * 1000)
        self._client = None

    def available(self) -> bool:
        return bool(self._key)

    def _get_client(self):  # noqa: ANN202 - SDK type
        if self._client is None:
            from google import genai
            from google.genai import types

            self._client = genai.Client(
                api_key=self._key, http_options=types.HttpOptions(timeout=self._timeout_ms)
            )
        return self._client

    def call(self, model, system, prompt, images, json_mode, max_tokens, temperature) -> RawResult:
        from google.genai import errors, types

        contents: list = [types.Part.from_bytes(data=img, mime_type="image/png") for img in images]
        contents.append(prompt)
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=temperature,
            max_output_tokens=max_tokens,
            response_mime_type="application/json" if json_mode else None,
        )
        try:
            resp = self._get_client().models.generate_content(model=model, contents=contents, config=config)
        except errors.APIError as exc:
            status = getattr(exc, "code", None)
            raise ProviderError(f"gemini {status}: {exc.message}", status, _retryable(status)) from exc
        except (httpx.TransportError, TimeoutError) as exc:
            raise ProviderError(f"gemini network error: {exc}", None, True) from exc

        reason = ""
        if resp.candidates and resp.candidates[0].finish_reason is not None:
            reason = str(getattr(resp.candidates[0].finish_reason, "name", resp.candidates[0].finish_reason))
        finish: Finish = "stop" if reason == "STOP" else "length" if reason == "MAX_TOKENS" else "other"
        usage = resp.usage_metadata
        input_tokens = (usage.prompt_token_count or 0) if usage else 0
        output_tokens = 0
        if usage:
            output_tokens = (usage.candidates_token_count or 0) + (
                getattr(usage, "thoughts_token_count", 0) or 0
            )
        return RawResult(resp.text or "", input_tokens, output_tokens, finish, reason)


class GroqProvider:
    """Groq's OpenAI-compatible chat completions endpoint, called with httpx."""

    name = "groq"

    def __init__(self, api_key: str, base_url: str, timeout_s: float) -> None:
        self._key = api_key
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._timeout = timeout_s

    def available(self) -> bool:
        return bool(self._key)

    def call(self, model, system, prompt, images, json_mode, max_tokens, temperature) -> RawResult:
        content: str | list[dict] = prompt
        if images:
            content = [{"type": "text", "text": prompt}] + [
                {
                    "type": "image_url",
                    "image_url": {"url": "data:image/png;base64," + base64.b64encode(img).decode()},
                }
                for img in images
            ]
        body: dict = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        try:
            resp = httpx.post(
                self._url,
                headers={"Authorization": f"Bearer {self._key}"},
                json=body,
                timeout=self._timeout,
            )
        except httpx.TransportError as exc:
            raise ProviderError(f"groq network error: {type(exc).__name__}", None, True) from exc
        if resp.status_code != 200:
            raise ProviderError(
                f"groq {resp.status_code}: {resp.text[:300]}",
                resp.status_code,
                _retryable(resp.status_code),
            )
        data = resp.json()
        choice = data["choices"][0]
        reason = choice.get("finish_reason") or ""
        finish: Finish = "stop" if reason == "stop" else "length" if reason == "length" else "other"
        usage = data.get("usage") or {}
        return RawResult(
            choice["message"].get("content") or "",
            int(usage.get("prompt_tokens", 0)),
            int(usage.get("completion_tokens", 0)),
            finish,
            reason,
        )
