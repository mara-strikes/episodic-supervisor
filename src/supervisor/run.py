"""One-shot supervisor run: wake, triage, dispatch prep, write state, exit.

There is deliberately no loop and no daemon mode. A scheduler (systemd
timer on Linux, Task Scheduler on Windows) invokes this once per tick.

Dispatch here means *preparing* a dispatch record and claiming its
idempotency key; the actual handoff to a worker is the caller's
adapter, kept out of this module so the run stays testable and makes
no network calls on its own.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from pacing.audit import AuditLog
from pacing.quota import QuotaLedger

from .catchup import plan_catchup
from .config import SupervisorConfig
from .idempotency import IdempotencyStore, dispatch_key
from .paths import confined_json_path, validated_json_path
from .triage import triage_item


class RunStateError(ValueError):
    """A persisted supervisor input could not be decoded."""


def _load_json(path: Path) -> object:
    """Load and parse a JSON file, raising RunStateError with the file path if corrupt."""
    try:
        return json.loads(path.resolve().read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise RunStateError(f"Invalid supervisor JSON: {path}") from exc


def run_once(config: SupervisorConfig, queue: list[dict], state_path: str | Path,
             audit: AuditLog | None = None, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    try:
        state_path = validated_json_path(state_path)
    except ValueError as exc:
        raise RunStateError(str(exc)) from exc
    prior = {}
    try:
        prior = _load_json(state_path)
    except FileNotFoundError:
        prior = {}
    if not isinstance(prior, dict):
        raise RunStateError(f"Invalid supervisor state format: {state_path}")

    quota = QuotaLedger(config.caps, per_run_cap=config.per_run_request_cap)
    # idempotency_path comes from prior state file contents, not the
    # operator, so only honor it inside the state file directory;
    # anything else falls back to the derived sibling path.
    recorded = prior.get("idempotency_path")
    confined = confined_json_path(recorded, state_path.parent) if recorded else None
    if confined == state_path:
        confined = None
    keys_path = confined or state_path.with_suffix(".keys.json")
    store = IdempotencyStore(keys_path)
    limits = config.dispatch_limits
    last_prepared_at = prior.get("last_dispatch_prepared_at")
    cooling_down = bool(
        limits.min_seconds_between_runs and last_prepared_at
        and now.timestamp() - datetime.fromisoformat(last_prepared_at).timestamp()
        < limits.min_seconds_between_runs
    )
    plan = plan_catchup(queue, now=now)

    summary = {
        "ran_at": now.isoformat(),
        "coalesced": plan.coalesced,
        "dispatched": [],
        "escalated": [],
        "skipped_expired": [i.get("job_id") for i in plan.skipped_expired],
        "skipped_duplicate": [],
        "skipped_quota": [],
    }

    if limits.enabled:
        summary["deferred_dispatch"] = []

    for item in plan.skipped_expired:
        if audit:
            audit.log("skipped_expired", str(item.get("job_id", "")), expires_at=item.get("expires_at"))

    for item in plan.run_items:
        decision = triage_item(item, config, quota)
        job_id = decision.job_id
        if decision.action == "escalate":
            summary["escalated"].append({"job_id": job_id, "reason": decision.reason})
            if audit:
                audit.log("escalated", job_id, reason=decision.reason,
                          escalation_model=config.escalation_model)
            continue
        if decision.action == "skip":
            summary["skipped_quota"].append(job_id)
            if audit:
                audit.log("skipped_quota", job_id, reason=decision.reason)
            continue
        key = dispatch_key(job_id, "dispatch", {"title": item.get("title", "")})
        budget_spent = (limits.max_prepared_per_run is not None
                        and len(summary["dispatched"]) >= limits.max_prepared_per_run)
        if (budget_spent or cooling_down) and not store.seen(key):
            reason = "run_budget" if budget_spent else "cooldown"
            summary["deferred_dispatch"].append({"job_id": job_id, "reason": reason})
            if audit:
                audit.log("dispatch_deferred", job_id, reason=reason)
            continue
        if not store.claim(key):
            summary["skipped_duplicate"].append(job_id)
            if audit:
                audit.log("skipped_duplicate", job_id, idempotency_key=key)
            continue
        quota.record_request(decision.provider)
        summary["dispatched"].append(
            {"job_id": job_id, "provider": decision.provider, "idempotency_key": key}
        )
        if audit:
            audit.log("dispatch_prepared", job_id, provider=decision.provider,
                      idempotency_key=key)

    state = {
        "last_run_at": summary["ran_at"],
        "idempotency_path": str(keys_path),
        "quota": quota.snapshot(),
        "summary": summary,
    }
    if summary["dispatched"]:
        state["last_dispatch_prepared_at"] = summary["ran_at"]
    elif last_prepared_at:
        state["last_dispatch_prepared_at"] = last_prepared_at
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one episodic supervisor pass and exit.")
    parser.add_argument("--config", required=True)
    parser.add_argument("--queue", required=True, help="JSON list of queue items")
    parser.add_argument("--state", default="state.json")
    parser.add_argument("--audit", default=None, help="audit JSONL path (default: <state>.audit.jsonl)")
    args = parser.parse_args(argv)

    config = SupervisorConfig.from_file(args.config)
    queue = _load_json(validated_json_path(args.queue))
    if not isinstance(queue, list) or not all(isinstance(item, dict) for item in queue):
        raise RunStateError(f"Invalid supervisor queue format: {args.queue}")
    audit_path = Path(args.audit) if args.audit else validated_json_path(args.state).with_suffix(".audit.jsonl")
    if "\x00" in str(audit_path) or audit_path.suffix.lower() != ".jsonl":
        raise ValueError("audit path must name a .jsonl file")
    audit = AuditLog(audit_path.resolve())
    summary = run_once(config, queue, args.state, audit=audit)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
