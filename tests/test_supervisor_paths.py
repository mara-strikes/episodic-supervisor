import json
from datetime import datetime, timezone

import pytest

from supervisor.config import SupervisorConfig
from supervisor.idempotency import IdempotencyStore
from supervisor.paths import confined_json_path, validated_json_path
from supervisor.run import run_once

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def make_config():
    return SupervisorConfig.from_dict(
        {"providers": [{"name": "groq", "model": "g", "request_cap": 2}]}
    )


def test_validated_json_path_canonicalizes_and_rejects_non_json(tmp_path):
    target = tmp_path / "sub" / ".." / "state.json"
    assert validated_json_path(target) == (tmp_path / "state.json").resolve()
    with pytest.raises(ValueError):
        validated_json_path(tmp_path / "state.txt")
    with pytest.raises(ValueError):
        validated_json_path("")


def test_confined_json_path_stays_in_base(tmp_path):
    assert confined_json_path(tmp_path / "keys.json", tmp_path) == (
        tmp_path / "keys.json"
    ).resolve()
    assert confined_json_path(tmp_path / ".." / "elsewhere.json", tmp_path) is None
    assert confined_json_path("/etc/passwd", tmp_path) is None
    assert confined_json_path(tmp_path / "nested" / "keys.json", tmp_path) is None


def test_config_and_store_reject_non_json_paths(tmp_path):
    with pytest.raises(ValueError):
        SupervisorConfig.from_file(tmp_path / "config.yaml")
    with pytest.raises(ValueError):
        IdempotencyStore(tmp_path / "keys.txt")


def test_run_once_ignores_escaping_recorded_idempotency_path(tmp_path):
    outside = tmp_path.parent / "outside-keys.json"
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"idempotency_path": str(outside)}), encoding="utf-8")
    summary = run_once(make_config(), [{"job_id": "j1"}], state, now=NOW)
    assert [d["job_id"] for d in summary["dispatched"]] == ["j1"]
    assert not outside.exists()
    assert (tmp_path / "state.keys.json").exists()
    recorded = json.loads(state.read_text(encoding="utf-8"))["idempotency_path"]
    assert recorded == str((tmp_path / "state.keys.json").resolve())


def test_run_once_honors_sibling_recorded_idempotency_path(tmp_path):
    custom = tmp_path / "custom-keys.json"
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"idempotency_path": str(custom)}), encoding="utf-8")
    run_once(make_config(), [{"job_id": "j1"}], state, now=NOW)
    assert custom.exists()


def test_run_once_ignores_recorded_path_pointing_at_state_file(tmp_path):
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"idempotency_path": str(state)}), encoding="utf-8")
    summary = run_once(make_config(), [{"job_id": "j1"}], state, now=NOW)
    assert [d["job_id"] for d in summary["dispatched"]] == ["j1"]
    assert (tmp_path / "state.keys.json").exists()
    assert json.loads(state.read_text(encoding="utf-8"))["summary"]["dispatched"]


def test_run_once_ignores_non_string_recorded_idempotency_path(tmp_path):
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"idempotency_path": 123}), encoding="utf-8")
    run_once(make_config(), [{"job_id": "j1"}], state, now=NOW)
    assert (tmp_path / "state.keys.json").exists()
