"""Append-only JSONL audit log.

Each line is one JSON object: ``ts`` (ISO-8601 UTC), ``job_id``,
``event``, plus caller-supplied fields. The log is only ever appended
to; readers tolerate a missing file (treated as empty).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class AuditLog:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def log(self, event: str, job_id: str, **fields) -> dict:
        record = {"ts": utc_now_iso(), "job_id": job_id, "event": event}
        record.update(fields)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, sort_keys=True) + "\n")
        return record

    def read_events(self) -> list[dict]:
        if not self.path.exists():
            return []
        events = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                events.append(json.loads(line))
        return events
