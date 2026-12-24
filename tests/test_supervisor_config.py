from supervisor.config import SupervisorConfig

SAMPLE = {
    "providers": [
        {"name": "groq", "model": "openai/gpt-oss-120b", "request_cap": 50, "api_key_env": "GROQ_API_KEY"},
        {"name": "openrouter", "model": "m", "request_cap": 50, "api_key_env": "OPENROUTER_API_KEY"},
    ],
    "per_run_request_cap": 50,
    "escalation": {"model": "frontier", "reasons": ["exception", "verdict", "hard_blocker"]},
}


def test_provider_order_groq_primary_openrouter_secondary():
    cfg = SupervisorConfig.from_dict(SAMPLE)
    assert cfg.provider_order == ["groq", "openrouter"]
    assert cfg.caps == {"groq": 50, "openrouter": 50}


def test_config_names_env_var_not_key_value(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-only-value")
    cfg = SupervisorConfig.from_dict(SAMPLE)
    assert cfg.providers[0].api_key_env == "GROQ_API_KEY"
    assert cfg.providers[0].api_key_present() is True
    assert "test-only-value" not in repr(cfg.providers[0].model)


def test_config_requires_a_provider():
    import pytest

    with pytest.raises(ValueError):
        SupervisorConfig.from_dict({"providers": []})


def test_sample_config_file_loads():
    from pathlib import Path

    cfg = SupervisorConfig.from_file(Path(__file__).parent.parent / "examples" / "config.sample.json")
    assert cfg.provider_order[0] == "groq"
    assert cfg.escalation_model == "frontier"


SUBSCRIPTION = {
    "providers": [
        {"name": "groq", "model": "m", "request_cap": 50, "api_key_env": "GROQ_API_KEY"},
        {"name": "chatgpt", "model": "subscription-default", "request_cap": 20,
         "kind": "subscription", "requires_opt_in": True, "enabled": False},
        {"name": "claude", "model": "subscription-default", "request_cap": 20,
         "kind": "subscription", "requires_opt_in": True, "enabled": False},
        {"name": "muse", "model": "subscription-default", "request_cap": 20,
         "kind": "subscription", "requires_opt_in": True, "enabled": False},
    ],
}


def test_subscription_providers_are_opt_in_and_off_by_default():
    cfg = SupervisorConfig.from_dict(SUBSCRIPTION)
    assert cfg.provider_order == ["groq"]
    assert cfg.caps == {"groq": 50}
    subs = [p for p in cfg.providers if p.kind == "subscription"]
    assert [p.name for p in subs] == ["chatgpt", "claude", "muse"]
    assert all(p.requires_opt_in and not p.api_key_env for p in subs)


def test_enabling_a_subscription_provider_opts_it_in():
    import copy

    data = copy.deepcopy(SUBSCRIPTION)
    data["providers"][3]["enabled"] = True  # muse
    cfg = SupervisorConfig.from_dict(data)
    assert cfg.provider_order == ["groq", "muse"]
    assert cfg.caps == {"groq": 50, "muse": 20}


def test_sample_config_ships_subscriptions_disabled():
    from pathlib import Path

    cfg = SupervisorConfig.from_file(Path(__file__).parent.parent / "examples" / "config.sample.json")
    assert cfg.provider_order == ["groq", "openrouter"]
    names = {p.name: p for p in cfg.providers}
    for name in ("chatgpt", "claude", "muse"):
        assert names[name].kind == "subscription"
        assert names[name].requires_opt_in is True
        assert names[name].enabled is False


def test_corrupt_config_file_raises_named_error_with_path(tmp_path):
    import json

    import pytest
    from supervisor.config import ConfigError

    bad = tmp_path / "broken.json"
    bad.write_text("{not json", encoding="utf-8")

    with pytest.raises(ConfigError) as excinfo:
        SupervisorConfig.from_file(bad)

    assert str(bad) in str(excinfo.value)
    assert isinstance(excinfo.value.__cause__, json.JSONDecodeError)
