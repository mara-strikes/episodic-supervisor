"""Path validation for supervisor file sinks.

Operator supplied paths (config, queue, state, idempotency store) are
canonicalized and must name a ``.json`` file: every shipped invocation
(README, packaging units) already uses ``.json`` names, and the suffix
allowlist keeps a tainted path from naming an arbitrary file type.
Paths that come from file *contents* rather than the operator (the
``idempotency_path`` recorded in prior state) get the stricter
treatment: they must stay inside an operator chosen directory.
"""

from __future__ import annotations

from pathlib import Path


def validated_json_path(path: str | Path) -> Path:
    """Canonicalize an operator supplied JSON file path, or raise."""
    raw = str(path)
    if not raw or "\x00" in raw:
        raise ValueError("path must be a non-empty JSON file path")
    candidate = Path(raw)
    if candidate.suffix.lower() != ".json":
        raise ValueError(f"path must name a .json file: {candidate.name!r}")
    return candidate.resolve()


def confined_json_path(path: str | Path, base: str | Path) -> Path | None:
    """Canonicalize a content supplied path confined to ``base``.

    Returns None when the path is not a ``.json`` file directly inside
    the resolved base directory, so callers can fall back to a default
    instead of following a path recorded in untrusted file contents.
    """
    raw = str(path)
    if not raw or "\x00" in raw:
        return None
    candidate = Path(raw)
    if candidate.suffix.lower() != ".json":
        return None
    resolved = candidate.resolve()
    if resolved.parent != Path(base).resolve():
        return None
    return resolved
