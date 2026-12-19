"""Message queue and its worker pool.

Producers drop jobs in the queue and return immediately — the user
does not wait for the slow work. Workers pull jobs one at a time.
If jobs arrive faster than workers finish them, the backlog (queue
depth) grows; adding workers drains it. All of that falls out of
the arithmetic here, nothing is scripted.
"""

from __future__ import annotations

from collections import deque


class Job:
    __slots__ = ("id", "enqueued_at", "started_at", "time_left")

    def __init__(self, job_id: int, enqueued_at: float, duration: float):
        self.id = job_id
        self.enqueued_at = enqueued_at
        self.started_at: float | None = None
        self.time_left = duration


class MessageQueue:
    def __init__(self, worker_count: int):
        self.waiting: deque[Job] = deque()
        self.workers = max(0, worker_count)
        self.busy: list[Job] = []        # jobs currently being worked
        self.enqueued = 0
        self.completed = 0
        self.total_wait_s = 0.0          # enqueue -> start, summed
        self.total_turnaround_s = 0.0    # enqueue -> done, summed
        self._next_id = 1

    @property
    def depth(self) -> int:
        return len(self.waiting)

    def enqueue(self, now: float, duration: float) -> Job:
        job = Job(self._next_id, now, duration)
        self._next_id += 1
        self.enqueued += 1
        self.waiting.append(job)
        self._assign(now)
        return job

    def set_workers(self, count: int, now: float) -> None:
        """Scale the pool live. Removed workers finish their current
        job first — busy jobs are never dropped."""
        self.workers = max(0, count)
        self._assign(now)

    def _assign(self, now: float) -> None:
        while self.waiting and len(self.busy) < self.workers:
            job = self.waiting.popleft()
            job.started_at = now
            self.total_wait_s += now - job.enqueued_at
            self.busy.append(job)

    def advance(self, dt: float, now: float) -> int:
        """Move worker time forward; returns jobs completed this step."""
        done = 0
        still_busy = []
        for job in self.busy:
            job.time_left -= dt
            if job.time_left <= 0:
                done += 1
                self.completed += 1
                self.total_turnaround_s += now - job.enqueued_at
            else:
                still_busy.append(job)
        self.busy = still_busy
        if done:
            self._assign(now)
        return done

    @property
    def avg_wait_s(self) -> float:
        started = self.completed + len(self.busy)
        return self.total_wait_s / started if started else 0.0

    @property
    def avg_turnaround_s(self) -> float:
        if not self.completed:
            return 0.0
        return self.total_turnaround_s / self.completed

    def snapshot(self) -> dict:
        return {
            "depth": self.depth,
            "workers": self.workers,
            "busy_workers": len(self.busy),
            "enqueued": self.enqueued,
            "completed": self.completed,
            "avg_wait_s": round(self.avg_wait_s, 3),
            "avg_turnaround_s": round(self.avg_turnaround_s, 3),
        }
