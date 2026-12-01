"""Claim heartbeat and staleness detection.

A worker claims a job and refreshes its heartbeat while working. A
claim whose heartbeat is older than the TTL is stale and the job may
be re-claimed by another worker. Time is always passed in explicitly
(epoch seconds) so behaviour is deterministic in tests.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Claim:
    job_id: str
    worker_id: str
    claimed_at: float
    heartbeat_at: float
    ttl_seconds: float = 900.0

    def is_stale(self, now: float) -> bool:
        return (now - self.heartbeat_at) > self.ttl_seconds


class ClaimRegistry:
    def __init__(self):
        self._claims: dict[str, Claim] = {}

    def claim(self, job_id: str, worker_id: str, now: float, ttl_seconds: float = 900.0) -> Claim | None:
        """Claim a job. Returns None if a live claim blocks it."""
        existing = self._claims.get(job_id)
        if existing is not None and not existing.is_stale(now) and existing.worker_id != worker_id:
            return None
        claim = Claim(
            job_id=job_id,
            worker_id=worker_id,
            claimed_at=now,
            heartbeat_at=now,
            ttl_seconds=ttl_seconds,
        )
        self._claims[job_id] = claim
        return claim

    def heartbeat(self, job_id: str, worker_id: str, now: float) -> bool:
        claim = self._claims.get(job_id)
        if claim is None or claim.worker_id != worker_id:
            return False
        claim.heartbeat_at = now
        return True

    def release(self, job_id: str, worker_id: str) -> bool:
        claim = self._claims.get(job_id)
        if claim is None or claim.worker_id != worker_id:
            return False
        del self._claims[job_id]
        return True

    def stale_jobs(self, now: float) -> list[str]:
        return [job_id for job_id, c in self._claims.items() if c.is_stale(now)]

    def get(self, job_id: str) -> Claim | None:
        return self._claims.get(job_id)
