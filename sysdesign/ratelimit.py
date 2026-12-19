"""Rate limiting with a token bucket, applied at the API gateway.

Tokens drip into the bucket at the allowed rate. Each request takes
one token; when the bucket is empty the request is rejected (HTTP
429 in real life) instead of being allowed to crush the servers.
The bucket capacity is the burst allowance: how far above the steady
rate a short spike may go before rejections start.
"""

from __future__ import annotations


class TokenBucket:
    def __init__(self, rate_rps: float, burst: float):
        self.rate_rps = rate_rps
        self.capacity = max(0.0, burst)
        self.tokens = self.capacity
        self.allowed = 0
        self.rejected = 0
        self._last_refill = 0.0

    def configure(self, rate_rps: float, burst: float) -> None:
        self.rate_rps = rate_rps
        self.capacity = max(0.0, burst)
        self.tokens = min(self.tokens, self.capacity)

    def allow(self, now: float) -> bool:
        elapsed = max(0.0, now - self._last_refill)
        self._last_refill = now
        self.tokens = min(self.capacity, self.tokens + elapsed * self.rate_rps)
        if self.tokens >= 1.0:
            self.tokens -= 1.0
            self.allowed += 1
            return True
        self.rejected += 1
        return False

    def snapshot(self) -> dict:
        return {
            "rate_rps": self.rate_rps,
            "burst": self.capacity,
            "tokens": round(self.tokens, 1),
            "allowed": self.allowed,
            "rejected": self.rejected,
        }
