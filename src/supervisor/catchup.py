"""Missed-tick coalescing with expires_at skip-and-record.

The supervisor is episodic: a timer wakes it, and ticks missed while
the host was asleep or off must not replay as a burst of stale runs.
All due items coalesce into a single catch-up pass. Items whose
``expires_at`` is in the past are skipped and recorded, not run late.
Times are ISO-8601 strings (or None for no expiry).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


@dataclass
class CatchupPlan:
    run_items: list[dict] = field(default_factory=list)
    skipped_expired: list[dict] = field(default_factory=list)
    coalesced: bool = False


def plan_catchup(items: list[dict], now: datetime | None = None) -> CatchupPlan:
    now = now or datetime.now(timezone.utc)
    plan = CatchupPlan(coalesced=len(items) > 1)
    for item in items:
        expires = _parse(item.get("expires_at"))
        if expires is not None and expires <= now:
            plan.skipped_expired.append(item)
        else:
            plan.run_items.append(item)
    return plan
