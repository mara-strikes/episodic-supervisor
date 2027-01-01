from datetime import datetime, timezone

from pacing.audit import AuditLog
from pacing.quota import QuotaLedger
from supervisor.catchup import plan_catchup
from supervisor.config import SupervisorConfig
from supervisor.idempotency import IdempotencyStore, dispatch_key
from supervisor.run import run_once
from supervisor.triage import triage_item

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def make_config(**overrides):
    data = {
        "providers": [
            {"name": "groq", "model": "g", "request_cap": 2},
            {"name": "openrouter", "model": "o", "request_cap": 2},
        ],
        "per_run_request_cap": 10,
    }
    data.update(overrides)
    return SupervisorConfig.from_dict(data)


def test_routine_item_goes_to_first_provider_with_quota():
    cfg = make_config()
    quota = QuotaLedger(cfg.caps, per_run_cap=10)
    decision = triage_item({"job_id": "j1", "kind": "routine"}, cfg, quota)
    assert (decision.action, decision.provider) == ("cheap", "groq")


def test_fallback_to_secondary_when_primary_exhausted():
    cfg = make_config()
    quota = QuotaLedger(cfg.caps, per_run_cap=10)
    quota.record_request("groq")
    quota.record_request("groq")
    decision = triage_item({"job_id": "j1", "kind": "routine"}, cfg, quota)
    assert decision.provider == "openrouter"


def test_escalation_kinds():
    cfg = make_config()
    quota = QuotaLedger(cfg.caps, per_run_cap=10)
    for kind in ("exception", "verdict", "hard_blocker"):
        d = triage_item({"job_id": "j", "kind": kind}, cfg, quota)
        assert d.action == "escalate" and d.reason == kind
    d = triage_item({"job_id": "j", "kind": "routine", "error": "boom"}, cfg, quota)
    assert d.action == "escalate" and d.reason == "exception"


def test_idempotency_key_stable_and_store_blocks_replay(tmp_path):
    key = dispatch_key("j1", "dispatch", {"title": "x"})
    assert key == dispatch_key("j1", "dispatch", {"title": "x"})
    assert key != dispatch_key("j1", "dispatch", {"title": "y"})
    store = IdempotencyStore(tmp_path / "keys.json")
    assert store.claim(key) is True
    assert store.claim(key) is False
    assert IdempotencyStore(tmp_path / "keys.json").claim(key) is False


def test_catchup_coalesces_and_skips_expired():
    items = [
        {"job_id": "fresh", "expires_at": "2026-12-02T00:00:00Z"},
        {"job_id": "stale", "expires_at": "2026-11-30T00:00:00Z"},
        {"job_id": "no-expiry", "expires_at": None},
    ]
    plan = plan_catchup(items, now=NOW)
    assert plan.coalesced is True
    assert [i["job_id"] for i in plan.run_items] == ["fresh", "no-expiry"]
    assert [i["job_id"] for i in plan.skipped_expired] == ["stale"]


def test_run_once_dispatches_escalates_skips_and_writes_state(tmp_path):
    cfg = make_config()
    audit = AuditLog(tmp_path / "audit.jsonl")
    queue = [
        {"job_id": "r1", "kind": "routine", "title": "a"},
        {"job_id": "v1", "kind": "verdict", "title": "b"},
        {"job_id": "old", "kind": "routine", "title": "c", "expires_at": "2026-01-01T00:00:00Z"},
    ]
    summary = run_once(cfg, queue, tmp_path / "state.json", audit=audit, now=NOW)
    assert [d["job_id"] for d in summary["dispatched"]] == ["r1"]
    assert summary["escalated"] == [{"job_id": "v1", "reason": "verdict"}]
    assert summary["skipped_expired"] == ["old"]
    events = audit.read_events()
    assert "escalated" in [e["event"] for e in events]
    assert "dispatch_prepared" in [e["event"] for e in events]
    assert "skipped_expired" in [e["event"] for e in events]

    # Second identical pass: the routine job is a duplicate, not re-dispatched.
    summary2 = run_once(cfg, queue, tmp_path / "state.json", audit=audit, now=NOW)
    assert summary2["dispatched"] == []
    assert summary2["skipped_duplicate"] == ["r1"]


def test_corrupt_state_file_raises_run_state_error(tmp_path):
    import json

    import pytest

    from supervisor.run import RunStateError

    cfg = make_config()
    state_path = tmp_path / "state.json"
    state_path.write_text("{not json", encoding="utf-8")

    with pytest.raises(RunStateError) as excinfo:
        run_once(cfg, [], state_path, now=NOW)

    assert str(state_path) in str(excinfo.value)
    assert isinstance(excinfo.value.__cause__, json.JSONDecodeError)


def test_corrupt_queue_file_raises_run_state_error(tmp_path):
    import json

    import pytest

    from supervisor.run import RunStateError, main

    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "providers": [{"name": "groq", "model": "g", "request_cap": 2}],
                "per_run_request_cap": 10,
            }
        ),
        encoding="utf-8",
    )
    queue_path = tmp_path / "queue.json"
    queue_path.write_text("{not json", encoding="utf-8")
    state_path = tmp_path / "state.json"

    with pytest.raises(RunStateError) as excinfo:
        main(["--config", str(cfg_path), "--queue", str(queue_path), "--state", str(state_path)])

    assert str(queue_path) in str(excinfo.value)
    assert isinstance(excinfo.value.__cause__, json.JSONDecodeError)


def test_wrong_shape_state_file_raises_run_state_error(tmp_path):
    import pytest

    from supervisor.run import RunStateError

    cfg = make_config()
    state_path = tmp_path / "state.json"
    state_path.write_text('["not", "a", "dict"]', encoding="utf-8")

    with pytest.raises(RunStateError) as excinfo:
        run_once(cfg, [], state_path, now=NOW)

    assert str(state_path) in str(excinfo.value)
    assert excinfo.value.__cause__ is None


def test_wrong_shape_queue_file_raises_run_state_error(tmp_path):
    import json

    import pytest

    from supervisor.run import RunStateError, main

    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "providers": [{"name": "groq", "model": "g", "request_cap": 2}],
                "per_run_request_cap": 10,
            }
        ),
        encoding="utf-8",
    )
    queue_path = tmp_path / "queue.json"
    queue_path.write_text('{"job_id": "not-a-list"}', encoding="utf-8")
    state_path = tmp_path / "state.json"

    with pytest.raises(RunStateError) as excinfo:
        main(["--config", str(cfg_path), "--queue", str(queue_path), "--state", str(state_path)])

    assert str(queue_path) in str(excinfo.value)
    assert excinfo.value.__cause__ is None


def test_catchup_offset_less_expires_at_treated_as_utc():
    items = [
        {"job_id": "stale-naive", "expires_at": "2026-11-30T00:00:00"},
        {"job_id": "fresh-naive", "expires_at": "2026-12-02T00:00:00"},
    ]
    plan = plan_catchup(items, now=NOW)
    assert [i["job_id"] for i in plan.run_items] == ["fresh-naive"]
    assert [i["job_id"] for i in plan.skipped_expired] == ["stale-naive"]


def test_run_once_quota_counts_survive_restart(tmp_path):
    # Provider cap of 1: the first run spends it, a fresh run_once
    # (simulated restart) must see the count and skip on quota.
    cfg = SupervisorConfig.from_dict(
        {
            "providers": [{"name": "groq", "model": "g", "request_cap": 1}],
            "per_run_request_cap": 10,
        }
    )
    state_path = tmp_path / "state.json"
    first = run_once(cfg, [{"job_id": "a", "kind": "routine"}], state_path, now=NOW)
    assert [d["job_id"] for d in first["dispatched"]] == ["a"]

    second = run_once(cfg, [{"job_id": "b", "kind": "routine"}], state_path, now=NOW)
    assert second["dispatched"] == []
    assert second["skipped_quota"] == ["b"]


def test_run_once_seeds_quota_from_legacy_state_snapshot(tmp_path):
    import json

    cfg = SupervisorConfig.from_dict(
        {
            "providers": [{"name": "groq", "model": "g", "request_cap": 1}],
            "per_run_request_cap": 10,
        }
    )
    state_path = tmp_path / "state.json"
    # State written by a pre-quota-path run: counts only in the snapshot.
    state_path.write_text(
        json.dumps({"quota": {"counts": {"groq": 1}}}), encoding="utf-8"
    )
    summary = run_once(cfg, [{"job_id": "a", "kind": "routine"}], state_path, now=NOW)
    assert summary["dispatched"] == []
    assert summary["skipped_quota"] == ["a"]
