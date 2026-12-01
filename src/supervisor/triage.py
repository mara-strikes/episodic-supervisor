"""Cheap-model first-pass triage.

Routine items are handled by the first provider with quota room.
Items whose kind is an escalation reason (exception, verdict, hard
blocker), or that carry an explicit ``error``, are escalated. Every
escalation decision is written to the audit log by the caller using
the returned decision's ``reason``.
"""

from __future__ import annotations

from dataclasses import dataclass

from .config import SupervisorConfig


@dataclass
class TriageDecision:
    job_id: str
    action: str  # "cheap" | "escalate" | "skip"
    provider: str | None = None
    reason: str = ""


def triage_item(item: dict, config: SupervisorConfig, quota) -> TriageDecision:
    job_id = str(item.get("job_id", ""))
    kind = str(item.get("kind", "routine"))
    if item.get("error"):
        return TriageDecision(job_id, "escalate", reason="exception")
    if kind in config.escalation_reasons:
        return TriageDecision(job_id, "escalate", reason=kind)
    for provider in config.provider_order:
        if quota.can_request(provider):
            return TriageDecision(job_id, "cheap", provider=provider, reason="routine")
    return TriageDecision(job_id, "skip", reason="quota_exhausted")
