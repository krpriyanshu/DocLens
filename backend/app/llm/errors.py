"""What an LLM call can fail with. Messages are safe to show to the user."""

from __future__ import annotations


class LLMError(RuntimeError):
    """Base class; the message is safe to show to the user."""


class QuotaExhaustedError(LLMError):
    pass


class OfflineCacheMissError(LLMError):
    pass


class TruncatedResponseError(LLMError):
    pass


class MalformedResponseError(LLMError):
    pass


class ProviderFailedError(LLMError):
    pass


class RejectedReplyError(ProviderFailedError):
    """Every attempt got a reply without usable JSON; asking the same thing again will not help."""
