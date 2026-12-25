import json

import pytest

from pacing.audit import AuditLog, AuditLogError
from pacing.checkpoint import Checkpoint, CheckpointError, CheckpointStore
from supervisor.idempotency import IdempotencyStore, IdempotencyStoreError
from supervisor.run import RunStateError, _load_json


def assert_context(error, path):
    assert str(path) in str(error.value)
    assert isinstance(error.value.__cause__, json.JSONDecodeError)


def test_checkpoint_corruption(tmp_path):
    store = CheckpointStore(tmp_path)
    assert store.load("job") is None
    store.save(Checkpoint(job_id="job", chunks_done=2))
    assert store.load("job").chunks_done == 2
    path = tmp_path / "job.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(CheckpointError) as error:
        store.load("job")
    assert_context(error, path)
    assert path.read_text() == "{"


def test_audit_corruption_reports_physical_line(tmp_path):
    path = tmp_path / "audit.jsonl"
    log = AuditLog(path)
    assert log.read_events() == []
    log.log("started", "job")
    assert len(log.read_events()) == 1
    with path.open("a", encoding="utf-8") as stream:
        stream.write("\n{\n")
    with pytest.raises(AuditLogError) as error:
        log.read_events()
    assert_context(error, path)
    assert "line 3" in str(error.value)


def test_idempotency_corruption(tmp_path):
    path = tmp_path / "keys.json"
    store = IdempotencyStore(path)
    assert store.claim("key")
    assert not IdempotencyStore(path).claim("key")
    path.write_text("{", encoding="utf-8")
    with pytest.raises(IdempotencyStoreError) as error:
        IdempotencyStore(path)
    assert_context(error, path)
    assert path.read_text() == "{"


@pytest.mark.parametrize("filename,valid", [("state.json", {}), ("queue.json", [])])
def test_supervisor_input_corruption(tmp_path, filename, valid):
    path = tmp_path / filename
    path.write_text(json.dumps(valid), encoding="utf-8")
    assert _load_json(path) == valid
    path.write_text("{", encoding="utf-8")
    with pytest.raises(RunStateError) as error:
        _load_json(path)
    assert_context(error, path)
    assert path.read_text() == "{"


def test_failed_claim_preserves_disk_and_allows_retry(tmp_path, monkeypatch):
    from pathlib import Path

    path = tmp_path / "keys.json"
    store = IdempotencyStore(path)
    assert store.claim("first")
    original = path.read_bytes()

    def fail_replace(self, target):
        raise OSError("injected replacement failure")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", fail_replace)
        with pytest.raises(OSError, match="injected"):
            store.claim("second")

    assert not store.seen("second")
    assert path.read_bytes() == original
    assert list(tmp_path.iterdir()) == [path]
    assert store.claim("second")
    assert IdempotencyStore(path).seen("second")


def test_failed_checkpoint_replace_preserves_previous_record(tmp_path, monkeypatch):
    from pathlib import Path

    store = CheckpointStore(tmp_path)
    store.save(Checkpoint(job_id="job", chunks_done=1))
    path = tmp_path / "job.json"
    original = path.read_bytes()

    def fail_replace(self, target):
        raise OSError("injected replacement failure")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", fail_replace)
        with pytest.raises(OSError, match="injected"):
            store.save(Checkpoint(job_id="job", chunks_done=2))

    assert path.read_bytes() == original
    assert list(tmp_path.iterdir()) == [path]
    assert store.load("job").chunks_done == 1


def test_checkpoint_rejects_colliding_job_identity(tmp_path):
    store = CheckpointStore(tmp_path)
    store.save(Checkpoint(job_id="a/b"))
    with pytest.raises(CheckpointError, match="identity mismatch"):
        store.load("a_b")


@pytest.mark.parametrize("value", [None, {}, "key", [1]])
def test_idempotency_rejects_invalid_shape(tmp_path, value):
    path = tmp_path / "keys.json"
    path.write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises(IdempotencyStoreError):
        IdempotencyStore(path)


def test_atomic_json_serialization_failure_preserves_previous_state(tmp_path):
    from pacing.persistence import atomic_write_json

    path = tmp_path / "state.json"
    atomic_write_json(path, {"previous": True}, indent=2)
    original = path.read_bytes()
    with pytest.raises(TypeError):
        atomic_write_json(path, {"invalid": object()}, indent=2)
    assert path.read_bytes() == original
    assert list(tmp_path.iterdir()) == [path]
    assert json.loads(path.read_text()) == {"previous": True}
