from unittest.mock import patch

import pytest

from check_environment import invalid_settings, main

STAGING = {
    "TARGET_ENVIRONMENT": "staging",
    "APP_ENV": "staging",
    "DATABASE_URL": "synthetic-private-db",
    "COPILOT_PUBLIC_ORIGIN": "https://test.example.com",
    "COPILOT_DB_CA_FILE": "/run/certs/ca.pem",
}
LIVE = {
    **STAGING,
    "LLM_PROVIDER": "openai",
    "LLM_ENABLE_LIVE": "1",
    "OPENAI_MODEL": "synthetic-model",
    "OPENAI_API_KEY": "synthetic-private-key",
}


@pytest.mark.parametrize("target", ["staging", "production"])
def test_offline_requires_no_model_credentials(target):
    assert invalid_settings(dict(STAGING, TARGET_ENVIRONMENT=target, APP_ENV=target)) == []


@pytest.mark.parametrize(
    "name,value",
    [
        ("APP_ENV", "production"),
        ("APP_ENV", ""),
        ("DATABASE_URL", " "),
        ("COPILOT_PUBLIC_ORIGIN", "http://test.example.com"),
        ("COPILOT_PUBLIC_ORIGIN", "https://test.example.com/"),
        ("COPILOT_DB_CA_FILE", "relative"),
        ("COPILOT_DB_CA_FILE", "/run/../ca.pem"),
        ("LLM_PROVIDER", "anthropic"),
        ("LLM_ENABLE_LIVE", "0"),
        ("OPENAI_MODEL", "invalid model"),
        ("OPENAI_API_KEY", " "),
    ],
)
def test_invalid_setting(name, value):
    assert invalid_settings({**LIVE, name: value}) == [name]


def test_unknown_target_and_conflicting_live_flag():
    assert invalid_settings(dict(STAGING, APP_ENV="local", TARGET_ENVIRONMENT="local")) == [
        "APP_ENV"
    ]
    assert invalid_settings(dict(STAGING, LLM_ENABLE_LIVE="1")) == ["LLM_ENABLE_LIVE"]


@pytest.mark.parametrize("invalid", [True, False])
def test_output_never_includes_values(capsys, invalid):
    settings = dict(LIVE)
    if invalid:
        settings["OPENAI_MODEL"] = "synthetic-private bad"
    with patch.dict("os.environ", settings, clear=True):
        assert main() == int(invalid)
    captured = capsys.readouterr()
    assert "synthetic" not in captured.out + captured.err
    assert ("OPENAI_MODEL" in captured.out) == invalid
