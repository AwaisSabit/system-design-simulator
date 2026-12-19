"""Live metrics computed from real request completions.

Throughput, average latency, p95 latency and error rate are computed
over a rolling window of actual finished requests. History samples
feed the small live charts in the UI.
"""

from __future__ import annotations

import math
from collections import deque


def percentile(values: list[float], pct: float) -> float:
    """Nearest-rank percentile. pct is 0..100."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = math.ceil(pct / 100.0 * len(ordered))
    index = min(len(ordered) - 1, max(0, rank - 1))
    return ordered[index]


class Metrics:
    WINDOW_S = 10.0        # rolling window for rate/latency stats
    SAMPLE_EVERY_S = 0.5   # history sampling interval (sim time)
    HISTORY_MAX = 240      # samples kept for charts

    def __init__(self):
        # (finish_time, latency_s, ok) for recent completions
        self._recent: deque = deque()
        self.completed = 0
        self.errors = 0
        self.rate_limited = 0
        self.stale_reads = 0
        self.db_queries = 0
        self.stampede_misses = 0
        self.history: list[dict] = []
        self._last_sample = 0.0

    def record(self, now: float, latency_s: float, ok: bool) -> None:
        self._recent.append((now, latency_s, ok))
        if ok:
            self.completed += 1
        else:
            self.errors += 1
        self._trim(now)

    def _trim(self, now: float) -> None:
        cutoff = now - self.WINDOW_S
        while self._recent and self._recent[0][0] < cutoff:
            self._recent.popleft()

    def window_stats(self, now: float) -> dict:
        self._trim(now)
        latencies = [lat for _, lat, ok in self._recent if ok]
        total = len(self._recent)
        errors = sum(1 for _, _, ok in self._recent if not ok)
        span = min(self.WINDOW_S, max(now, 0.001))
        successes = total - errors
        return {
            # Throughput = successful requests per second. Errors are
            # reported separately so an overloaded system cannot look
            # "fast" by failing quickly.
            "throughput_rps": round(successes / span, 1) if total else 0.0,
            "avg_latency_ms": round(1000 * sum(latencies) / len(latencies), 1)
                              if latencies else 0.0,
            "p95_latency_ms": round(1000 * percentile(latencies, 95), 1),
            "error_rate": round(errors / total, 4) if total else 0.0,
            "window_requests": total,
        }

    def maybe_sample(self, now: float, extra: dict) -> None:
        if now - self._last_sample < self.SAMPLE_EVERY_S:
            return
        self._last_sample = now
        stats = self.window_stats(now)
        sample = {"t": round(now, 2), **stats, **extra}
        self.history.append(sample)
        if len(self.history) > self.HISTORY_MAX:
            self.history = self.history[-self.HISTORY_MAX:]

    def snapshot(self, now: float) -> dict:
        stats = self.window_stats(now)
        stats.update({
            "completed": self.completed,
            "errors": self.errors,
            "rate_limited": self.rate_limited,
            "stale_reads": self.stale_reads,
            "db_queries": self.db_queries,
            "stampede_misses": self.stampede_misses,
        })
        return stats
