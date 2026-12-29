"""Supervisor configuration.

Keys are never stored in config: each provider names the environment
variable its key is read from at runtime (``api_key_env``). Loading a
config never reads the key values themselves.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .paths import validated_json_path

ESCALATION_REASONS = ("exception", "verdict", "hard_blocker")


class ConfigError(ValueError):
    """Raised when a supervisor config file or object is invalid."""


@dataclass
class ProviderConfig:
    name: str
    model: str
    request_cap: int = 50
    api_key_env: str = ""
    # "api" providers authenticate with a key read from api_key_env.
    # "subscription" providers authenticate with the user's own
    # subscription session at runtime; they carry no key at all, and
    # they are opt-in only: requires_opt_in providers stay out of the
    # routing order until the user explicitly sets enabled = True in
    # their own config. That edit is the opt-in.
    kind: str = "api"
    requires_opt_in: bool = False
    enabled: bool = True

    def api_key_present(self) -> bool:
        return bool(self.api_key_env and os.environ.get(self.api_key_env))

    @property
    def active(self) -> bool:
        """In the routing order: enabled, and opt-in satisfied."""
        return self.enabled


@dataclass(frozen=True)
class DispatchLimits:
    max_prepared_per_run: int | None = None
    min_seconds_between_runs: int = 0

    def __post_init__(self) -> None:
        for name in ("max_prepared_per_run", "min_seconds_between_runs"):
            value = getattr(self, name)
            if name == "max_prepared_per_run" and value is None:
                continue
            if type(value) is not int or value < 0:
                raise ValueError(f"dispatch_limits.{name} must be a nonnegative integer")

    @property
    def enabled(self) -> bool:
        return self.max_prepared_per_run is not None or self.min_seconds_between_runs > 0

    @classmethod
    def from_dict(cls, data: dict) -> "DispatchLimits":
        if not isinstance(data, dict) or data.keys() - cls.__dataclass_fields__.keys():
            raise ValueError("dispatch_limits must be an object with supported limit names")
        return cls(**data)


@dataclass
class SupervisorConfig:
    providers: list[ProviderConfig]
    per_run_request_cap: int = 50
    claim_ttl_seconds: float = 900.0
    escalation_model: str = "frontier"
    escalation_reasons: tuple[str, ...] = ESCALATION_REASONS
    extra: dict = field(default_factory=dict)
    dispatch_limits: DispatchLimits = field(default_factory=DispatchLimits)

    @property
    def provider_order(self) -> list[str]:
        """Routing order: enabled providers only, in config order.

        API providers (Groq primary, OpenRouter secondary) are enabled
        by default. Subscription providers (ChatGPT, Claude, Muse)
        ship with enabled = False and enter the order only when the
        user opts in by enabling them in their own config.
        """
        return [p.name for p in self.providers if p.active]

    @property
    def caps(self) -> dict[str, int]:
        return {p.name: p.request_cap for p in self.providers if p.active}

    @classmethod
    def from_dict(cls, data: dict) -> "SupervisorConfig":
        providers = [ProviderConfig(**p) for p in data.get("providers", [])]
        if not providers:
            raise ValueError("config must list at least one provider")
        escalation = data.get("escalation", {})
        known = {f for f in cls.__dataclass_fields__}
        extra = {k: v for k, v in data.items() if k not in known and k not in ("providers", "escalation")}
        return cls(
            providers=providers,
            per_run_request_cap=data.get("per_run_request_cap", 50),
            claim_ttl_seconds=data.get("claim_ttl_seconds", 900.0),
            escalation_model=escalation.get("model", "frontier"),
            escalation_reasons=tuple(escalation.get("reasons", ESCALATION_REASONS)),
            extra=extra,
            dispatch_limits=DispatchLimits.from_dict(data.get("dispatch_limits", {})),
        )

    @classmethod
    def from_file(cls, path: str | Path) -> "SupervisorConfig":
        try:
            config_path = validated_json_path(path)
        except ValueError as exc:
            raise ConfigError(str(exc)) from exc
        try:
            data = json.loads(config_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ConfigError(f"invalid JSON in config file {config_path}: {exc}") from exc
        return cls.from_dict(data)
