"""Resumable partial progress: one checkpoint file per job.

A checkpoint records how many chunks are done and an opaque progress
payload, so a job interrupted mid-way resumes from the last completed
chunk instead of restarting. Writes are atomic (tmp file + replace).
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .audit import utc_now_iso


class CheckpointError(ValueError):
    """A persisted checkpoint could not be decoded."""


@dataclass
class Checkpoint:
    job_id: str
    chunks_done: int = 0
    total_chunks: int | None = None
    progress: dict = field(default_factory=dict)
    updated_at: str = ""

    @property
    def is_complete(self) -> bool:
        return self.total_chunks is not None and self.chunks_done >= self.total_chunks

    @property
    def next_chunk(self) -> int:
        """Index of the chunk a resumed run should start from."""
        return self.chunks_done


class CheckpointStore:
    def __init__(self, directory: str | Path):
        self.directory = Path(directory)

    def _path(self, job_id: str) -> Path:
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in job_id)
        return self.directory / f"{safe}.json"

    def save(self, checkpoint: Checkpoint) -> Checkpoint:
        checkpoint.updated_at = utc_now_iso()
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self._path(checkpoint.job_id)
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                             dir=path.parent, prefix=f".{path.name}.",
                                             delete=False) as stream:
                tmp = Path(stream.name)
                json.dump(asdict(checkpoint), stream, sort_keys=True)
                stream.flush()
                os.fsync(stream.fileno())
            tmp.replace(path)
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
        return checkpoint

    def load(self, job_id: str) -> Checkpoint | None:
        path = self._path(job_id)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise CheckpointError(f"Invalid checkpoint JSON: {path}") from exc
        if not isinstance(data, dict) or data.get("job_id") != job_id:
            raise CheckpointError(f"Checkpoint identity mismatch or invalid record: {path}")
        try:
            return Checkpoint(**data)
        except TypeError as exc:
            raise CheckpointError(f"Invalid checkpoint fields: {path}") from exc

    def advance(self, job_id: str, progress: dict | None = None) -> Checkpoint:
        """Record one more completed chunk and persist it."""
        checkpoint = self.load(job_id) or Checkpoint(job_id=job_id)
        checkpoint.chunks_done += 1
        if progress:
            checkpoint.progress.update(progress)
        return self.save(checkpoint)

    def clear(self, job_id: str) -> None:
        self._path(job_id).unlink(missing_ok=True)
