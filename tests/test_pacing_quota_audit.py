import pytest

from pacing.audit import AuditLog
from pacing.quota import QuotaExceeded, QuotaLedger, QuotaStateError


def test_per_provider_caps_are_separate():
    ledger = QuotaLedger({"groq": 2, "openrouter": 1})
    ledger.record_request("groq")
    ledger.record_request("groq")
    assert ledger.remaining("groq") == 0
    assert ledger.remaining("openrouter") == 1
    with pytest.raises(QuotaExceeded):
        ledger.record_request("groq")
    ledger.record_request("openrouter")  # other provider still has room


def test_per_run_cap_counts_across_providers():
    ledger = QuotaLedger({"groq": 10, "openrouter": 10}, per_run_cap=3)
    ledger.record_request("groq")
    ledger.record_request("openrouter")
    ledger.record_request("groq")
    assert not ledger.can_request("openrouter")
    with pytest.raises(QuotaExceeded):
        ledger.record_request("openrouter")


def test_snapshot_uses_ledger_counter_names():
    ledger = QuotaLedger({"groq": 50, "openrouter": 50})
    ledger.record_request("groq")
    snap = ledger.snapshot()
    assert snap["counters"] == {"requests_groq": 1, "requests_openrouter": 0}


def test_quota_persists_across_instances(tmp_path):
    path = tmp_path / "quota.json"
    QuotaLedger({"groq": 5}, path=path).record_request("groq")
    reloaded = QuotaLedger({"groq": 5}, path=path)
    assert reloaded.remaining("groq") == 4


def test_unknown_provider():
    ledger = QuotaLedger({"groq": 1})
    with pytest.raises(KeyError):
        ledger.remaining("nope")


def test_audit_log_appends_jsonl(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl")
    log.log("claimed", "job-1", worker="w1")
    log.log("heartbeat", "job-1")
    events = log.read_events()
    assert [e["event"] for e in events] == ["claimed", "heartbeat"]
    assert all(e["job_id"] == "job-1" for e in events)
    assert all("ts" in e for e in events)
    assert events[0]["worker"] == "w1"


def test_audit_log_missing_file_is_empty(tmp_path):
    assert AuditLog(tmp_path / "none.jsonl").read_events() == []


def test_corrupt_quota_state_raises_named_error(tmp_path):
    path = tmp_path / "quota.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(QuotaStateError, match="quota.json"):
        QuotaLedger({"groq": 5}, path=path)
