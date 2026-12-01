import json

from pacing.checkpoint import Checkpoint, CheckpointStore


def test_checkpoint_roundtrip(tmp_path):
    store = CheckpointStore(tmp_path)
    store.save(Checkpoint(job_id="job-1", chunks_done=2, total_chunks=5, progress={"a": 1}))
    loaded = store.load("job-1")
    assert loaded is not None
    assert loaded.chunks_done == 2
    assert loaded.total_chunks == 5
    assert loaded.progress == {"a": 1}
    assert loaded.updated_at != ""
    assert not loaded.is_complete


def test_checkpoint_missing_returns_none(tmp_path):
    assert CheckpointStore(tmp_path).load("nope") is None


def test_resume_from_last_chunk(tmp_path):
    store = CheckpointStore(tmp_path)
    store.save(Checkpoint(job_id="job-2", total_chunks=4))
    for _ in range(3):
        cp = store.advance("job-2")
    assert cp.chunks_done == 3
    resumed = store.load("job-2")
    assert resumed.next_chunk == 3
    store.advance("job-2", progress={"last": True})
    assert store.load("job-2").is_complete


def test_checkpoint_file_is_valid_json(tmp_path):
    store = CheckpointStore(tmp_path)
    store.save(Checkpoint(job_id="job/3 odd", chunks_done=1))
    files = list(tmp_path.glob("*.json"))
    assert len(files) == 1
    data = json.loads(files[0].read_text())
    assert data["job_id"] == "job/3 odd"
