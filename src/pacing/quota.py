"""Per-provider quota pacing.

Mirrors a ledger shape with a separate request counter per provider
(``requests_<provider>``) plus caps: a per-provider cap and a per-run
cap counted across providers. State can persist to a JSON file so
caps survive across episodic runs.
"""

from __future__ import annotations

import json
from pathlib import Path


class QuotaExceeded(Exception):
    pass


class QuotaStateError(Exception):
    pass


class QuotaLedger:
    def __init__(self, caps: dict[str, int], per_run_cap: int | None = None, path: str | Path | None = None):
        self.caps = dict(caps)
        self.per_run_cap = per_run_cap
        self.path = Path(path) if path else None
        self.counts: dict[str, int] = {name: 0 for name in self.caps}
        self.run_count = 0
        if self.path and self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise QuotaStateError(
                    f"corrupt quota state file: {self.path}"
                ) from exc
            for name, value in data.get("counts", {}).items():
                if name in self.counts:
                    self.counts[name] = int(value)

    def counter_name(self, provider: str) -> str:
        return f"requests_{provider}"

    def remaining(self, provider: str) -> int:
        if provider not in self.caps:
            raise KeyError(f"unknown provider: {provider}")
        return self.caps[provider] - self.counts[provider]

    def can_request(self, provider: str) -> bool:
        if self.remaining(provider) <= 0:
            return False
        if self.per_run_cap is not None and self.run_count >= self.per_run_cap:
            return False
        return True

    def record_request(self, provider: str) -> int:
        if not self.can_request(provider):
            raise QuotaExceeded(f"quota exceeded for provider {provider!r}")
        self.counts[provider] += 1
        self.run_count += 1
        self._persist()
        return self.counts[provider]

    def snapshot(self) -> dict:
        return {
            "counts": dict(self.counts),
            "counters": {self.counter_name(k): v for k, v in self.counts.items()},
            "caps": dict(self.caps),
            "run_count": self.run_count,
            "per_run_cap": self.per_run_cap,
        }

    def _persist(self) -> None:
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps({"counts": self.counts}, sort_keys=True), encoding="utf-8"
            )
