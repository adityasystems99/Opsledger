"""Keep a live run inside the provider's per-minute token limit."""

from __future__ import annotations

import re
import time

import httpx

# Enough for the largest single request the agent makes.
RESERVE_TOKENS = 2500


def seconds(value: str) -> float:
    """Parse the provider's "1m2.5s" style durations."""
    units = {"h": 3600.0, "m": 60.0, "s": 1.0, "ms": 0.001}
    return sum(float(n) * units[u] for n, u in re.findall(r"([\d.]+)(ms|h|m|s)", value))


class Quota:
    def __init__(self) -> None:
        self.requests = 0
        self.remaining_requests: str | None = None

    def observe(self, response: httpx.Response) -> None:
        self.requests += 1
        headers = response.headers
        self.remaining_requests = headers.get("x-ratelimit-remaining-requests")
        left = headers.get("x-ratelimit-remaining-tokens")
        if left is not None and int(left) < RESERVE_TOKENS:
            time.sleep(min(seconds(headers.get("x-ratelimit-reset-tokens", "")) + 1, 65))

    def client(self) -> httpx.Client:
        return httpx.Client(timeout=30, event_hooks={"response": [self.observe]})
