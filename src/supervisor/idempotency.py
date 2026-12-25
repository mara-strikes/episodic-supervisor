"""Idempotency keys to prevent double-dispatch.

A dispatch key is a stable hash of job id + action + payload. The
store records keys it has seen (persisted as JSON); claiming a key
that is already present means the dispatch already happened and must
not be repeated.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path


class IdempotencyStoreError(ValueError):
    """Persisted dispatch history could not be decoded."""


def dispatch_key(job_id: str, action: str, payload: dict | None = None) -> str:
    material = json.dumps(
        {"job_id": job_id, "action": action, "payload": payload or {}},
        sort_keys=True,
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


class IdempotencyStore:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else None
        self._seen: set[str] = set()
        if self.path and self.path.exists():
            try:
                records = json.loads(self.path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise IdempotencyStoreError(f"Invalid idempotency JSON: {self.path}") from exc
            if not isinstance(records, list) or not all(isinstance(key, str) for key in records):
                raise IdempotencyStoreError(f"Invalid idempotency record format: {self.path}")
            self._seen = set(records)

    def claim(self, key: str) -> bool:
        """True if this key is new (dispatch may proceed)."""
        if key in self._seen:
            return False
        self._seen.add(key)
        try:
            self._persist()
        except BaseException:
            self._seen.remove(key)
            raise
        return True

    def seen(self, key: str) -> bool:
        return key in self._seen

    def _persist(self) -> None:
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(
                    mode="w", encoding="utf-8", dir=self.path.parent,
                    prefix=f".{self.path.name}.", delete=False,
                ) as stream:
                    temporary = Path(stream.name)
                    json.dump(sorted(self._seen), stream)
                    stream.flush()
                    os.fsync(stream.fileno())
                temporary.replace(self.path)
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
