"""Process-local cooldown state shared by runs using the same Groq model."""

import asyncio
import re
from dataclasses import dataclass, field
from time import monotonic

from httpx import Headers

DURATION = re.compile(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+(?:\.\d+)?)s)?")


def seconds(value: str) -> float:
    """Read Groq's numeric retry delay or a reset duration such as 1m2.5s."""
    value = value.strip()
    if value.replace(".", "", 1).isdigit():
        return float(value)
    match = DURATION.fullmatch(value)
    if not match:
        return 0
    hours, minutes, secs = (float(part or 0) for part in match.groups())
    return hours * 3600 + minutes * 60 + secs


@dataclass
class ModelWindow:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    blocked_until: float = 0
    request_reset: float = 0
    token_reset: float = 0
    remaining_tokens: int | None = None

    def delay(self, estimated_tokens: int) -> float:
        earliest = max(self.blocked_until, self.request_reset)
        if self.remaining_tokens is not None and self.remaining_tokens < estimated_tokens:
            earliest = max(earliest, self.token_reset)
        return max(0, earliest - monotonic())

    def observe(self, headers: Headers, *, throttled: bool, fallback: float) -> None:
        now = monotonic()
        if throttled:
            delay = seconds(headers.get("retry-after", ""))
            self.blocked_until = max(self.blocked_until, now + max(delay, fallback))

        remaining = headers.get("x-ratelimit-remaining-tokens", "")
        if remaining.isascii() and remaining.isdigit():
            self.remaining_tokens = int(remaining)
            self.token_reset = now + seconds(headers.get("x-ratelimit-reset-tokens", ""))

        remaining_requests = headers.get("x-ratelimit-remaining-requests", "")
        if remaining_requests.isascii() and remaining_requests.isdigit():
            self.request_reset = (
                now + seconds(headers.get("x-ratelimit-reset-requests", ""))
                if int(remaining_requests) == 0
                else 0
            )


class GroqRateLimits:
    def __init__(self):
        self._models: dict[str, ModelWindow] = {}

    def for_model(self, model: str) -> ModelWindow:
        if model not in self._models:
            self._models[model] = ModelWindow()
        return self._models[model]
